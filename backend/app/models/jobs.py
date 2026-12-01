"""Durable job queue — persisted work items surviving process restarts.

Design notes:
- SQLite-compatible (the production target may be Postgres; keep types generic).
- Leases, not locks: a worker claims a job by stamping lease_owner/lease_until;
  an expired lease means the worker died and the job becomes claimable again.
- Idempotency: enqueue with a unique idempotency_key returns the existing job
  instead of duplicating work (safe retries from callers).
- Backoff: failed jobs reschedule with exponential delay up to max_attempts,
  then move to DEAD for founder inspection — never silently dropped.
"""
from sqlalchemy import JSON, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.missions import utcnow


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Registered handler name, e.g. "heartbeat", "mission.tick".
    type: Mapped[str] = mapped_column(String(80), index=True)
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)
    # PENDING | RUNNING | DONE | DEAD  (failed jobs return to PENDING)
    priority: Mapped[int] = mapped_column(Integer, default=100)  # lower = sooner
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    run_at: Mapped[str] = mapped_column(String(40), default=utcnow, index=True)
    lease_owner: Mapped[str] = mapped_column(String(80), default="")
    lease_until: Mapped[str] = mapped_column(String(40), default="")
    idempotency_key: Mapped[str] = mapped_column(String(120), default="", unique=True)
    result: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow)
    updated_at: Mapped[str] = mapped_column(String(40), default=utcnow, onupdate=utcnow)
    started_at: Mapped[str] = mapped_column(String(40), default="")
    finished_at: Mapped[str] = mapped_column(String(40), default="")
