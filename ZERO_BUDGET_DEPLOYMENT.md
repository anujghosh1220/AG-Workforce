# ZERO-BUDGET DEPLOYMENT — operating AG WORKFORCE at ₹0/month

## The one rule

`ZERO_BUDGET_MODE=true` makes paid spend **impossible by code**, not by
policy: metered providers raise before any network call.

| Provider | Metered? | Under ZERO_BUDGET_MODE |
|---|---|---|
| Ollama (local/VM) | No | ✅ works |
| DuckDuckGo Lite / Wikipedia search | No (keyless) | ✅ works |
| Groq | Yes | ❌ blocked at `registry.resolve()` + `chat()` |
| Tavily | Yes (per request) | ❌ skipped in `web_search` → DDG fallback |
| Any future paid provider | Yes | ❌ blocked (non-ollama = metered) |

Blocked calls surface as task failures with a clear `ZERO_BUDGET_MODE`
message — work is NOT silently lost (tasks fail visibly, missions can retry).

## Recommended ₹0 stack (see CLOUD_INFRASTRUCTURE_RESEARCH.md)

1. **Oracle Cloud Always Free** Ampere VM (4 OCPU ARM / 24 GB) — the only
   verified always-on ₹0 host. Create account → create VM → open SSH.
2. Install: Python 3.12+, Node 20+ (only if building frontend on VM — not
   needed; serve prebuilt `frontend/dist`).
3. Clone repo, `cd backend`, `python -m venv .venv`, install requirements.
4. `ollama serve` + `ollama pull qwen2.5:3b` (7b is usable but slow on ARM).
5. `.env` (never committed):
   ```
   APP_ENV=hosted
   ZERO_BUDGET_MODE=true
   AUTH_ENABLED=true
   AUTH_TOKEN_SECRET=<long random>
   LOCAL_ONLY_GUARD=false
   DATABASE_URL=sqlite+aiosqlite:////data/agworkforce.db
   OUTPUT_DIR=/data/outputs
   ```
   Put DB + outputs on the block volume (`/data`), not the boot disk.
6. systemd units: `agw-api.service` (uvicorn), `agw-worker.service`
   (`python -m app.jobs.worker`, optional — in-process worker is default),
   `ollama.service`. See WORKER_AND_QUEUE_OPERATIONS.md.
7. Caddy or nginx: TLS termination, proxy `/` → `127.0.0.1:8000`,
   rate-limit `POST /api/auth/login`.
8. Point a domain or use the VM's free nip.io/sslip-style hostname.

## What this costs
**₹0/month** — Oracle Always Free + existing Vercel/Cloudflare free tiers.
No card-backed auto-billing: Oracle free tier has no metered overage for the
Always Free shapes; do NOT upgrade shapes or enable paid add-ons.

## What runs when your PC is off
| Capability | Works on VM? |
|---|---|
| API + dashboard | ✅ (if frontend served from VM or `VITE_API_BASE_URL` set on a *separate* Vercel project — do NOT reuse the public demo project) |
| Missions/agents | ✅ CPU inference (slow for 7b) |
| Brain, comms, approvals, outputs | ✅ |
| Job queue/recovery | ✅ durable Postgres/SQLite queue |
| Briefings/reports | ✅ scheduler |
| Public demo site | ✅ unchanged (static) |

## Founder UI on the hosted backend
The same React app works — build with `VITE_API_BASE_URL=https://api.your-domain`
(and `VITE_APP_MODE` unset/local). Auth: `POST /api/auth/login` returns a
token; wire it into `api.ts` as `Authorization: Bearer` (TODO — see
PRODUCTION_SECURITY_CHECKLIST; local mode unchanged).

## Rollback
Everything is config-gated: unset the new env vars → exact previous local
behavior. Code paths for jobs/auth/storage are additive; dropping the
`jobs` table or ignoring new endpoints loses nothing.
