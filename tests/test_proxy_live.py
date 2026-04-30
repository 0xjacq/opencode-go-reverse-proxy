import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from tests.conftest import (
    CLAUDE_CODE_SYSTEM_PROMPT,
    anthropic_messages_payload,
    deepseek_multiturn_messages,
    post_anthropic_message,
    run_proxy,
)


pytestmark = pytest.mark.live

MINI_PROJECT_TURN_1 = (
    "Create a tiny Python mini-project and start with exactly one file: "
    "`budget_parser.py`. "
    "Implement a function `parse_budget_lines(text)` that parses lines in the "
    "format `name: amount` into an ordered dictionary-like mapping of "
    "category name to float amount. Ignore surrounding whitespace. Invalid "
    "lines must raise `ValueError`. "
    "Use only the Python standard library. Keep the code compact, with no "
    "explanatory prose outside the file block. Return only that file using this exact structure:\n"
    "FILE: <filename>\n```python\n...\n```"
)

MINI_PROJECT_TURN_2 = (
    "New requirement: blank lines and lines starting with `#` must be ignored, "
    "and the output order must match the input order. "
    "Now also create `test_budget_parser.py` with pytest tests for the parser. "
    "Keep the code compact and return the changed files only, still using the same FILE format."
)

MINI_PROJECT_TURN_3 = (
    "Bug report: duplicate category names must raise `ValueError` mentioning "
    "the duplicated name, and the tests need a regression case for that. "
    "Update only the affected files, keep the same FILE format, and do not "
    "omit code. Keep the answer compact."
)


def _require_live_key() -> str:
    api_key = os.environ.get("UPSTREAM_API_KEY")
    if not api_key:
        pytest.skip("UPSTREAM_API_KEY is required for live tests")
    return api_key


def _assert_anthropic_text_response(response: dict) -> None:
    assert response["type"] == "message"
    assert response["role"] == "assistant"
    blocks = response.get("content", [])
    assert isinstance(blocks, list) and blocks
    assert any(
        isinstance(block, dict)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
        and block["text"].strip()
        for block in blocks
    )


def _assistant_text(response: dict) -> str:
    parts: list[str] = []
    for block in response.get("content", []):
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            parts.append(block["text"])
    return "\n".join(parts).strip()


def _append_assistant_turn(messages: list[dict], response: dict) -> list[dict]:
    return messages + [{"role": "assistant", "content": response["content"]}]


def _run_live_turn(
    proxy_base_url: str,
    messages: list[dict],
    *,
    thinking: dict | None = None,
    timeout: int = 60,
    max_tokens: int = 512,
    temperature: float | None = None,
    retry_max_tokens: int | None = None,
) -> tuple[list[dict], str]:
    payload = anthropic_messages_payload(
        system=CLAUDE_CODE_SYSTEM_PROMPT,
        messages=messages,
        thinking=thinking,
    )
    payload["max_tokens"] = max_tokens
    if temperature is not None:
        payload["temperature"] = temperature
    status, response = post_anthropic_message(proxy_base_url, payload, timeout=timeout)
    assistant_text = _assistant_text(response)

    if not assistant_text and retry_max_tokens and retry_max_tokens > max_tokens:
        payload["max_tokens"] = retry_max_tokens
        status, response = post_anthropic_message(proxy_base_url, payload, timeout=timeout)
        assistant_text = _assistant_text(response)

    assert status == 200
    _assert_anthropic_text_response(response)
    assert assistant_text

    return _append_assistant_turn(messages, response), assistant_text


def _assert_mini_project_turn_1(text: str) -> None:
    assert "budget_parser.py" in text
    assert "def parse_budget_lines(" in text
    assert "ValueError" in text


def _assert_mini_project_turn_2(text: str) -> None:
    assert "budget_parser.py" in text
    assert "test_budget_parser.py" in text
    assert "pytest" in text
    assert "comment" in text.lower() or "startswith" in text.lower()
    assert "blank" in text.lower() or "strip()" in text
    assert "parse_budget_lines" in text


def _assert_mini_project_turn_3(text: str) -> None:
    assert "budget_parser.py" in text or "test_budget_parser.py" in text
    assert "ValueError" in text
    assert "duplicate" in text.lower()
    assert "test_" in text


def _extract_project_files(text: str) -> dict[str, str]:
    files: dict[str, str] = {}

    file_pattern = re.compile(
        r"FILE:\s*(?P<filename>[^\n]+)\n```(?:python)?\n(?P<code>.*?)```",
        re.DOTALL,
    )
    for match in file_pattern.finditer(text):
        files[match.group("filename").strip()] = match.group("code").strip() + "\n"

    code_block_pattern = re.compile(r"```python\n(?P<code>.*?)```", re.DOTALL)
    for match in code_block_pattern.finditer(text):
        code_block = match.group("code").strip()
        if not code_block:
            continue
        first_line, _, remainder = code_block.partition("\n")
        candidate = first_line.strip()
        if candidate.startswith("# ") and candidate.endswith(".py"):
            files[candidate[2:].strip()] = remainder.strip() + "\n"

    return files


def _update_project_files(project_files: dict[str, str], assistant_text: str) -> None:
    extracted = _extract_project_files(assistant_text)
    assert extracted, assistant_text
    project_files.update(extracted)


def _assert_generated_project_passes(project_files: dict[str, str]) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        for filename, content in project_files.items():
            (tmp_path / filename).write_text(content)

        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, (
            f"Generated project failed.\nstdout:\n{result.stdout}\n\nstderr:\n{result.stderr}"
        )


def _run_live_mini_project(
    project_root: Path,
    live_upstream_api_base: str,
    *,
    upstream_model: str,
    api_key: str,
    turn_1_max_tokens: int,
    turn_2_max_tokens: int,
    turn_3_max_tokens: int,
    retry_turn_1_max_tokens: int | None = None,
    retry_turn_2_max_tokens: int | None = None,
    retry_turn_3_max_tokens: int | None = None,
) -> None:
    messages = [{"role": "user", "content": MINI_PROJECT_TURN_1}]
    project_files: dict[str, str] = {}

    with run_proxy(
        project_root,
        upstream_api_base=live_upstream_api_base,
        big_model=upstream_model,
        upstream_api_key=api_key,
    ) as proxy:
        messages, turn_1 = _run_live_turn(
            proxy.base_url,
            messages,
            max_tokens=turn_1_max_tokens,
            temperature=0,
            retry_max_tokens=retry_turn_1_max_tokens,
        )
        _assert_mini_project_turn_1(turn_1)
        _update_project_files(project_files, turn_1)

        messages.append({"role": "user", "content": MINI_PROJECT_TURN_2})
        messages, turn_2 = _run_live_turn(
            proxy.base_url,
            messages,
            max_tokens=turn_2_max_tokens,
            temperature=0,
            retry_max_tokens=retry_turn_2_max_tokens,
        )
        _assert_mini_project_turn_2(turn_2)
        _update_project_files(project_files, turn_2)

        messages.append({"role": "user", "content": MINI_PROJECT_TURN_3})
        _, turn_3 = _run_live_turn(
            proxy.base_url,
            messages,
            max_tokens=turn_3_max_tokens,
            temperature=0,
            retry_max_tokens=retry_turn_3_max_tokens,
        )
        _assert_mini_project_turn_3(turn_3)
        _update_project_files(project_files, turn_3)

    _assert_generated_project_passes(project_files)


def test_live_claude_code_to_deepseek(project_root, live_upstream_api_base):
    api_key = _require_live_key()
    payload = anthropic_messages_payload(
        system=CLAUDE_CODE_SYSTEM_PROMPT,
        messages=deepseek_multiturn_messages(),
        tools=[{
            "name": "get_weather",
            "description": "Get the weather for a city.",
            "input_schema": {
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        }],
        thinking={"type": "enabled"},
    )
    payload["temperature"] = 0

    with run_proxy(
        project_root,
        upstream_api_base=live_upstream_api_base,
        big_model="deepseek-v4-pro",
        upstream_api_key=api_key,
    ) as proxy:
        status, response = post_anthropic_message(proxy.base_url, payload, timeout=60)

    assert status == 200
    _assert_anthropic_text_response(response)
    assert "reasoning_content must be passed back" not in str(response)


def test_live_claude_code_to_minimax(project_root, live_upstream_api_base):
    api_key = _require_live_key()
    payload = anthropic_messages_payload(
        system=CLAUDE_CODE_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": "Say hello from MiniMax."}],
    )
    payload["temperature"] = 0

    with run_proxy(
        project_root,
        upstream_api_base=live_upstream_api_base,
        big_model="minimax-m2.7",
        upstream_api_key=api_key,
    ) as proxy:
        status, response = post_anthropic_message(proxy.base_url, payload, timeout=60)

    assert status == 200
    _assert_anthropic_text_response(response)


def test_live_long_session_deepseek_mini_project(project_root, live_upstream_api_base):
    api_key = _require_live_key()
    _run_live_mini_project(
        project_root,
        live_upstream_api_base,
        upstream_model="deepseek-v4-pro",
        api_key=api_key,
        turn_1_max_tokens=1500,
        turn_2_max_tokens=2600,
        turn_3_max_tokens=1800,
        retry_turn_1_max_tokens=3000,
        retry_turn_2_max_tokens=3600,
        retry_turn_3_max_tokens=2600,
    )


def test_live_long_session_minimax_mini_project(project_root, live_upstream_api_base):
    api_key = _require_live_key()
    _run_live_mini_project(
        project_root,
        live_upstream_api_base,
        upstream_model="minimax-m2.7",
        api_key=api_key,
        turn_1_max_tokens=1200,
        turn_2_max_tokens=1200,
        turn_3_max_tokens=1000,
    )


def test_live_long_session_qwen_mini_project(project_root, live_upstream_api_base):
    api_key = _require_live_key()
    _run_live_mini_project(
        project_root,
        live_upstream_api_base,
        upstream_model="qwen3.6-plus",
        api_key=api_key,
        turn_1_max_tokens=2200,
        turn_2_max_tokens=2600,
        turn_3_max_tokens=2200,
    )


@pytest.mark.xfail(
    reason=(
        "kimi-k2.6 currently breaks on Claude Code /v1/messages multi-turn replay "
        "after assistant thinking blocks are fed back through the proxy path."
    ),
    strict=False,
)
def test_live_long_session_kimi_mini_project(project_root, live_upstream_api_base):
    api_key = _require_live_key()
    _run_live_mini_project(
        project_root,
        live_upstream_api_base,
        upstream_model="kimi-k2.6",
        api_key=api_key,
        turn_1_max_tokens=2200,
        turn_2_max_tokens=2600,
        turn_3_max_tokens=2200,
        retry_turn_1_max_tokens=3000,
        retry_turn_2_max_tokens=3200,
        retry_turn_3_max_tokens=3000,
    )


def test_live_long_session_glm_mini_project(project_root, live_upstream_api_base):
    api_key = _require_live_key()
    _run_live_mini_project(
        project_root,
        live_upstream_api_base,
        upstream_model="glm-5.1",
        api_key=api_key,
        turn_1_max_tokens=2200,
        turn_2_max_tokens=2600,
        turn_3_max_tokens=2200,
        retry_turn_1_max_tokens=3000,
        retry_turn_2_max_tokens=3200,
        retry_turn_3_max_tokens=3000,
    )
