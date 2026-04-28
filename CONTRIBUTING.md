# Contributing to Opencode Go Reverse Proxy

## Development Setup

```bash
git clone https://github.com/0xjacq/opencode-go-reverse-proxy.git
cd opencode-go-reverse-proxy
python3 -m venv venv
source venv/bin/activate
pip install -e .
```

Install test dependencies:

```bash
pip install pytest pytest-asyncio
```

## Project Structure

```
src/
  agent_detector.py    ← detects which AI agent sent the request
  prompt_rewriter.py   ← strips agent identity, injects model identity
  model_mapper.py      ← resolves Claude model names → upstream models
  model_discovery.py   ← fetches available models from Opencode API
  identity_loader.py   ← loads per-model-family identity templates
  traffic_logger.py    ← JSONL traffic logging with rotation
  proxy_hooks.py       ← LiteLLM CustomLogger callback (wires everything)
  cli.py               ← CLI (start, test, discover-models, show-diff)
  config.py            ← YAML config loader with env var overrides

config/
  config.yaml          ← user configuration
  agents/
    claude-code.yaml   ← stripping rules for Claude Code
    pi-agent.yaml      ← stripping rules for Pi Agent
    cline.yaml         ← stripping rules for Cline
    _default.yaml      ← fallback for unknown agents

identities/
  deepseek.txt         ← identity block for DeepSeek models
  kimi.txt             ← identity block for Kimi models
  ...
  _default.txt         ← fallback for unknown models
```

## Architecture

This project is a **surcouche** on LiteLLM. It uses only LiteLLM's public APIs:

- `CustomLogger.async_pre_call_hook()` — intercepts requests before upstream call
- `Router.set_model_list()` — provisions models dynamically
- Standard `litellm_config.yaml` format

No LiteLLM code is modified here. The required LiteLLM patches live in a separate
fork: `github.com/0xjacq/litellm-opencode` (branch `opencode-proxy`).

### Request Pipeline

```
Agent sends request → LiteLLM receives → async_pre_call_hook()
  1. AgentDetector.detect(headers)        → agent_id
  2. AgentDetector.get_rules(agent_id)    → stripping rules
  3. PromptRewriter.strip(system, rules)  → stripped system prompt
  4. ModelMapper.resolve(model)           → upstream model ID
  5. IdentityLoader.load(upstream)        → model identity block
  6. PromptRewriter.inject(system, id)    → final system prompt
  → LiteLLM sends to Opencode
```

## Adding a New Agent

1. Create `config/agents/<agent-id>.yaml` with:
   - `detection` section (user_agent_patterns, header_patterns)
   - Stripping rules (strip_patterns, named_sections, line_markers, inline_refs)
2. Add tests in `tests/test_prompt_rewriter.py`
3. See `config/agents/claude-code.yaml` for a complete example

## Adding a New Model Family

1. Create `identities/<family>.txt` — an identity block following the existing format
2. Add the family keyword to `_KEYWORD_FAMILIES` in `src/identity_loader.py`
3. Add tests in `tests/test_identity_loader.py`

## Running Tests

```bash
ocgo-proxy test
# or directly:
python -m pytest tests/ -v
```

## Related Repositories

- [litellm-opencode](https://github.com/0xjacq/litellm-opencode) — LiteLLM fork with Opencode Go patches
- [opencode.ai](https://opencode.ai) — Opencode Go model platform
- [BerriAI/litellm](https://github.com/BerriAI/litellm) — Upstream LiteLLM
