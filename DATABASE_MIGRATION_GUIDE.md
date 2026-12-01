# DATABASE MIGRATION GUIDE — SQLite → PostgreSQL

## Current state
- Production DB: `backend/agworkforce.db` (SQLite, WAL mode).
- Postgres support exists in config (`DATABASE_URL=postgresql+asyncpg://…`,
  `asyncpg` now in requirements.txt) but is **not live-verified** — no
  Postgres instance has been tested against this schema.
- Migrations are additive column/index patches in `app/core/migrations.py`
  plus `Base.metadata.create_all` — **SQLite-oriented** (`PRAGMA`,
  `ALTER TABLE … ADD COLUMN`). Alembic is intentionally not a dependency.

## Compatibility notes (honest)
- All models use generic SQLAlchemy types; `JSON` columns map cleanly.
- Timestamps are ISO-8601 **strings** (`String(40)`), not datetime columns —
  portable as-is.
- `Boolean` columns are SQLite 0/1; Postgres accepts the same via SQLAlchemy.
- The `jobs` table (new) uses the same portable types.
- `PRAGMA` calls in diagnostics/backup/restore paths are SQLite-only and
  already guarded by `"sqlite" in database_url` checks.

## Migration procedure (offline, reversible-by-snapshot)

1. **Backup first** — non-negotiable:
   ```bash
   cd backend && python scripts/db_backup.py
   ```
   Also copy `agworkforce.db*` manually while the app is stopped.
2. **Provision Postgres** (Neon free tier or VM-local): create DB + user.
3. **Stop the backend.** Do not migrate while WAL is being written.
4. Create schema on Postgres:
   ```python
   # one-off: DATABASE_URL=postgresql+asyncpg://... python -c \
   #   "import asyncio; from app.core.database import engine,Base; import app.models; asyncio.run((lambda: (engine.begin().__aenter__())))()"
   ```
   Simpler: point a scratch run at Postgres and let `create_all` run on boot.
5. Copy data:
   ```bash
   DATABASE_URL=postgresql+asyncpg://user:pass@host/db \
   SQLITE_PATH=./agworkforce.db \
   python scripts/sqlite_to_postgres.py --dry-run     # verify counts
   # then --execute
   ```
   The script refuses to insert into non-empty tables (rollback safety).
6. **Verify** — compare per-table counts (script prints them), spot-check:
   missions, tasks, brain_records, agent_messages, approvals, usage_records,
   jobs, users. Check a Brain semantic-search query returns sane results.
7. Cut over `.env`: `DATABASE_URL=postgresql+asyncpg://…`, restart.
8. Keep the SQLite file + backup for ≥2 weeks before deleting.

## Known gaps / risks
- `sqlite_to_postgres.py` is **prepared but not live-verified** — JSON/text
  coercion and big tables need a real run. Test on a copy first.
- Postgres needs `asyncpg` (added to requirements) — pin versions in deploy.
- Connection pooling: default SQLAlchemy pool is fine for single-founder
  load; no tuning needed yet.
- If you stay on SQLite (recommended at ₹0 on one VM), NONE of this is
  required — SQLite on a persistent volume is fully sufficient.
