"""Job handlers — registered by name. Keep handlers small and idempotent:
a job may legitimately run twice after a lease-expiry recovery, and a
handler receives its own DB session (uncommitted work is discarded if it
raises — do not rely on the session for the job row itself). Handlers must
complete within JOB_LEASE_SECONDS (default 600s) or risk a duplicate run."""
import socket
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

_HANDLERS = {}


def handler(name: str):
    def deco(fn):
        _HANDLERS[name] = fn
        return fn
    return deco


def get_handler(name: str):
    return _HANDLERS.get(name)


def registered() -> list[str]:
    return sorted(_HANDLERS)


@handler("heartbeat")
async def heartbeat(db: AsyncSession, payload: dict) -> str:
    """Liveness probe job — proves the durable queue end-to-end."""
    return f"pong {socket.gethostname()} {datetime.now(timezone.utc).isoformat()}"


@handler("briefing.check")
async def briefing_check(db: AsyncSession, payload: dict) -> str:
    """Runs the briefing/weekly-report scheduler tick as a durable job —
    survives restarts and is observable in the jobs table."""
    from app.services.briefing import maybe_run_briefing, maybe_run_weekly_report
    await maybe_run_briefing()
    await maybe_run_weekly_report()
    return "briefing tick ok"
