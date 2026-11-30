"""App settings service — key/value store with typed helpers."""
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.missions import utcnow
from app.models.system import AppSetting

DEFAULTS = {
    "briefing_enabled": "true",
    "briefing_hour": "8",            # local hour for daily briefing
    "quiet_hours_start": "22",
    "quiet_hours_end": "7",
    "default_provider": "ollama",
    "default_model": "qwen2.5:7b",
    "agent_pause_all": "false",
    "weekly_report_enabled": "true",
    "weekly_report_weekday": "0",     # 0=Monday … 6=Sunday
    "weekly_report_hour": "9",
}


async def get_setting(db: AsyncSession, key: str) -> str:
    row = await db.get(AppSetting, key)
    if row and row.value != "":
        return row.value
    return DEFAULTS.get(key, "")


_KEY_RE = re.compile(r"^[a-z0-9_]{1,60}$")


async def set_setting(db: AsyncSession, key: str, value: str) -> None:
    # Reject junk keys/oversized values — the settings table is founder-facing
    # configuration, not a general KV dump.
    if not _KEY_RE.match(key):
        raise ValueError(f"invalid setting key '{key[:40]}'")
    if len(value) > 500:
        raise ValueError("setting value too long (max 500 chars)")
    row = await db.get(AppSetting, key)
    if row:
        row.value = value
        row.updated_at = utcnow()
    else:
        db.add(AppSetting(key=key, value=value))
    await db.commit()


async def all_settings(db: AsyncSession) -> dict[str, str]:
    rows = (await db.execute(select(AppSetting))).scalars().all()
    out = dict(DEFAULTS)
    out.update({r.key: r.value for r in rows})
    return out
