import pytest

from src.config import AgentsConfig, Config, IdentitiesConfig, LoggingConfig, RoutingConfig
from src.proxy_hooks import ProxyCallback
from tests.conftest import CLAUDE_CODE_SYSTEM_PROMPT


def _build_callback(project_root, *, big_model: str = "deepseek-v4-pro") -> ProxyCallback:
    config = Config(
        project_root=project_root,
        routing=RoutingConfig(
            categories={"big": big_model, "fast": "deepseek-v4-flash"},
            overrides={},
            model_discovery=False,
        ),
        agents=AgentsConfig(rules_dir=str(project_root / "config" / "agents")),
        identities=IdentitiesConfig(templates_dir=str(project_root / "identities")),
        logging=LoggingConfig(enabled=False, debug_dump_prompts=False),
    )
    return ProxyCallback(config)


@pytest.mark.asyncio
async def test_async_pre_call_hook_rewrites_anthropic_system_string_from_headers(project_root, identity_loader):
    callback = _build_callback(project_root, big_model="deepseek-v4-pro")
    data = {
        "model": "claude-opus-4-7",
        "system": "You are Claude Code, Anthropic's official CLI for Claude.\n\nFollow the user's instructions.",
        "messages": [{"role": "user", "content": "Hello"}],
        "metadata": {"headers": {"User-Agent": "claude-cli/2.0.0", "x-claude-code-session-id": "abc123"}},
    }

    await callback.async_pre_call_hook(None, None, data, "anthropic_messages")

    assert "You are Claude Code" not in data["system"]
    assert identity_loader.load("deepseek-v4-pro") in data["system"]


@pytest.mark.asyncio
async def test_async_pre_call_hook_rewrites_anthropic_system_list_for_minimax(project_root, identity_loader):
    callback = _build_callback(project_root, big_model="minimax-m2.7")
    data = {
        "model": "claude-sonnet-4-6",
        "system": [
            {"type": "text", "text": CLAUDE_CODE_SYSTEM_PROMPT},
            {"type": "cache_control", "cache_control": {"type": "ephemeral"}},
        ],
        "messages": [{"role": "user", "content": "Hello"}],
        "metadata": {"headers": {"User-Agent": "claude-cli/2.0.0"}},
    }

    await callback.async_pre_call_hook(None, None, data, "anthropic_messages")

    assert data["system"][0]["type"] == "text"
    assert "Claude Model Catalog" not in data["system"][0]["text"]
    assert identity_loader.load("minimax-m2.7") in data["system"][0]["text"]
    assert data["system"][1] == {"type": "cache_control", "cache_control": {"type": "ephemeral"}}


@pytest.mark.asyncio
async def test_async_pre_call_hook_rewrites_openai_system_message_string(project_root, identity_loader):
    callback = _build_callback(project_root, big_model="deepseek-v4-pro")
    data = {
        "model": "claude-opus-4-7",
        "messages": [
            {"role": "system", "content": CLAUDE_CODE_SYSTEM_PROMPT},
            {"role": "user", "content": "Hello"},
        ],
        "metadata": {"headers": {"User-Agent": "claude-cli/2.0.0"}},
    }

    await callback.async_pre_call_hook(None, None, data, "completion")

    system_message = data["messages"][0]
    assert "Claude Model Catalog" not in system_message["content"]
    assert identity_loader.load("deepseek-v4-pro") in system_message["content"]


@pytest.mark.asyncio
async def test_async_pre_call_hook_rewrites_openai_system_message_list_content(project_root, identity_loader):
    callback = _build_callback(project_root, big_model="deepseek-v4-pro")
    data = {
        "model": "claude-opus-4-7",
        "messages": [
            {
                "role": "system",
                "content": [
                    {"type": "text", "text": CLAUDE_CODE_SYSTEM_PROMPT},
                    {"type": "input_text", "text": "Keep this block."},
                ],
            },
            {"role": "user", "content": "Hello"},
        ],
        "metadata": {"headers": {"User-Agent": "claude-cli/2.0.0"}},
    }

    await callback.async_pre_call_hook(None, None, data, "completion")

    system_message = data["messages"][0]["content"]
    assert system_message[0]["type"] == "text"
    assert "Claude Model Catalog" not in system_message[0]["text"]
    assert identity_loader.load("deepseek-v4-pro") in system_message[0]["text"]
    assert system_message[1] == {"type": "input_text", "text": "Keep this block."}


@pytest.mark.asyncio
async def test_async_pre_call_hook_falls_back_to_content_detection_without_headers(project_root, identity_loader):
    callback = _build_callback(project_root, big_model="deepseek-v4-pro")
    data = {
        "model": "claude-opus-4-7",
        "system": CLAUDE_CODE_SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": "Hello"}],
    }

    await callback.async_pre_call_hook(None, None, data, "anthropic_messages")

    assert "Claude Model Catalog" not in data["system"]
    assert identity_loader.load("deepseek-v4-pro") in data["system"]
