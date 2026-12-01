"""Durable job worker.

Two run modes:
- In-process: started by the FastAPI lifespan when job_worker_enabled=true
  (default) — same operational model as the existing briefing scheduler.
- Dedicated: `python -m app.jobs.worker` on any host with DATABASE_URL —
  set JOB_WORKER_ENABLED=false on the API process to avoid double workers.

The queue itself is durable (jobs table): jobs survive restarts, expired
leases are recovered, failures back off exponentially and dead-letter.
"""
import asyncio
import os
import socket
import uuid

from app.core.database import SessionLocal
from app.jobs import handlers, service

WORKER_ID = f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"


async def process_one(worker_id: str = WORKER_ID) -> bool:
    """Claim and run one job. Returns True if a job was processed."""
    async with SessionLocal() as db:
        job = await service.claim(db, worker_id)
        if not job:
            return False
        fn = handlers.get_handler(job.type)
        if not fn:
            await service.fail(db, job, worker_id,
                               f"no handler registered for type '{job.type}'")
            return True
        # Handlers get their OWN session: their writes commit independently
        # and are never flushed by succeed()/fail() on the claim session.
        # If the handler raises, its uncommitted work is discarded.
        try:
            async with SessionLocal() as hdb:
                result = await fn(hdb, job.payload or {})
            await service.succeed(db, job, worker_id, result or "")
        except Exception as e:
            await service.fail(db, job, worker_id, f"{type(e).__name__}: {e}")
    return True


async def run_forever(poll_seconds: float | None = None) -> None:
    """Worker loop — claim until empty, then sleep. Runs until cancelled."""
    from app.core.config import get_settings
    s = get_settings()
    poll = poll_seconds if poll_seconds is not None else s.job_worker_poll_seconds
    # Boot sweep: surface expired leases from a previous crash immediately.
    # A DB error here must not kill the worker before the main loop starts.
    try:
        async with SessionLocal() as db:
            n = await service.recover_expired(db)
            if n:
                print(f"[jobs] recovered {n} expired-lease job(s)", flush=True)
    except Exception as e:
        print(f"[jobs] boot recovery failed (will retry lazily): {e}",
              flush=True)
    while True:
        try:
            did_work = await process_one()
            if not did_work:
                await asyncio.sleep(poll)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[jobs] worker error: {e}", flush=True)
            await asyncio.sleep(poll)


def main() -> None:
    handlers  # ensure handlers module is imported for registration
    asyncio.run(run_forever())


if __name__ == "__main__":
    main()
