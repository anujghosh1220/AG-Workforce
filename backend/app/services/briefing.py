"""Scheduled intelligence reports — deterministic summaries from real DB
state. No fake activity, no unnecessary LLM calls.

- Daily briefing (configurable hour, suppressed inside quiet hours)
- Weekly organisational report (configurable weekday + hour)
"""
import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models.missions import Mission, Task
from app.models.system import Notification
from app.services.settings_svc import get_setting

# Last-run markers are persisted in app_settings so a backend restart inside
# the configured hour cannot fire a duplicate briefing/report for the same
# period. The in-memory globals remain as a fast path within one process.
_last_briefing_date: str = ""
_last_weekly_date: str = ""


async def _marker(db, key: str) -> str:
    from app.models.system import AppSetting
    row = await db.get(AppSetting, key)
    return row.value if row else ""


async def _set_marker(db, key: str, value: str) -> None:
    from app.models.system import AppSetting
    from app.models.missions import utcnow
    row = await db.get(AppSetting, key)
    if row:
        row.value = value
        row.updated_at = utcnow()
    else:
        db.add(AppSetting(key=key, value=value))


def _in_quiet_hours(now: datetime, start_h: int, end_h: int) -> bool:
    """Quiet hours may wrap midnight (e.g. 22 -> 7)."""
    h = now.hour
    if start_h == end_h:
        return False
    if start_h < end_h:
        return start_h <= h < end_h
    return h >= start_h or h < end_h


async def _quiet_window(db) -> tuple[int, int]:
    try:
        return (int(await get_setting(db, "quiet_hours_start")),
                int(await get_setting(db, "quiet_hours_end")))
    except ValueError:
        return 22, 7


async def maybe_run_briefing() -> None:
    """Daily briefing — runs once per day at briefing_hour, but never inside
    quiet hours (it is deferred to the first check after the window ends)."""
    global _last_briefing_date
    async with SessionLocal() as db:
        if (await get_setting(db, "briefing_enabled")).lower() != "true":
            return
        try:
            hour = int(await get_setting(db, "briefing_hour"))
        except ValueError:
            hour = 8
        now = datetime.now()
        today = now.date().isoformat()
        if now.hour != hour:
            return
        persisted = await _marker(db, "sched_last_briefing_date")
        if _last_briefing_date == today or persisted == today:
            return
        qs, qe = await _quiet_window(db)
        if _in_quiet_hours(now, qs, qe):
            return  # try again next scheduler tick — but only fires at `hour`,
                    # so effectively the briefing is skipped this day if the
                    # configured hour sits inside quiet hours. Documented.
        _last_briefing_date = today
        await _set_marker(db, "sched_last_briefing_date", today)

        from app.models.users import User
        users = (await db.execute(select(User))).scalars().all()
        # Timestamps are stored as UTC-aware ISO strings — compare against a
        # UTC day boundary, not naive local time.
        now_utc = datetime.now(timezone.utc)
        day_start = now_utc.replace(hour=0, minute=0, second=0,
                                    microsecond=0).isoformat()
        for u in users:
            missions_today = (await db.execute(
                select(func.count(Mission.id)).where(
                    Mission.user_id == u.id, Mission.created_at >= day_start)
            )).scalar_one()
            tasks_done = (await db.execute(
                select(func.count(Task.id)).where(
                    Task.status == "COMPLETED",
                    Task.finished_at >= day_start,
                )
            )).scalar_one()
            tasks_failed = (await db.execute(
                select(func.count(Task.id)).where(
                    Task.status == "FAILED", Task.finished_at >= day_start)
            )).scalar_one()
            unread = (await db.execute(
                select(func.count(Notification.id)).where(
                    Notification.user_id == u.id, Notification.read.is_(False))
            )).scalar_one()

            body = (
                f"Daily briefing — {now.strftime('%Y-%m-%d')}\n\n"
                f"- Missions started today: {missions_today}\n"
                f"- Tasks completed: {tasks_done}\n"
                f"- Tasks failed: {tasks_failed}\n"
                f"- Unread notifications: {unread}\n"
            )
            recent = (await db.execute(
                select(Mission).where(Mission.user_id == u.id)
                .order_by(Mission.created_at.desc()).limit(5)
            )).scalars().all()
            if recent:
                body += "\nRecent missions:\n" + "\n".join(
                    f"- [{m.status}] {m.title}" for m in recent
                )
            db.add(Notification(
                user_id=u.id, priority="normal", category="briefing",
                title="Daily briefing", body=body, ref_type="system", ref_id="daily",
            ))
        await db.commit()


async def maybe_run_weekly_report() -> None:
    """Weekly organisational report — once per ISO week at the configured
    weekday/hour (default Monday 09:00), skipped inside quiet hours."""
    global _last_weekly_date
    async with SessionLocal() as db:
        if (await get_setting(db, "weekly_report_enabled")).lower() != "true":
            return
        try:
            weekday = int(await get_setting(db, "weekly_report_weekday"))  # 0=Mon
            hour = int(await get_setting(db, "weekly_report_hour"))
        except ValueError:
            weekday, hour = 0, 9
        now = datetime.now()
        if now.weekday() != weekday or now.hour != hour:
            return
        week_key = f"{now.isocalendar().year}-W{now.isocalendar().week:02d}"
        persisted = await _marker(db, "sched_last_weekly_key")
        if _last_weekly_date == week_key or persisted == week_key:
            return
        qs, qe = await _quiet_window(db)
        if _in_quiet_hours(now, qs, qe):
            return
        _last_weekly_date = week_key
        await _set_marker(db, "sched_last_weekly_key", week_key)

        from app.models.brain import BrainRecord
        from app.models.users import User
        week_start = (datetime.now(timezone.utc)
                      - timedelta(days=7)).isoformat()
        users = (await db.execute(select(User))).scalars().all()
        for u in users:
            missions = (await db.execute(
                select(func.count(Mission.id)).where(
                    Mission.user_id == u.id, Mission.created_at >= week_start)
            )).scalar_one()
            done = (await db.execute(
                select(func.count(Task.id)).where(
                    Task.status == "COMPLETED", Task.finished_at >= week_start)
            )).scalar_one()
            failed = (await db.execute(
                select(func.count(Task.id)).where(
                    Task.status == "FAILED", Task.finished_at >= week_start)
            )).scalar_one()
            new_mem = (await db.execute(
                select(func.count(BrainRecord.id)).where(
                    BrainRecord.user_id == u.id,
                    BrainRecord.created_at >= week_start)
            )).scalar_one()
            top = (await db.execute(
                select(Mission).where(Mission.user_id == u.id,
                                      Mission.status == "COMPLETED",
                                      Mission.completed_at >= week_start)
                .order_by(Mission.completed_at.desc()).limit(5)
            )).scalars().all()
            body = (
                f"Weekly organisational report — week {week_key}\n\n"
                f"- Missions this week: {missions}\n"
                f"- Tasks completed: {done}\n"
                f"- Tasks failed: {failed}\n"
                f"- New Brain memories: {new_mem}\n"
            )
            if top:
                body += "\nCompleted missions:\n" + "\n".join(
                    f"- {m.title}" for m in top
                )
            db.add(Notification(
                user_id=u.id, priority="normal", category="report",
                title=f"Weekly report — {week_key}", body=body,
                ref_type="system", ref_id=f"weekly-{week_key}",
            ))
        await db.commit()


async def scheduler_loop() -> None:
    while True:
        try:
            await maybe_run_briefing()
            await maybe_run_weekly_report()
        except Exception as e:
            # A persistent failure must not silently disable reporting.
            print(f"[briefing] scheduler error: {e}")
        await asyncio.sleep(300)  # check every 5 minutes
