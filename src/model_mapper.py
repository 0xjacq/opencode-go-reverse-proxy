import logging
from typing import Dict, Optional

from .config import RoutingConfig

logger = logging.getLogger(__name__)

# Known Claude model name patterns → tier.
# This could be in a YAML file, but it rarely changes and avoids config churn.
_TIER_PATTERNS: Dict[str, str] = {
    # Big tier — Opus and Sonnet models.
    "claude-opus": "big",
    "claude-sonnet": "big",
    "claude-3-opus": "big",
    "claude-3.5-sonnet": "big",
    "claude-3-sonnet": "big",
    # Fast tier — Haiku models.
    "claude-haiku": "fast",
    "claude-3.5-haiku": "fast",
    "claude-3-haiku": "fast",
}


class ModelMapper:
    """Maps Claude Code model names to upstream Opencode model names.

    Lookup order:
      1. Exact match in config overrides.
      2. Tier match (big/fast) from patterns above.
      3. Fallback to 'big' tier.
    """

    def __init__(self, routing: RoutingConfig) -> None:
        self._overrides = routing.overrides
        self._categories = routing.categories

    def resolve(self, claude_model: str) -> str:
        """Resolve a single Claude model name to an upstream Opencode model."""
        # 1. Exact override.
        if claude_model in self._overrides:
            upstream = self._overrides[claude_model]
            logger.debug("ModelMapper: override %s → %s", claude_model, upstream)
            return upstream

        # 2. Tier match.
        tier = self._resolve_tier(claude_model)
        upstream = self._categories.get(tier, self._categories.get("big", "deepseek-v4-pro"))
        logger.debug("ModelMapper: %s → %s (tier=%s)", claude_model, upstream, tier)
        return upstream

    @staticmethod
    def _resolve_tier(claude_model: str) -> str:
        lower = claude_model.lower()
        for pattern, tier in _TIER_PATTERNS.items():
            if lower.startswith(pattern):
                return tier
        return "big"

    def resolve_all(self) -> Dict[str, str]:
        """Resolve all known Claude model patterns to upstream models.

        Used to generate the litellm model_list at startup.
        """
        # Build representative model names for each tier pattern.
        models: Dict[str, str] = {}
        for pattern, tier in _TIER_PATTERNS.items():
            # Use a representative model name for each pattern.
            model_name = self._representative_name(pattern)
            upstream = self._categories.get(tier, self._categories.get("big", "deepseek-v4-pro"))
            models[model_name] = upstream

        # Add explicit overrides.
        for claude_model, upstream in self._overrides.items():
            models[claude_model] = upstream

        return models

    @staticmethod
    def _representative_name(pattern: str) -> str:
        """Generate a representative model name for a tier pattern."""
        if "opus" in pattern:
            return "claude-opus-4-7"
        if "3.5-sonnet" in pattern:
            return "claude-3-5-sonnet-20241022"
        if "3-sonnet" in pattern:
            return "claude-3-sonnet-20240229"
        if "sonnet" in pattern:
            return "claude-sonnet-4-6"
        if "3.5-haiku" in pattern:
            return "claude-3-5-haiku-20241022"
        if "3-haiku" in pattern:
            return "claude-3-haiku-20240307"
        if "haiku" in pattern:
            return "claude-haiku-4-5"
        return "claude-sonnet-4-6"
