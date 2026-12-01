# CLOUD ARCHITECTURE — target state for AG WORKFORCE

Status legend: ✅ implemented · 🟡 prepared (needs config/account) · ⬜ future

## Components

| Component | Today (local) | Cloud target | Status |
|---|---|---|---|
| Founder dashboard | React SPA, same-origin via FastAPI or Vite proxy | Same SPA; `VITE_API_BASE_URL` points at hosted API | ✅ local · 🟡 hosted |
| Public demo | Vercel + Cloudflare Pages, `cloud-demo` | Unchanged — static, no backend | ✅ |
| Backend | FastAPI + uvicorn :8000, loopback-only | Same code on VM; `APP_ENV=hosted`, `AUTH_ENABLED=true`, `LOCAL_ONLY_GUARD=false` behind TLS | 🟡 prepared |
| Database | SQLite WAL, `backend/agworkforce.db` | SQLite on VM volume (fine at this scale) or Postgres via `DATABASE_URL` + `asyncpg` | ✅ SQLite · 🟡 PG path prepared |
| Migrations | Additive `app/core/migrations.py` + `create_all` | Same; Alembic deliberately not a dep (see DATABASE_MIGRATION_GUIDE) | ✅ |
| Scheduler | `briefing.scheduler_loop` in-process (5-min tick) | Same on VM; on serverless use GitHub Actions cron → `POST /api/system/jobs` | ✅ local · 🟡 cron |
| Job queue | **NEW** `jobs` table + `app/jobs/` — durable, leased, backoff, DLQ | Same; dedicated `python -m app.jobs.worker` on the VM | ✅ implemented+tested |
| Agent runtime | `agents/runtime.py` tool-loop, in-process asyncio | Unchanged — runs inside API/worker process | ✅ |
| Inference | Ollama local default; Groq optional | Ollama on VM (CPU) or configured provider; `ZERO_BUDGET_MODE` blocks metered calls | ✅ guard · 🟡 VM Ollama |
| Storage | `OUTPUT_DIR` local FS via `app/services/storage.py` abstraction | Same interface → S3/R2 later | ✅ abstraction · ⬜ remote |
| Auth | None (loopback-only by design) | `app/core/auth.py` PBKDF2 + HMAC session tokens + `/api/auth/login` | 🟡 prepared, off by default |
| Realtime | SSE `/api/stream` | Works on VM; not on serverless (use polling fallback if ever needed) | ✅ VM only |
| Health | `/api/health` liveness | `/api/ready` readiness (DB check) added | ✅ |
| CI | GitHub Actions: pytest + tsc/lint/build | Unchanged | ✅ |

## Request flow (hosted target)

```
Browser ──HTTPS──> Caddy/nginx (TLS, rate-limit /auth/login)
                 └──> uvicorn :8000  (AUTH_ENABLED, owner dep → session token)
                        ├── routes/* (REST)
                        ├── /api/stream (SSE)
                        ├── lifespan: briefing scheduler + job worker
                        └── SQLite/Postgres + OUTPUT_DIR volume
```

## Explicit non-goals (verified, not assumed)
- No multi-tenancy — single founder `User` row.
- No public exposure of the backend without auth — `LOCAL_ONLY_GUARD` and
  `AUTH_ENABLED` are independent switches; enabling public access requires
  both deliberate settings plus TLS.
- No paid fallback: `ZERO_BUDGET_MODE=true` hard-blocks Groq/Tavily at
  provider level (registry.resolve + OpenAICompatProvider.chat + web_search).
- Public Vercel/Cloudflare demo never calls the API (verified: zero requests).
