import logging
import time
from dataclasses import dataclass
from typing import List, Optional
from urllib.request import Request, urlopen
from urllib.error import URLError
import json

logger = logging.getLogger(__name__)

_CACHE: Optional[dict] = None
_CACHE_TTL = 3600  # 1 hour


@dataclass
class ModelInfo:
    id: str
    owned_by: str = ""
    api_type: str = "openai_compatible"

    @classmethod
    def from_api_dict(cls, data: dict) -> "ModelInfo":
        return cls(
            id=data.get("id", ""),
            owned_by=data.get("owned_by", ""),
            api_type=data.get("api_type", "openai_compatible"),
        )


def discover_models(
    api_base: str = "https://opencode.ai/zen/go/v1",
    api_key: Optional[str] = None,
    cache_ttl: int = 3600,
) -> List[ModelInfo]:
    """Fetch available models from Opencode's /v1/models endpoint.

    Returns cached results if within TTL. Returns empty list on failure
    (never crashes).
    """
    global _CACHE, _CACHE_TTL

    if _CACHE is not None and _CACHE.get("_ts", 0) + cache_ttl > time.time():
        return _CACHE.get("_models", [])

    models_url = api_base.rstrip("/") + "/models"
    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (ocgo-proxy)",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        req = Request(models_url, headers=headers)
        with urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read())

        raw_models = body.get("data", body.get("models", []))
        models = [ModelInfo.from_api_dict(m) for m in raw_models]

        _CACHE = {"_ts": time.time(), "_models": models}
        logger.info("ModelDiscovery: found %d models at %s", len(models), models_url)
        return models

    except Exception as e:
        logger.warning("ModelDiscovery: could not fetch models from %s: %s", models_url, e)
        return _CACHE.get("_models", []) if _CACHE else []


def invalidate_cache() -> None:
    """Clear the model discovery cache."""
    global _CACHE
    _CACHE = None
