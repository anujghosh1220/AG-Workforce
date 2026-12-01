# CLOUD MIGRATION STATUS — honest capability ledger

Updated: 2026-12-01. Statuses: IMPLEMENTED AND TESTED / IMPLEMENTED BUT NOT
LIVE-VERIFIED / PREPARED, REQUIRES CONFIGURATION / REQUIRES EXTERNAL ACCOUNT /
NOT POSSIBLE WITH VERIFIED FREE TIERS / BLOCKED.

## Implemented and tested (62 backend tests pass)
- Durable job queue (`jobs` table, leases, idempotency, backoff, DLQ) +
  in-process worker + `python -m app.jobs.worker` entry point.
- `ZERO_BUDGET_MODE` enforcement: Groq blocked at resolve()+chat(), Tavily
  skipped in web_search.
- `/api/ready`, `/api/system/usage` (cost/usage/provider/jobs report),
  `/api/system/jobs` list+enqueue.
- Founder auth primitives: PBKDF2 hashing, HMAC session tokens,
  `/api/auth/login`, `deps.owner` bearer enforcement when `AUTH_ENABLED`.
- `PUBLIC_ORIGINS` for CORS+CSRF; `LOCAL_ONLY_GUARD` toggle.
- Storage abstraction (`app/services/storage.py`) — local FS impl.
- Settings → Usage & Cost Controls panel (frontend).
- Dockerfile + docker-compose (SQLite default, Postgres profile).
- `scripts/db_backup.py`, `scripts/sqlite_to_postgres.py`.

## Prepared, requires configuration
- Hosted deployment: needs Oracle/VM account, `.env` hosted values, TLS
  proxy, founder password hash, `PUBLIC_ORIGINS` — all documented.
- Postgres migration: script + `asyncpg` ready; **not live-verified** —
  requires a real Postgres instance to test.
- Scheduled jobs via GitHub Actions cron → `POST /api/system/jobs`
  (workflow not yet added — trivial to create when hosted API exists).

## Requires external account (manual, cannot automate)
- Oracle Cloud account + VM provisioning + SSH keys.
- Domain + DNS (optional; free sslip/nip.io works for testing).
- Any paid provider keys — deliberately NOT configured.

## Not possible with verified free tiers
- Always-on hosted Ollama at useful speed (free ARM CPU only; no free GPU).
- Serverless hosting of the full backend (sleep/CPU limits; would need a
  rewrite to Workers — out of scope).
- Fly.io/Railway always-on at ₹0 (no real free tier — see research doc).

## Blocked / explicit non-goals
- Multi-tenant SaaS — single-founder by design.
- Public backend without auth — guarded by independent switches.
- Auto-paid fallback — impossible under ZERO_BUDGET_MODE by construction.

## Local compatibility — verified unchanged
Local mode: no env changes needed; all new features default OFF or additive.
`pytest` 62/62, `tsc` clean, `vite build` clean, live app verified earlier
this session (Mesh 16 nodes/24 edges, zero console errors).
