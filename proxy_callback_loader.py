"""Load the proxy callback through a normal import path for LiteLLM."""

from src.proxy_hooks import _get_callback

proxy_callback = _get_callback()
