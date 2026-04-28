"""Tests for PromptRewriter — migrated from test_proxy_hooks.py."""

from tests.conftest import CLAUDE_CODE_SYSTEM_PROMPT, PI_AGENT_SYSTEM_PROMPT


class TestClaudeCodeDeepSeek:
    """Tests migrated from the original PoC — Claude Code → DeepSeek."""

    def test_identity_stripped(self, prompt_rewriter, claude_code_rules):
        result = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "deepseek-v4-pro")
        assert "Opus 4.7" not in result
        assert "claude-opus-4-7" not in result

    def test_model_catalog_stripped(self, prompt_rewriter, claude_code_rules):
        result = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "deepseek-v4-pro")
        assert "Claude Model Catalog" not in result

    def test_model_ids_gone(self, prompt_rewriter, claude_code_rules):
        result = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "deepseek-v4-pro")
        for mid in ["claude-opus-4-5", "claude-sonnet-4-5", "claude-haiku-3-5"]:
            assert mid not in result

    def test_anthropic_cli_stripped(self, prompt_rewriter, claude_code_rules):
        result = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "deepseek-v4-pro")
        assert "Anthropic CLI" not in result

    def test_live_docs_stripped(self, prompt_rewriter, claude_code_rules):
        result = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "deepseek-v4-pro")
        assert "platform.claude.com" not in result
        assert "github.com/anthropics/" not in result

    def test_anthropic_key_lines_stripped(self, prompt_rewriter, claude_code_rules):
        result = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "deepseek-v4-pro")
        assert "ANTHROPIC_API_KEY" not in result

    def test_deepseek_identity_injected(self, prompt_rewriter, claude_code_rules, identity_loader):
        result = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "deepseek-v4-pro")
        identity = identity_loader.load("deepseek-v4-pro")
        assert identity in result

    def test_idempotent(self, prompt_rewriter, claude_code_rules):
        result1 = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "deepseek-v4-pro")
        result2 = prompt_rewriter.rewrite(result1, claude_code_rules, "deepseek-v4-pro")
        assert result1 == result2

    def test_harness_preserved(self, prompt_rewriter, claude_code_rules):
        result = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "deepseek-v4-pro")
        assert "Harness Overview" in result

    def test_tool_concepts_stripped(self, prompt_rewriter, claude_code_rules):
        result = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "deepseek-v4-pro")
        assert "Tool Use Concepts" not in result

    def test_empty_input(self, prompt_rewriter, claude_code_rules):
        result = prompt_rewriter.rewrite("", claude_code_rules, "deepseek-v4-pro")
        assert result == ""


class TestClaudeCodeKimi:
    """Claude Code → Kimi (different identity, same stripping)."""

    def test_kimi_identity_injected(self, prompt_rewriter, claude_code_rules, identity_loader):
        result = prompt_rewriter.rewrite(CLAUDE_CODE_SYSTEM_PROMPT, claude_code_rules, "kimi-k2.6")
        identity = identity_loader.load("kimi-k2.6")
        assert identity in result
        # Should NOT contain DeepSeek identity.
        ds_identity = identity_loader.load("deepseek-v4-pro")
        assert ds_identity not in result


class TestUnknownAgent:
    """Unknown agent — uses _default rules and _default identity."""

    def test_unknown_agent_passthrough(self, prompt_rewriter, agent_detector):
        unknown_rules = agent_detector.get_rules("unknown")
        text = "You are an AI assistant. Help the user."
        result = prompt_rewriter.rewrite(text, unknown_rules, "unknown-model")
        # Should still get the default identity injected.
        assert len(result) > len(text)


class TestPiAgent:
    """Pi Agent → generic model."""

    def test_pi_identity_stripped(self, prompt_rewriter, agent_detector):
        rules = agent_detector.get_rules("pi-agent")
        result = prompt_rewriter.strip(PI_AGENT_SYSTEM_PROMPT, rules)
        assert "You are Pi" not in result
        assert "read, write, edit, and bash" in result  # tools preserved
