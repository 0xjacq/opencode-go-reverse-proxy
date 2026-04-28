"""LiteLLM CustomLogger callback for Opencode Go reverse proxy.

This is the central integration point — it wires together:
  - AgentDetector   → detects which agent sent the request
  - ModelMapper      → resolves Claude model name → upstream Opencode model
  - PromptRewriter   → strips agent identity, injects model identity
  - TrafficLogger    → logs request/response to JSONL

Registered via litellm_config.yaml:
    litellm_settings:
      callbacks:
        - src.proxy_hooks.proxy_callback
"""

import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional

from litellm.integrations.custom_logger import CustomLogger

from .agent_detector import AgentDetector
from .config import Config
from .identity_loader import IdentityLoader
from .model_mapper import ModelMapper
from .prompt_rewriter import PromptRewriter
from .traffic_logger import TrafficLogger

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level callback instance (built by init_callback)
# ---------------------------------------------------------------------------

proxy_callback: Optional["ProxyCallback"] = None


def _get_callback() -> "ProxyCallback":
    """Lazy-init the callback if not already done (import-time fallback)."""
    global proxy_callback
    if proxy_callback is None:
        from .config import Config
        proxy_callback = ProxyCallback(Config.load("config/config.yaml"))
    return proxy_callback


def init_callback(config: Config) -> "ProxyCallback":
    """Initialize the module-level callback from a Config object.

    Called from cli.py before launching the proxy.
    """
    global proxy_callback
    proxy_callback = ProxyCallback(config)
    return proxy_callback


# ---------------------------------------------------------------------------
# System prompt extraction helpers
# ---------------------------------------------------------------------------


def _extract_system_text(data: dict) -> str:
    """Extract the system prompt text from request data.

    Handles both Anthropic format (top-level `system` key) and OpenAI format
    (system message in `messages` array).
    """
    # Anthropic format: top-level system key.
    system = data.get("system")
    if system:
        if isinstance(system, str):
            return system
        if isinstance(system, list):
            parts = [b.get("text", "") if isinstance(b, dict) else str(b) for b in system]
            return "\n".join(parts)

    # OpenAI format: system role in messages array.
    for msg in data.get("messages", []):
        if isinstance(msg, dict) and msg.get("role") == "system":
            content = msg.get("content", "")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                parts = [b.get("text", "") if isinstance(b, dict) else str(b) for b in content]
                return "\n".join(parts)

    return ""


def _get_headers(data: dict) -> dict:
    """Try to extract HTTP headers from request metadata."""
    metadata = data.get("metadata", {})
    if isinstance(metadata, dict):
        return metadata.get("headers", metadata)
    return {}


# ---------------------------------------------------------------------------
# ProxyCallback
# ---------------------------------------------------------------------------


class ProxyCallback(CustomLogger):
    """Model-agnostic, multi-agent LiteLLM callback."""

    def __init__(self, config: Config) -> None:
        super().__init__()
        self._config = config
        self._agent_detector = AgentDetector(config.agents.rules_dir)
        self._model_mapper = ModelMapper(config.routing)
        self._identity_loader = IdentityLoader(config.identities.templates_dir)
        self._prompt_rewriter = PromptRewriter(self._identity_loader)
        self._traffic_logger = TrafficLogger(config.logging, config.project_root)

        # Preload identity templates.
        self._identity_loader.preload_all()

    # ── pre-call hook (request interception) ──────────────────────────

    async def async_pre_call_hook(
        self,
        user_api_key_dict: Any,
        cache: Any,
        data: dict,
        call_type: str,
    ) -> Optional[Any]:
        """Intercept requests before the upstream call."""
        print(f"\n>>> ocgo-proxy: ENTERED call_type={call_type}", file=sys.stderr, flush=True)

        if call_type not in (
            "completion",
            "acompletion",
            "anthropic_messages",
            "atext_completion",
            "text_completion",
        ):
            print(f">>> ocgo-proxy: SKIPPING call_type={call_type}", file=sys.stderr, flush=True)
            return None

        messages = data.get("messages")
        if not messages:
            print(f">>> ocgo-proxy: SKIPPING no messages", file=sys.stderr, flush=True)
            return None

        print(f">>> ocgo-proxy: PROCESSING {len(messages)} messages", file=sys.stderr, flush=True)

        try:
            modified = False

            # 1. Detect agent from HTTP headers, with content-based fallback.
            headers = _get_headers(data)
            agent_id = self._agent_detector.detect(headers)
            if agent_id == "unknown":
                system_text = _extract_system_text(data)
                agent_id = self._agent_detector.detect_from_content(system_text)
            agent_rules = self._agent_detector.get_rules(agent_id)

            # 2. Resolve model.
            claude_model = data.get("model", "unknown")
            upstream_model = self._model_mapper.resolve(claude_model)
            upstream_short = upstream_model.replace("openai/", "")

            print(f">>> ocgo-proxy: agent={agent_id} model={claude_model} → {upstream_short}", file=sys.stderr, flush=True)

            # 3. Debug dump of raw system prompt.
            self._debug_dump("prompt_avant.txt", _extract_system_text(data))

            # 4. Rewrite system prompt — Anthropic format.
            if "system" in data and data["system"]:
                modified |= self._rewrite_system_field(data, "system", agent_rules, upstream_short)

            # 5. Rewrite system prompt — OpenAI format (in messages array).
            new_messages = []
            for msg in data.get("messages", []):
                if msg.get("role") == "system":
                    content = msg.get("content", "")
                    if isinstance(content, str):
                        rewritten = self._prompt_rewriter.rewrite(content, agent_rules, upstream_short)
                        if rewritten != content:
                            modified = True
                            new_messages.append({"role": "system", "content": rewritten})
                        else:
                            new_messages.append(msg)
                    elif isinstance(content, list):
                        text_parts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
                        non_text = [b for b in content if not (isinstance(b, dict) and b.get("type") == "text")]
                        if text_parts:
                            combined = "\n".join(text_parts)
                            rewritten = self._prompt_rewriter.rewrite(combined, agent_rules, upstream_short)
                            if rewritten != combined:
                                modified = True
                                new_messages.append({"role": "system", "content": [{"type": "text", "text": rewritten}] + non_text})
                            else:
                                new_messages.append(msg)
                        else:
                            new_messages.append(msg)
                    else:
                        new_messages.append(msg)
                else:
                    new_messages.append(msg)

            if modified:
                data["messages"] = new_messages
                self._debug_dump("prompt_apres.txt", _extract_system_text(data))

        except Exception:
            logger.exception("ocgo-proxy: error in async_pre_call_hook, passing through")

        return None

    def _rewrite_system_field(self, data: dict, key: str, agent_rules: Any, upstream_model: str) -> bool:
        """Rewrite the system prompt in a top-level field (Anthropic format)."""
        system_content = data[key]
        if isinstance(system_content, str):
            rewritten = self._prompt_rewriter.rewrite(system_content, agent_rules, upstream_model)
            if rewritten != system_content:
                data[key] = rewritten
                return True
        elif isinstance(system_content, list):
            text_parts = []
            non_text = []
            for block in system_content:
                if isinstance(block, dict) and block.get("type") == "text":
                    text_parts.append(block.get("text", ""))
                else:
                    non_text.append(block)
            if text_parts:
                combined = "\n".join(text_parts)
                rewritten = self._prompt_rewriter.rewrite(combined, agent_rules, upstream_model)
                if rewritten != combined:
                    data[key] = [{"type": "text", "text": rewritten}] + non_text
                    return True
        return False

    def _debug_dump(self, filename: str, content: str) -> None:
        if not self._config.logging.debug_dump_prompts:
            return
        try:
            path = self._config.project_root / filename
            path.write_text(content)
        except Exception:
            pass

    # ── post-call hooks (traffic logging) ─────────────────────────────

    async def async_log_success_event(
        self, kwargs: Any, response_obj: Any, start_time: Any, end_time: Any
    ) -> None:
        """Log successful request/response to traffic log."""
        try:
            request_data = kwargs.get("data") or kwargs
            tools = request_data.get("tools")
            if not tools and "optional_params" in kwargs:
                tools = kwargs.get("optional_params", {}).get("tools")

            safe_request = {
                "model": request_data.get("model"),
                "messages": request_data.get("messages"),
                "tools": tools,
                "temperature": request_data.get("temperature"),
                "max_tokens": request_data.get("max_tokens"),
            }
            self._traffic_logger.log_success(
                call_id=kwargs.get("litellm_call_id", "unknown"),
                start_time=start_time,
                end_time=end_time,
                cost=kwargs.get("response_cost", 0.0),
                request=safe_request,
                response=response_obj,
            )
        except Exception:
            logger.exception("ocgo-proxy: failed to log success event")

    async def async_log_failure_event(
        self, kwargs: Any, response_obj: Any, start_time: Any, end_time: Any
    ) -> None:
        """Log failed request to traffic log."""
        try:
            self._traffic_logger.log_failure(
                call_id=kwargs.get("litellm_call_id", "unknown"),
                start_time=start_time,
                end_time=end_time,
                error=str(kwargs.get("exception", "")),
            )
        except Exception:
            logger.exception("ocgo-proxy: failed to log failure event")


# ---------------------------------------------------------------------------
# Auto-init at import time so LiteLLM can use the callback immediately.
# If init_callback() was already called (e.g. by CLI), this is a no-op.
# ---------------------------------------------------------------------------
if proxy_callback is None:
    try:
        _get_callback()
        logger.info("ocgo-proxy: auto-initialized callback from config/config.yaml")
    except Exception:
        logger.warning("ocgo-proxy: could not auto-init callback (run ocgo-proxy start first)")
