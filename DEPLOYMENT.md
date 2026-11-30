# DEPLOYMENT — AG WORKFORCE

## Public static frontend (Cloudflare Pages)

The `frontend/` app can be deployed as a **static demo site** on Cloudflare
Pages. Build it with `VITE_APP_MODE=cloud-demo` — the bundle then renders the
demo page only and makes no backend requests. Exact steps:
**CLOUDFLARE_PAGES.md**.

This is frontend-only. The backend, database, Ollama and scheduler are never
part of the Pages deployment, and the demo build contains no secrets.

## Current state: local single-process

The app is designed to run entirely on one machine. Two supported modes:

**Dev**: backend on :8000 + Vite dev server on :5173 (CORS allows the dev origin).

**Single-process**: `cd frontend && npm run build`, then run only the backend —
FastAPI serves `frontend/dist` at `http://localhost:8000`.

Start command (production-local):

```bash
cd backend && .venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Data

- SQLite at `backend/agworkforce.db` (WAL). Everything persists across restarts.
- Backup: `POST /api/system/backup` (SQLite backup API, safe while running)
  → writes `backend/backups/agworkforce-<timestamp>.db` (newest 20 kept).
  Manual alternative: stop the app, copy `agworkforce.db` (+ `-wal`/`-shm`).
- Restore: `POST /api/system/restore` with `{"backup": "<filename>",
  "confirm": "<filename>"}` — or the RESTORE button in Settings. It verifies
  the snapshot's integrity, takes a fresh pre-restore snapshot, restores via
  the SQLite backup API and re-checks integrity. Works while the app runs
  (WAL-safe); restart the backend afterwards. Output files are not affected.
  Manual alternative: stop app → replace `agworkforce.db` with the backup →
  start app.

## Before ANY non-local deployment — required work

1. **Authentication** — none exists. Implement login/session auth first
   (`users.password_hash` schema is ready; `owner` dep must become a real
   auth dep). Do NOT expose the app on LAN/public without this.
2. **Bind address** — keep `--host 127.0.0.1`. The loopback middleware is a
   second layer, not a substitute for auth.
3. **HTTPS** — put a TLS-terminating reverse proxy in front.
4. **Database** — SQLite is single-writer; for multi-user use Postgres:
   `DATABASE_URL=postgresql+asyncpg://...` and add `asyncpg` to requirements.
   Schema migrations are lightweight additive column checks in
   `app/core/migrations.py` (SQLite-oriented `PRAGMA`/`ALTER` logic). Postgres
   needs proper Alembic migrations generated before switching — alembic is
   intentionally not a runtime dependency.
5. **Secrets** — move `.env` values to a secrets manager; never bake keys
   into images or repos.
6. **Resource limits** — the in-process scheduler assumes one founder;
   concurrent missions share `MAX_PARALLEL_TASKS` globally per mission loop.

## Health & diagnostics

- `GET /api/health` — liveness.
- `GET /api/system/diagnostics` — DB integrity/journal mode, table counts,
  uptime, execution limits.
- `GET /api/status` — agent/mission/token overview.
- `GET /api/integrations` — which external services are live/configured/off.
