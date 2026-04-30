# Opencode Go Reverse Proxy

Reverse proxy for Claude Code, Pi Agent, Cline and other AI coding agents  
with any model distributed through [Opencode Go](https://opencode.ai).

## Supported Agents

| Agent | Protocol | Detection | Status |
|---|---|---|---|
| Claude Code | Anthropic Messages | User-Agent header | Stable |
| Pi Agent | Anthropic / OpenAI / Google | User-Agent header | Planned |
| Cline | Anthropic Messages | User-Agent header | Planned |

More to come. See [CONTRIBUTING.md](CONTRIBUTING.md) to add one.

## Supported Models

Any model available on the [Opencode Go](https://opencode.ai/zen/go/v1/models) tier:

| Model Family | Examples | Identity Template |
|---|---|---|
| DeepSeek V4 | `deepseek-v4-pro`, `deepseek-v4-flash` | identities/deepseek.txt |
| Kimi K2 | `kimi-k2.5`, `kimi-k2.6` | identities/kimi.txt |
| GLM | `glm-5`, `glm-5.1` | identities/glm.txt |
| Qwen | `qwen3.6-plus`, `qwen3.5-plus` | identities/qwen.txt |
| MiMo | `mimo-v2-pro`, `mimo-v2.5-pro` | identities/mimo.txt |
| MiniMax | `minimax-m2.7`, `minimax-m2.5` | identities/minimax.txt |

Run `ocgo-proxy discover-models` for the live list.

The checked-in default routing now maps `big` to `glm-5.1` and `fast` to `minimax-m2.7`, which is the best current balance between coding quality and fast-path stability on this proxy path.

## Testing

```bash
# Default suite: unit tests + hermetic E2E proxy tests
ocgo-proxy test

# Equivalent direct pytest invocation
python -m pytest tests/ -m "not live" -v

# Include live upstream verification
ocgo-proxy test --live
```

`ocgo-proxy test --live` requires `UPSTREAM_API_KEY`. The default test command excludes `@pytest.mark.live` so local validation stays deterministic and does not depend on network access.

The LiteLLM dependency is pinned to fork commit `9be1ee224c238cdc418b36362a41cc0755d3383a` from `0xjacq/litellm-opencode`. After syncing that fork with upstream `main`, the remaining fork-specific behavior we still rely on is the DeepSeek reasoning path: DeepSeek deployments must route through LiteLLM's `deepseek/...` provider path so multi-turn Anthropic thinking blocks are converted into `reasoning_content` before the OpenAI-compatible upstream call.

## Quick Start

```bash
# 1. Clone
git clone https://github.com/0xjacq/opencode-go-reverse-proxy.git
cd opencode-go-reverse-proxy

# 2. Configure
cp .env.example .env
# Edit .env — set your UPSTREAM_API_KEY from opencode.ai

# 3. Install
python3 -m venv venv
source venv/bin/activate
pip install -e .

# 4. Start
ocgo-proxy start
# Proxy listening on http://127.0.0.1:9797

# 5. Configure your agent
# Claude Code:
export ANTHROPIC_BASE_URL="http://127.0.0.1:9797"
export ANTHROPIC_API_KEY="sk-any-key"
claude

# Pi Agent (set api.baseUrl in config):
#   "baseUrl": "http://127.0.0.1:9797/v1"
```

## Choosing Your Upstream Model

```bash
# Default checked-in routing: GLM 5.1 for big, MiniMax M2.7 for fast
ocgo-proxy start

# Explicit recommended launch
OCGO_BIG_MODEL=glm-5.1 OCGO_FAST_MODEL=minimax-m2.7 ocgo-proxy start

# Example alternative
OCGO_BIG_MODEL=qwen3.6-plus OCGO_FAST_MODEL=minimax-m2.7 ocgo-proxy start

# Via config file
# Edit config/config.yaml:
#   routing:
#     categories:
#       big: glm-5.1
#       fast: minimax-m2.7
```

- **big**: used for Claude Opus, Claude Sonnet, and equivalent tier models
- **fast**: used for Claude Haiku and equivalent tier models

## Health Check

```bash
curl http://127.0.0.1:9797/health
# → {"status":"healthy"}
```

## Troubleshooting

**The proxy starts but my agent can't connect.**
Check that `ANTHROPIC_BASE_URL` points to `http://127.0.0.1:9797` (not 8787).

**I get a 401 Unauthorized.**
Make sure `UPSTREAM_API_KEY` is set in your `.env` file. Run `cat .env` to verify.

**My model responds as "Claude" even though I changed the model.**
This is expected — the proxy strips the agent's identity from system prompts.  
The model sees a generic coding agent identity.

**I want to use a model not listed above.**
If the model is on Opencode Go, it will work. Add an identity template at  
`identities/<family>.txt` and open a PR. Unknown models use the `_default.txt` fallback.

## License

MIT — see [LICENSE](LICENSE).
