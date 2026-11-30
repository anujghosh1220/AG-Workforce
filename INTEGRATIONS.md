# INTEGRATIONS — honest status of every external capability

AG WORKFORCE is local-first. Nothing below is required for core operation;
each integration degrades gracefully and its real status is visible at
`GET /api/integrations` and CONFIG → Integrations Registry.

## Implemented

| Integration | How | Config | Status when unset |
|---|---|---|---|
| Ollama chat | `providers/ollama.py` → `/api/chat` | `OLLAMA_BASE_URL`, `DEFAULT_MODEL` | tasks fail with clear "provider unavailable" error |
| Ollama embeddings | `providers/embeddings.py` → `/api/embed` | `EMBEDDING_MODEL`, `EMBEDDING_ENABLED` | semantic search silently degrades to keyword |
| DuckDuckGo Lite search | `tools/builtin.py::_ddg_lite` | none | keyless fallback, may be rate-limited |
| Wikipedia opensearch | `tools/builtin.py::_wikipedia_search` | none | final fallback, always available |
| SQLite database | `core/database.py` | `DATABASE_URL` | — |

## Optional (key required, disabled until configured)

| Integration | Env var | Notes |
|---|---|---|
| Tavily Search | `TAVILY_API_KEY` | Preferred `web_search` backend when set; DDG/Wikipedia remain fallback. Get a key at tavily.com (free tier exists). |
| Groq | `GROQ_API_KEY` (+ optional `GROQ_BASE_URL`) | OpenAI-compatible provider. Never auto-selected — assign per agent via custom agent `model_provider`/`model_name` or future settings UI. |
| OpenAI-compatible | `OPENAI_API_KEY` | Parsed by config; provider registered as `groq`-style only if wired — currently only `ollama` + `groq` providers are registered. |

## Intentionally NOT implemented (drafts only)

- Email sending (SMTP/API) — Communications Agent produces drafts only.
- WhatsApp/LinkedIn sending — drafts only.
- Social publishing, ad spend, payments, signatures — prohibited by agent rules.
- These appear as `OFF` rows in the integrations registry on purpose.

## Data handling

- API keys live only in `backend/.env` (gitignored). Never serialized to the
  frontend — `/api/integrations` reports `configured`/`available` booleans only.
- Fetched web content is returned to agents wrapped as UNTRUSTED data and can
  never override system prompts or tool permissions.
- `fetch_url` blocks private/loopback hosts (SSRF guard).
