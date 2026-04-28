# Architecture — Opencode Go Reverse Proxy

## Overview

```
┌──────────────┐
│  Claude Code │──Anthropic Messages──┐
├──────────────┤                      │
│  Pi Agent    │──Anthropic Messages──┤
├──────────────┤                      │     ┌─────────────────────────┐
│  Cline       │──Anthropic Messages──┼────▶│  localhost:9797          │
├──────────────┤                      │     │  (LiteLLM fork)          │
│  Aider       │──OpenAI Chat──────┐  │     │                          │
├──────────────┤                   │  │     │  ┌───────────────────┐   │
│  Codex CLI   │──OpenAI Chat──────┤  │     │  │ ProxyCallback     │   │
└──────────────┘                   │  │     │  │ (CustomLogger)    │   │
                                   ▼  ▼     │  │                   │   │
                              LiteLLM reçoit│  │ async_pre_call_   │   │
                              /v1/messages  │  │   hook()          │   │
                              /v1/chat/     │  │   │               │   │
                              completions   │  │   ├─ AgentDetector│   │
                                            │  │   ├─ PromptRewriter│  │
                                            │  │   ├─ ModelMapper  │   │
                                            │  │   └─ TrafficLogger│   │
                                            │  └───────────────────┘   │
                                            │                          │
                                            │  LiteLLM traduit         │
                                            │  Anthropic→OpenAI        │
                                            │                          │
                                            └─────────┬───────────────┘
                                                      │
                                                      ▼
                                           opencode.ai/zen/go/v1
                                           (DeepSeek | Kimi | GLM | Qwen | …)
```

## Component Details

### AgentDetector
Reads HTTP headers from the incoming request and matches them against detection
patterns in `config/agents/*.yaml`. Returns an agent ID like `claude-code`,
`pi-agent`, or `cline`. Falls back to `unknown`.

### PromptRewriter
Two-phase transformation:
1. **Strip**: Removes agent-specific identity content (model catalog, CLI docs,
   API references, billing headers) using regex rules from the agent's YAML file.
2. **Inject**: Appends a model-specific identity block loaded from
   `identities/<family>.txt` (e.g., "You are DeepSeek V4 behind a translation proxy").

The injection is idempotent — if the identity block is already present, it won't
be added again.

### ModelMapper
Resolves Claude model names (e.g., `claude-sonnet-4-6`) to upstream Opencode
model names (e.g., `deepseek-v4-pro`) using a tier-based system:

- **big** tier: Claude Opus and Sonnet models → user's chosen "big" model
- **fast** tier: Claude Haiku models → user's chosen "fast" model
- **overrides**: exact model name → upstream model (bypasses tiers)

### IdentityLoader
Loads identity templates from the `identities/` directory. Matches the upstream
model name against family keywords (deepseek, kimi, glm, qwen, mimo, minimax)
and returns the corresponding `.txt` file content. Falls back to `_default.txt`
for unknown models.

### TrafficLogger
Writes request/response pairs to a JSONL file with rotation support. Can be
toggled on/off via config.

### ProxyCallback
LiteLLM `CustomLogger` that wires all components together in `async_pre_call_hook()`.
Also implements `async_log_success_event()` and `async_log_failure_event()` for
traffic observability.

## Relationship with LiteLLM

This project is a **surcouche** on LiteLLM. It does NOT modify LiteLLM code.
The required LiteLLM modifications (for DeepSeek V4 compatibility) live in a
separate fork: `github.com/0xjacq/litellm-opencode` (branch `opencode-proxy`).

The proxy uses these LiteLLM public APIs:
- `CustomLogger.async_pre_call_hook()` — request interception
- `Router.set_model_list()` — dynamic model provisioning
- Standard `litellm_config.yaml` format with `litellm_settings` and `general_settings`
- `use_chat_completions_url_for_anthropic_messages: true` — Anthropic→OpenAI translation

## Configuration

### config/config.yaml
Central user configuration. Controls routing (which Opencode model maps to which
Claude tier), agent detection rules path, identity templates path, and logging.

All values can be overridden via `OCGO_*` environment variables.

### config/agents/*.yaml
One file per supported agent. Each file contains:
- **detection**: User-Agent patterns and header patterns to identify the agent
- **strip_patterns**: Regex patterns for lines to remove
- **named_sections**: Markdown heading blocks to strip
- **line_markers**: Substrings that cause the whole line to be removed
- **inline_refs**: Regex patterns for inline text to remove

### litellm_config.yaml
Standard LiteLLM config. Contains only `litellm_settings` (callbacks,
drop_params, use_chat_completions_url_for_anthropic_messages). The `model_list`
is **not** stored here — it is generated dynamically at startup by the CLI.

## Startup Flow

1. `ocgo-proxy start` reads `config/config.yaml`
2. Optionally discovers models from Opencode's `/v1/models` endpoint
3. Initializes `ProxyCallback` (which initializes all sub-components)
4. Generates `litellm_config.generated.yaml` with the full `model_list`
5. Launches LiteLLM with the generated config

## Request Flow

1. Agent sends Anthropic Messages API request to `localhost:9797/v1/messages`
2. LiteLLM parses the request and triggers `ProxyCallback.async_pre_call_hook()`
3. AgentDetector identifies the agent from HTTP headers
4. PromptRewriter strips agent identity and injects model identity
5. LiteLLM translates the request from Anthropic to OpenAI format
6. Request forwarded to `opencode.ai/zen/go/v1/chat/completions`
7. Response translated back to Anthropic format
8. TrafficLogger records the request/response pair
9. Agent receives the response
