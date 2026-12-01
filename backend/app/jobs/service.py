"""Durable job queue service — enqueue, claim, complete, fail.

Concurrency model: claim uses a conditional UPDATE guarded by status so two
workers cannot take the same job. On SQLite this is serialized by the write
lock; on Postgres the same UPDATE ... WHERE is atomic. Lease expiry makes
crashed workers recoverable without manual intervention.
"""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.jobs import Job
from app.models.missions import utcnow

PENDING, RUNNING, DONE, DEAD = "PENDING", "RUNNING", "DONE", "DEAD"


def _iso(dt: datetime) -> str:
    return dt.isoformat()


async def enqueue(db: AsyncSession, type_: str, payload: dict | None = None, *,
                  idempotency_key: str = "", priority: int = 100,
                  run_at: str = "", max_attempts: int = 5) -> Job:
    """Insert a job. If idempotency_key matches an existing job, return it —
    callers can safely retry without duplicating work."""
    if idempotency_key:
        existing = (await db.execute(
            select(Job).where(Job.idempotency_key == idempotency_key)
        )).scalars().first()
        if existing:
            return existing
    job = Job(type=type_, payload=payload or {}, status=PENDING,
              priority=priority, max_attempts=max_attempts,
              run_at=run_at or utcnow(),
              idempotency_key=idempotency_key or uuid.uuid4().hex)
    db.add(job)
    try:
        await db.commit()
    except IntegrityError:
        # Concurrent enqueue with the same idempotency_key — the unique
        # constraint rejects the loser; return the winner's row instead of
        # surfacing a 500.
        await db.rollback()
        if idempotency_key:
            existing = (await db.execute(
                select(Job).where(Job.idempotency_key == idempotency_key)
            )).scalars().first()
            if existing:
                return existing
        raise
    await db.refresh(job)
    return job


async def claim(db: AsyncSession, worker_id: str) -> Job | None:
    """Atomically claim the next runnable job for this worker.

    Runnable = PENDING with run_at <= now, OR RUNNING with an expired lease
    (previous worker died). The conditional UPDATE ensures only one worker
    wins; the loser gets rowcount 0 and moves on.
    """
    s = get_settings()
    now = utcnow()
    lease_until = _iso(datetime.now(timezone.utc) +
                       timedelta(seconds=s.job_lease_seconds))

    # Expired-lease recovery happens implicitly: RUNNING jobs past lease_until
    # are claimable below — but only while attempts remain. A job that keeps
    # killing its worker (crash loop) dead-letters instead of reclaiming
    # forever.
    runnable = (
        ((Job.status == PENDING) & (Job.run_at <= now)) |
        ((Job.status == RUNNING) & (Job.lease_until <= now))
    ) & (Job.attempts < Job.max_attempts)
    candidates = (await db.execute(
        select(Job).where(runnable)
        .order_by(Job.priority, Job.run_at).limit(20)
    )).scalars().all()

    for cand in candidates:
        res = await db.execute(
            update(Job)
            .where(Job.id == cand.id, runnable)
            .values(status=RUNNING, lease_owner=worker_id,
                    lease_until=lease_until, started_at=now,
                    attempts=Job.attempts + 1)
        )
        if res.rowcount == 1:
            await db.commit()
            # populate_existing: the bulk UPDATE may have expired the
            # instance — reload deterministically rather than relying on
            # synchronize_session strategy.
            claimed = await db.get(Job, cand.id, populate_existing=True)
            return claimed
    # Commit rather than rollback: the failed conditional UPDATEs changed
    # nothing, and commit avoids expiring already-loaded Job instances in
    # this session (expire_on_commit=False).
    await db.commit()
    return None


def backoff_seconds(attempts: int) -> int:
    """Exponential backoff: 30s, 60s, 120s … capped at 1 hour."""
    return min(30 * (2 ** max(0, attempts - 1)), 3600)


async def succeed(db: AsyncSession, job: Job, worker_id: str,
                  result: str = "") -> bool:
    """Mark DONE — fenced by lease_owner so a stale worker whose lease was
    reclaimed cannot clobber the new owner's state. Returns False if the
    lease was lost (result discarded)."""
    res = await db.execute(
        update(Job)
        .where(Job.id == job.id, Job.status == RUNNING,
               Job.lease_owner == worker_id)
        .values(status=DONE, result=result[:4000], finished_at=utcnow(),
                lease_owner="", lease_until="")
    )
    await db.commit()
    if res.rowcount != 1:
        await db.refresh(job, attribute_names=["status"])
        return False
    job.status = DONE
    return True


async def fail(db: AsyncSession, job: Job, worker_id: str,
               error: str) -> bool:
    """Reschedule with exponential backoff, or dead-letter after
    max_attempts. Fenced by lease_owner like succeed()."""
    # Read attempts/max_attempts fresh — the in-memory copy may predate a
    # reclaim by another worker.
    fresh = await db.get(Job, job.id, populate_existing=True)
    if fresh is None or fresh.lease_owner != worker_id or fresh.status != RUNNING:
        return False
    delay = backoff_seconds(fresh.attempts)
    exhausted = fresh.attempts >= fresh.max_attempts
    res = await db.execute(
        update(Job)
        .where(Job.id == job.id, Job.lease_owner == worker_id,
               Job.status == RUNNING)
        .values(
            status=DEAD if exhausted else PENDING,
            error=error[:4000],
            finished_at=utcnow() if exhausted else fresh.finished_at,
            run_at=fresh.run_at if exhausted else _iso(
                datetime.now(timezone.utc) + timedelta(seconds=delay)),
            lease_owner="", lease_until="")
    )
    await db.commit()
    if res.rowcount != 1:
        return False
    job.status = DEAD if exhausted else PENDING
    return True


async def recover_expired(db: AsyncSession) -> int:
    """Startup sweep: expired RUNNING leases go back to PENDING — or DEAD
    when attempts are exhausted (crash-loop poison jobs). Single atomic
    UPDATEs so a concurrently-claimed job is never clobbered. Returns the
    number of jobs recovered."""
    now = utcnow()
    expired = (Job.status == RUNNING) & (Job.lease_until <= now)
    resched = await db.execute(
        update(Job).where(expired & (Job.attempts < Job.max_attempts))
        .values(status=PENDING, run_at=now, lease_owner="", lease_until="")
    )
    dead = await db.execute(
        update(Job).where(expired & (Job.attempts >= Job.max_attempts))
        .values(status=DEAD, finished_at=now, lease_owner="", lease_until="",
                error="lease expired with attempts exhausted")
    )
    await db.commit()
    return (resched.rowcount or 0) + (dead.rowcount or 0)
