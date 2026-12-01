# OPERATIONS RUNBOOK — detect, investigate, recover

## Health surface (all local/loopback)
| Endpoint | Meaning |
|---|---|
| `GET /api/health` | process alive (cheap liveness) |
| `GET /api/ready` | DB reachable — 503 if not |
| `GET /api/system/diagnostics` | DB integrity/journal/size, table counts, uptime, config |
| `GET /api/system/usage` | AI requests/tokens by provider, job counts, provider availability, zero-budget warnings |
| `GET /api/system/jobs?status=…` | durable queue inspection |
| `GET /api/status` | agents/missions/token overview |
| `GET /api/integrations` | which external services are live/configured/off |
| SSE `/api/stream` | live event feed (browser) |

## Symptom → action

**API not responding**
1. `curl http://127.0.0.1:8000/api/health` — dead? check process/`server*.log`.
2. Alive but `/api/ready` 503 → DB locked/corrupt: check
   `diagnostics.database.integrity`; restore latest backup if not `ok`.

**Agents stuck / mission frozen**
1. `GET /api/missions/<id>` — look at task statuses; RUNNING > timeout means
   the reaper/scheduler should have failed it (check backend log for
   `[watchdog]` if `AG_WATCHDOG=1`).
2. `GET /api/system/jobs?status=RUNNING` — expired leases auto-recover;
   persistent RUNNING = worker dead → restart backend or dedicated worker.
3. DEAD jobs → read `error`, fix cause, re-enqueue via `POST /api/system/jobs`.

**Ollama down**
- `usage.providers.ollama.available=false` or `ollama_reachable=false`.
- `ollama serve` restart; embeddings auto-recover (60 s negative TTL).
- Tasks fail visibly — safe to retry mission after recovery.

**DB growth / disk**
- `diagnostics.disk_free_bytes`, `database.size_bytes`; prune `backups/`
  (auto-keeps 20), vacuum during maintenance window.

**Cost risk**
- `usage.warnings` non-empty → paid keys configured with zero-budget off.
  Set `ZERO_BUDGET_MODE=true` + restart to hard-block.

## Graceful shutdown
`Ctrl+C` uvicorn → lifespan cancels scheduler + job worker + watchdog,
disposes engine. Running agent tasks are recovered on next boot by
`recover_interrupted_work()` (missions/tasks orphaned → marked for retry).

## Logging
- Structured-ish `print(..., flush=True)` to stdout → `server*.log` / journald.
- `[briefing]`, `[jobs]` prefixes for scheduler/worker errors.
- No secrets are logged by design; do not add payload logging of `.env`.

## Startup validation checklist
1. `.env` present, `DATABASE_URL` correct, `OUTPUT_DIR` writable.
2. `python -c "from app.main import app"` imports clean.
3. `uvicorn` boots → `/api/health` 200 → `/api/ready` 200.
4. `GET /api/system/usage` shows providers + zero jobs warnings.
5. One tiny mission end-to-end before declaring healthy.
