import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator
from urllib import error, request

import pytest
import yaml

from src.agent_detector import AgentDetector
from src.config import Config
from src.constants import DEFAULT_UPSTREAM_API_BASE, PROXY_CONFIG_PATH_STATE_FILE
from src.identity_loader import IdentityLoader
from src.prompt_rewriter import PromptRewriter

# Representative Claude Code system prompt (from old test suite).
CLAUDE_CODE_SYSTEM_PROMPT = textwrap.dedent("""\
    You are powered by the model named Opus 4.7 (1M context). The exact model ID is claude-opus-4-7.

    # Claude Model Catalog

    ## Available Models

    | Model Name | Model ID | Context Window | Max Output |
    |---|---|---|---|
    | Claude Opus 4.5 | claude-opus-4-5 | 200K | 32K |
    | Claude Sonnet 4.5 | claude-sonnet-4-5 | 200K | 16K |
    | Claude Haiku 3.5 | claude-haiku-3-5 | 200K | 8K |

    # Harness Overview

    You are a coding agent. You have access to the following tools.

    # Anthropic CLI (`ant`)

    The `ant` command lets you manage your Anthropic account from the terminal.

    ## Usage

    ```bash
    ANTHROPIC_API_KEY=sk-ant-... ant chat
    ```

    # Tool Use Concepts

    Tools allow you to interact with external systems.
    Tools are defined in JSON schema format.

    # Live Documentation Sources

    - https://platform.claude.com/docs/api-reference
    - https://github.com/anthropics/anthropic-sdk-python

    # Executing Commands

    Use the Bash tool to run commands.
""")

# Small Pi Agent-like prompt.
PI_AGENT_SYSTEM_PROMPT = textwrap.dedent("""\
    You are Pi, an AI coding assistant. You have access to read, write, edit, and bash tools.
    Keep responses concise.
""")


@dataclass
class StartedProxy:
    base_url: str
    port: int
    process: subprocess.Popen[str]
    config_path: Path
    stdout: str = ""
    stderr: str = ""


@dataclass
class MockUpstreamState:
    response_text: str = "Stubbed upstream reply"
    requests: list[dict[str, Any]] = field(default_factory=list)
    base_url: str = ""


class _MockOpenAIUpstreamHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        if not self.path.endswith("/chat/completions"):
            self.send_error(404)
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length) if length else b"{}"
        payload = json.loads(raw_body.decode("utf-8"))

        state: MockUpstreamState = self.server.state  # type: ignore[attr-defined]
        state.requests.append({
            "path": self.path,
            "headers": dict(self.headers.items()),
            "json": payload,
        })

        response = {
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": payload.get("model", "unknown"),
            "choices": [{
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": state.response_text,
                },
                "finish_reason": "stop",
            }],
            "usage": {
                "prompt_tokens": 12,
                "completion_tokens": 6,
                "total_tokens": 18,
            },
        }

        body = json.dumps(response).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 10,
) -> tuple[int, dict[str, Any]]:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = request.Request(url, data=body, method=method)
    for key, value in (headers or {}).items():
        req.add_header(key, value)

    with request.urlopen(req, timeout=timeout) as response:
        raw = response.read().decode("utf-8")
        return response.status, json.loads(raw) if raw else {}


def claude_code_headers() -> dict[str, str]:
    return {
        "content-type": "application/json",
        "x-api-key": "sk-test-proxy-key",
        "anthropic-version": "2023-06-01",
        "user-agent": "claude-cli/1.0.0 (integration-test)",
        "x-claude-code-session-id": "session-test-123",
    }


def anthropic_messages_payload(
    *,
    model: str = "claude-opus-4-7",
    system: Any = CLAUDE_CODE_SYSTEM_PROMPT,
    messages: list[dict[str, Any]] | None = None,
    tools: list[dict[str, Any]] | None = None,
    thinking: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "max_tokens": 512,
        "system": system,
        "messages": messages or [{"role": "user", "content": "Say hello."}],
        "metadata": {"headers": claude_code_headers()},
    }

    if tools is not None:
        payload["tools"] = tools
    if thinking is not None:
        payload["thinking"] = thinking

    return payload


def deepseek_multiturn_messages() -> list[dict[str, Any]]:
    return [
        {
            "role": "user",
            "content": "Use the weather tool, then summarize the result.",
        },
        {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "I should inspect the tool result first.", "signature": "sig_1"},
                {"type": "tool_use", "id": "toolu_1", "name": "get_weather", "input": {"city": "Bangkok"}},
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "toolu_1", "content": "Sunny, 34C"},
                {"type": "text", "text": "Now answer the original request."},
            ],
        },
    ]


def post_anthropic_message(
    base_url: str,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: int = 10,
) -> tuple[int, dict[str, Any]]:
    return _http_json(
        "POST",
        f"{base_url}/v1/messages",
        payload=payload,
        headers=headers or claude_code_headers(),
        timeout=timeout,
    )


def _wait_for_proxy_health(proxy: StartedProxy) -> None:
    deadline = time.time() + 30
    last_error: Exception | None = None

    while time.time() < deadline:
        if proxy.process.poll() is not None:
            stdout, stderr = proxy.process.communicate(timeout=2)
            proxy.stdout = stdout
            proxy.stderr = stderr
            raise RuntimeError(
                "Proxy exited before becoming healthy.\n"
                f"stdout:\n{stdout}\n\nstderr:\n{stderr}"
            )

        try:
            with socket.create_connection(("127.0.0.1", proxy.port), timeout=1):
                pass

            req = request.Request(f"{proxy.base_url}/", method="GET")
            try:
                with request.urlopen(req, timeout=2) as response:
                    if response.status < 500:
                        return
            except error.HTTPError as exc:
                if exc.code < 500:
                    return
                last_error = exc
        except Exception as exc:  # pragma: no cover - exercised only during polling failures
            last_error = exc

        time.sleep(0.25)

    raise RuntimeError(f"Proxy did not become healthy in time: {last_error}")


def _stop_proxy(proxy: StartedProxy) -> None:
    if proxy.process.poll() is None:
        os.killpg(proxy.process.pid, signal.SIGTERM)
        try:
            stdout, stderr = proxy.process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proxy.process.pid, signal.SIGKILL)
            stdout, stderr = proxy.process.communicate(timeout=10)
    else:
        stdout, stderr = proxy.process.communicate(timeout=2)

    proxy.stdout = stdout
    proxy.stderr = stderr
    proxy.config_path.unlink(missing_ok=True)
    (proxy.config_path.parent / PROXY_CONFIG_PATH_STATE_FILE).unlink(missing_ok=True)


@contextmanager
def run_proxy(
    project_root: Path,
    *,
    upstream_api_base: str,
    big_model: str = "deepseek-v4-pro",
    fast_model: str = "deepseek-v4-flash",
    upstream_api_key: str = "test-upstream-key",
) -> Iterator[StartedProxy]:
    config_data = {
        "proxy": {
            "port": _find_free_port(),
            "host": "127.0.0.1",
            "num_workers": 1,
        },
        "upstream": {
            "api_base": upstream_api_base,
        },
        "routing": {
            "categories": {
                "big": big_model,
                "fast": fast_model,
            },
            "overrides": {},
            "model_discovery": False,
        },
        "agents": {
            "rules_dir": "config/agents",
        },
        "identities": {
            "templates_dir": "identities",
        },
        "logging": {
            "enabled": False,
            "debug_dump_prompts": False,
        },
    }

    fd, raw_config_path = tempfile.mkstemp(
        dir=project_root,
        prefix=".tmp-ocgo-config-",
        suffix=".yaml",
    )
    os.close(fd)
    config_path = Path(raw_config_path)
    config_path.write_text(yaml.safe_dump(config_data, sort_keys=False))

    env = os.environ.copy()
    env["UPSTREAM_API_KEY"] = upstream_api_key
    env["PATH"] = f"{Path(sys.executable).parent}:{env.get('PATH', '')}"
    for key in (
        "OCGO_BIG_MODEL",
        "OCGO_FAST_MODEL",
        "OCGO_UPSTREAM_API_BASE",
        "OCGO_PORT",
        "OCGO_HOST",
        "OCGO_NUM_WORKERS",
        "OCGO_LOGGING_ENABLED",
        "OCGO_DEBUG_DUMP_PROMPTS",
    ):
        env.pop(key, None)

    cli_binary = Path(sys.executable).with_name("ocgo-proxy")
    process = subprocess.Popen(
        [str(cli_binary), "start", "--config", str(config_path), "--port", str(config_data["proxy"]["port"])],
        cwd=project_root,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        preexec_fn=os.setsid,
    )

    proxy = StartedProxy(
        base_url=f"http://127.0.0.1:{config_data['proxy']['port']}",
        port=int(config_data["proxy"]["port"]),
        process=process,
        config_path=config_path,
    )

    _wait_for_proxy_health(proxy)

    try:
        yield proxy
    finally:
        _stop_proxy(proxy)


@pytest.fixture
def project_root():
    return Path(__file__).resolve().parent.parent


@pytest.fixture
def config(project_root):
    return Config(
        project_root=project_root,
    )


@pytest.fixture
def agent_detector(project_root):
    return AgentDetector(str(project_root / "config" / "agents"))


@pytest.fixture
def identity_loader(project_root):
    return IdentityLoader(str(project_root / "identities"))


@pytest.fixture
def prompt_rewriter(identity_loader):
    return PromptRewriter(identity_loader)


@pytest.fixture
def claude_code_rules(agent_detector):
    return agent_detector.get_rules("claude-code")


@pytest.fixture
def mock_upstream():
    state = MockUpstreamState()
    server = ThreadingHTTPServer(("127.0.0.1", _find_free_port()), _MockOpenAIUpstreamHandler)
    server.state = state  # type: ignore[attr-defined]
    state.base_url = f"http://127.0.0.1:{server.server_port}/v1"

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        yield state
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


@pytest.fixture
def live_upstream_api_base():
    return os.environ.get("OCGO_UPSTREAM_API_BASE", DEFAULT_UPSTREAM_API_BASE)
