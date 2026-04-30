import json

import pytest

from tests.conftest import (
    CLAUDE_CODE_SYSTEM_PROMPT,
    anthropic_messages_payload,
    deepseek_multiturn_messages,
    post_anthropic_message,
    run_proxy,
)


def _extract_system_text(upstream_request):
    for message in upstream_request["messages"]:
        if message.get("role") != "system":
            continue
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "\n".join(
                block.get("text", "")
                for block in content
                if isinstance(block, dict) and "text" in block
            )
    return ""


@pytest.mark.e2e
def test_e2e_claude_code_to_deepseek_preserves_reasoning_content(project_root, identity_loader, mock_upstream):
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

    with run_proxy(project_root, upstream_api_base=mock_upstream.base_url, big_model="deepseek-v4-pro") as proxy:
        status, response = post_anthropic_message(proxy.base_url, payload)

    assert status == 200
    assert response["type"] == "message"
    assert response["role"] == "assistant"
    assert response["content"][0]["type"] == "text"
    assert response["content"][0]["text"]

    assert len(mock_upstream.requests) == 1
    upstream_request = mock_upstream.requests[0]["json"]
    upstream_dump = json.dumps(upstream_request)
    system_text = _extract_system_text(upstream_request)
    assistant_messages = [message for message in upstream_request["messages"] if message.get("role") == "assistant"]

    assert upstream_request["model"] == "deepseek-v4-pro"
    assert upstream_request["thinking"] == {"type": "enabled"}
    assert "Claude Model Catalog" not in upstream_dump
    assert "claude-opus-4-7" not in upstream_dump
    assert identity_loader.load("deepseek-v4-pro") in system_text
    assert assistant_messages[0]["reasoning_content"] == "I should inspect the tool result first."
    assert "thinking_blocks" not in assistant_messages[0]


@pytest.mark.e2e
def test_e2e_claude_code_to_minimax_returns_anthropic_response(project_root, identity_loader, mock_upstream):
    payload = anthropic_messages_payload(
        system=[
            {"type": "text", "text": CLAUDE_CODE_SYSTEM_PROMPT},
            {"type": "cache_control", "cache_control": {"type": "ephemeral"}},
        ],
        messages=[{"role": "user", "content": "Say hello from MiniMax."}],
    )

    with run_proxy(project_root, upstream_api_base=mock_upstream.base_url, big_model="minimax-m2.7") as proxy:
        status, response = post_anthropic_message(proxy.base_url, payload)

    assert status == 200
    assert response["type"] == "message"
    assert response["role"] == "assistant"
    assert response["content"][0]["type"] == "text"
    assert response["content"][0]["text"]

    assert len(mock_upstream.requests) == 1
    upstream_request = mock_upstream.requests[0]["json"]
    upstream_dump = json.dumps(upstream_request)
    system_text = _extract_system_text(upstream_request)

    assert upstream_request["model"] == "minimax-m2.7"
    assert "Claude Model Catalog" not in upstream_dump
    assert identity_loader.load("minimax-m2.7") in system_text
