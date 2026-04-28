import logging
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# Model ID keywords → identity template file (without .txt suffix).
# Order matters — first match wins. "deepseek" must be checked before "seek"
# would accidentally match something unrelated.
_KEYWORD_FAMILIES = [
    "deepseek",
    "kimi",
    "glm",
    "qwen",
    "mimo",
    "minimax",
]


class IdentityLoader:
    """Loads identity injection templates for upstream model families.

    Matches model IDs against known family keywords:
      'deepseek-v4-pro' → identities/deepseek.txt
      'kimi-k2.6'       → identities/kimi.txt
      'unknown-model'   → identities/_default.txt
    """

    def __init__(self, identities_dir: str) -> None:
        self._dir = Path(identities_dir)
        self._cache: Dict[str, str] = {}

    def load(self, upstream_model_id: str) -> str:
        """Load the identity block for a given upstream model ID."""
        if upstream_model_id in self._cache:
            return self._cache[upstream_model_id]

        family = self._resolve_family(upstream_model_id)
        path = self._dir / f"{family}.txt"
        if not path.exists():
            path = self._dir / "_default.txt"

        try:
            content = path.read_text().strip()
        except FileNotFoundError:
            logger.warning("IdentityLoader: no template found for %s, using empty string", upstream_model_id)
            content = ""

        self._cache[upstream_model_id] = content
        return content

    def _resolve_family(self, model_id: str) -> str:
        """Match model ID to a known family keyword."""
        lower = model_id.lower()
        for keyword in _KEYWORD_FAMILIES:
            if keyword in lower:
                return keyword
        return "_default"

    def list_available(self) -> List[str]:
        """Return list of known model family keywords."""
        return _KEYWORD_FAMILIES.copy()

    def preload_all(self) -> None:
        """Preload and cache all available identity templates."""
        for family in _KEYWORD_FAMILIES:
            self.load(family)
        self.load("_default")
