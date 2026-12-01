# AI PROVIDER CONFIGURATION

## Providers (registry: `app/providers/registry.py`)

| Provider | Cost | Selection | Notes |
|---|---|---|---|
| `ollama` | Free (local/own HW) | Default for all agents | `OLLAMA_BASE_URL`, `DEFAULT_MODEL`; embeddings via `EMBEDDING_MODEL` |
| `groq` | **Metered** | Per-agent `model_provider="groq"` + `GROQ_API_KEY` | OpenAI-compatible; NEVER auto-selected; blocked by ZERO_BUDGET_MODE |
| Tavily (search tool) | **Metered** | Auto-used when `TAVILY_API_KEY` set | Skipped under ZERO_BUDGET_MODE → DDG Lite/Wikipedia fallback |

Rules enforced in code:
- Paid providers are opt-in per agent; no automatic fallback to paid.
- `ZERO_BUDGET_MODE=true` raises before any metered network call.
- API keys live only in backend `.env` — never reach the frontend.
- Usage is recorded per call in `usage_records` → `GET /api/system/usage`.

## When the PC is off
Local Ollama is unreachable → agent tasks fail with provider-unavailable
errors (visible, retriable). Options:
1. **Accept downtime** — missions queue/fail visibly; resume when Ollama returns.
2. **VM Ollama** — run Ollama on the always-on VM (CPU-only; use 3b models).
3. **Configure a provider** — set `GROQ_API_KEY` + assign agents, and
   consciously set `ZERO_BUDGET_MODE=false`. Groq has a free tier but it is
   rate-limited and ToS-bound — treat as "free-ish", monitor usage in
   Settings → Usage & Cost Controls.

There is **no verified ₹0 GPU inference** — do not expect cloud-demo quality
from free CPU endpoints.

## Health & failure behavior
- `provider.available()` probes before task runs; unavailable → task fails fast.
- Embeddings degrade gracefully to keyword search when Ollama embeddings are down.
- `GET /api/system/usage → providers.*` shows live availability + blocked flags.
- Timeouts: per-task `DEFAULT_TASK_TIMEOUT_SECONDS` (600 s), `AGENT_MAX_STEPS` (12).

## Cost accounting
`usage_records` stores provider/model/tokens/latency per LLM call.
`cost_estimate` is `UNKNOWN` — pricing tables are not hardcoded (they change);
enter your own math or wire a pricing feed later. Never invent zero.
