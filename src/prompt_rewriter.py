import logging
import re
from typing import List

from .identity_loader import IdentityLoader
from .agent_detector import AgentRules

logger = logging.getLogger(__name__)


def _find_block_end(text: str, start_pos: int, end_patterns: List[str]) -> int:
    """Find the end of a markdown block section."""
    earliest = len(text)
    for pattern in end_patterns:
        for match in re.finditer(pattern, text[start_pos:]):
            pos = start_pos + match.start()
            if pos > start_pos and pos < earliest:
                earliest = pos
                break
    return earliest


def _strip_block(text: str, start_marker: str, end_patterns: List[str]) -> str:
    """Remove a markdown block starting with start_marker and ending at end_patterns."""
    idx = text.find(start_marker)
    if idx == -1:
        return text
    end = _find_block_end(text, idx + len(start_marker) + 1, end_patterns)
    return text[:idx].rstrip() + "\n\n" + text[end:].lstrip()


class PromptRewriter:
    """Rewrites system prompts: strips agent identity, injects model identity.

    The stripping step removes content that identifies the agent (e.g.,
    "You are Claude Code") using agent-specific rules from YAML config files.

    The injection step appends a model-specific identity block (e.g.,
    "You are DeepSeek V4 behind a proxy") so the upstream model knows what
    it is and which tools to use.
    """

    def __init__(self, identity_loader: IdentityLoader) -> None:
        self._identity = identity_loader

    def rewrite(
        self,
        text: str,
        agent_rules: AgentRules,
        upstream_model_id: str,
    ) -> str:
        """Full pipeline: strip agent identity, inject model identity.

        Args:
            text: Raw system prompt from the agent.
            agent_rules: Rules for this specific agent.
            upstream_model_id: The upstream model name (used to pick identity).

        Returns:
            Rewritten system prompt.
        """
        stripped = self.strip(text, agent_rules)
        return self.inject_identity(stripped, upstream_model_id)

    def strip(self, text: str, rules: AgentRules) -> str:
        """Apply agent-specific stripping rules to remove agent identity content."""
        if not text:
            return text

        original = text

        # 1. Strip identity patterns (single-line regexes).
        for pattern in rules.compiled_strip:
            text = pattern.sub("", text)

        # 2. Strip named markdown sections.
        for section in rules.named_sections:
            start = section.get("start", "")
            end_after = section.get("end_after", [])
            if start and start in text:
                text = _strip_block(text, start, end_after)

        # 3. Strip lines containing known markers.
        if any(marker in text for marker in rules.line_markers):
            lines = text.split("\n")
            lines = [l for l in lines if not any(m in l for m in rules.line_markers)]
            text = "\n".join(lines)

        # 4. Strip inline references.
        for pattern in rules.compiled_refs:
            text = pattern.sub("", text)

        # 5. Clean up excessive blank lines.
        text = re.sub(r"\n{3,}", "\n\n", text)

        if text != original:
            logger.info(
                "PromptRewriter: stripped agent=%s (%d → %d chars)",
                rules.agent_id,
                len(original),
                len(text),
            )

        return text

    def inject_identity(self, text: str, upstream_model_id: str) -> str:
        """Append the model-specific identity block (idempotent)."""
        if not text:
            return text

        identity_block = self._identity.load(upstream_model_id)
        if not identity_block:
            return text

        # Idempotency: skip if the block is already present.
        if identity_block in text:
            return text

        text = text.rstrip() + "\n\n" + identity_block + "\n"
        logger.info("PromptRewriter: injected identity for %s", upstream_model_id)
        return text
