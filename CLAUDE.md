# CLAUDE.md

This file provides guidance to Claude Code when working with this repository.

## Project Overview

Reverse proxy for Claude Code, Pi Agent, Cline and other AI agents with Opencode Go backend.
Built as a surcouche on LiteLLM using only public APIs (CustomLogger, Router).

## Commands

```bash
# Start the proxy (port 9797)
./scripts/start.sh
# or: ocgo-proxy start

# Run tests
ocgo-proxy test
# or: python -m pytest tests/ -v

# Discover available Opencode models
ocgo-proxy discover-models

# Visualize before/after of system prompt rewriting
ocgo-proxy show-diff --agent claude-code --model deepseek-v4-pro < prompt.txt

# Health check
curl http://127.0.0.1:9797/health

# List available models
curl http://127.0.0.1:9797/v1/models
```

## Architecture

```
Agent → LiteLLM → ProxyCallback.async_pre_call_hook()
                     ├─ AgentDetector (headers → agent_id)
                     ├─ PromptRewriter (strip agent + inject model)
                     ├─ ModelMapper (Claude model → upstream)
                     └─ TrafficLogger (JSONL logging)
                                → opencode.ai/zen/go/v1
```

## Key Files

- `src/proxy_hooks.py` — Central LiteLLM CustomLogger callback
- `src/agent_detector.py` — Detects which agent sent the request
- `src/prompt_rewriter.py` — Strips agent identity, injects model identity
- `src/model_mapper.py` — Maps Claude models to upstream Opencode models
- `src/identity_loader.py` — Loads per-model-family identity templates
- `src/model_discovery.py` — Fetches available models from Opencode API
- `src/traffic_logger.py` — JSONL traffic logging with rotation
- `src/config.py` — YAML config loader with env var overrides
- `src/cli.py` — CLI entry point
- `config/config.yaml` — User configuration
- `config/agents/*.yaml` — Agent-specific stripping rules
- `identities/*.txt` — Model-specific identity templates
- `litellm_config.yaml` — LiteLLM settings (callbacks, format handling)

## Adding a new agent

1. Create `config/agents/<agent-id>.yaml` with detection patterns and stripping rules
2. See `config/agents/claude-code.yaml` for the canonical example

## Adding a new model family

1. Create `identities/<family>.txt`
2. Add the keyword to `_KEYWORD_FAMILIES` in `src/identity_loader.py`

## Dependencies

- **LiteLLM fork**: `github.com/0xjacq/litellm-opencode` (branch `opencode-proxy`)
  Contains patches for DeepSeek V4 compatibility. Update strategy: rebase on
  upstream tag, resolve conflicts, push `opencode-proxy`.
