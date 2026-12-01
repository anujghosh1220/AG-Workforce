# WORKER & QUEUE OPERATIONS

## What exists now (implemented + tested)

`app/jobs/` — a durable job queue backed by the `jobs` DB table:

- **Persistence**: every job is a row — survives restarts/crashes.
- **Leases + fencing**: `claim()` stamps `lease_owner`/`lease_until`; a
  worker that dies mid-job loses the lease and the job becomes claimable
  again. `succeed()`/`fail()` are conditional UPDATEs fenced by
  `lease_owner` — a stale worker whose lease was reclaimed cannot mark the
  job DONE/DEAD; its result is discarded.
- **Crash-loop protection**: jobs are only claimable while
  `attempts < max_attempts`. An expired lease with exhausted attempts
  dead-letters via `recover_expired()` instead of reclaiming forever.
- **Idempotency**: `enqueue(idempotency_key=…)` returns the existing job —
  safe caller retries, no duplicates (unique index on the key; concurrent
  duplicates resolve to the winner's row, not a 500).
- **Retry/backoff**: failures reschedule with exponential backoff
  (30 s → 1 h cap); after `max_attempts` the job goes `DEAD` — never
  silently dropped. `recover_expired()` uses single atomic UPDATEs so a
  job claimed between check and write is never clobbered.
- **Handler isolation**: handlers run on their own DB session — a handler
  that raises has its uncommitted writes discarded; `succeed()`/`fail()`
  on the claim session can't flush them.
- **Recovery**: `recover_expired()` sweeps stale RUNNING jobs at worker
  boot (guarded — a DB error at boot logs and the lazy path still works);
  `claim()` also recovers them lazily.
- **Handlers**: registry in `app/jobs/handlers.py` — currently `heartbeat`
  and `briefing.check`. Add handlers with the `@handler("name")` decorator.
  Handlers must finish within `JOB_LEASE_SECONDS` or risk a duplicate run.

## Run modes

| Mode | Command | When |
|---|---|---|
| In-process (default) | automatic — API lifespan starts it when `JOB_WORKER_ENABLED=true` | Local dev, single-VM deploy |
| Dedicated worker | `cd backend && python -m app.jobs.worker` | Separate worker host; set `JOB_WORKER_ENABLED=false` on API |

Env knobs: `JOB_WORKER_POLL_SECONDS` (2.0), `JOB_LEASE_SECONDS` (600 —
keep above your slowest handler's runtime), `JOB_WORKER_ENABLED` (true).

## API

- `GET /api/system/jobs?status=PENDING|RUNNING|DONE|DEAD&limit=50`
- `POST /api/system/jobs` `{type, payload, idempotency_key?, priority?, max_attempts?}`
  — 400 on unknown type; handlers listed in `GET /api/system/usage → jobs.handlers`.

## Operational notes
- Job handlers must be **idempotent** — a lease-expired job can run twice.
- Mission/task execution itself still runs in the agent runtime (asyncio),
  not through this queue — the queue is for ops/scheduled/distributed work.
  Migrating mission steps onto it is a future step (see CLOUD_MIGRATION_STATUS).
- Stuck-job detection: `GET /api/system/jobs?status=RUNNING` — anything
  RUNNING with `lease_until` in the past is already recoverable; the worker
  reclaims it automatically. DEAD jobs need founder inspection (`error` field).
- Observability: `jobs` counts are in `GET /api/system/usage` and the
  Settings → Usage & Cost Controls panel.

## Multi-host future
The claim UPDATE is atomic on both SQLite and Postgres, so multiple worker
processes can share one queue safely (SKIP-LOCKED-style semantics via the
conditional update). Scale-out = run `python -m app.jobs.worker` on N hosts
with the same `DATABASE_URL`.
