"""Finalisation regression tests — restart safety, restore workflow,
founder Brain authority, and startup recovery."""
from datetime import datetime, timezone
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.brain.service import BrainService
from app.core.database import Base
from app.models.brain import BrainRecord
from app.models.missions import Mission, Task, utcnow
from app.models.system import Notification
from app.models.users import User
from app.orchestration.engine import recover_interrupted_work
from app.services import briefing


@pytest_asyncio.fixture
async def db_session():
    import tempfile
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tempfile.mktemp(suffix='.db')}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as s:
        yield s
    await engine.dispose()


async def _mk_user(db, n=1):
    u = User(id=n, username=f"f{n}", password_hash="x",
             created_at=datetime.now(timezone.utc).isoformat())
    db.add(u)
    await db.flush()
    return u


# ---------------- briefing: persistent once-per-period markers ----------------

@pytest.mark.asyncio
async def test_briefing_does_not_refire_after_restart(monkeypatch):
    """Simulate a restart inside the briefing hour: the in-memory marker is
    lost, but the persisted app_settings marker must prevent a duplicate.
    Uses the app's own SessionLocal (test DATABASE_URL), like the scheduler."""
    from app.core.database import SessionLocal, engine as app_engine
    from app.services.settings_svc import set_setting
    from app.models.users import User

    async with app_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    now = datetime.now()
    briefing._last_briefing_date = ""
    async with SessionLocal() as db:
        db.add(User(id=99001, username="briefing-test", password_hash="x",
                    created_at=datetime.now(timezone.utc).isoformat()))
        await db.commit()
        await set_setting(db, "briefing_enabled", "true")
        await set_setting(db, "briefing_hour", str(now.hour))
        await set_setting(db, "quiet_hours_start", "0")
        await set_setting(db, "quiet_hours_end", "0")  # no quiet window

    async def _count():
        async with SessionLocal() as db:
            return len((await db.execute(
                select(Notification).where(
                    Notification.user_id == 99001,
                    Notification.category == "briefing"))).scalars().all())

    before = await _count()
    await briefing.maybe_run_briefing()
    mid = await _count()
    assert mid == before + 1

    # Simulate process restart: in-memory marker cleared.
    briefing._last_briefing_date = ""
    await briefing.maybe_run_briefing()
    assert await _count() == mid  # no duplicate briefing

    # Cleanup so other tests / reruns are unaffected.
    async with SessionLocal() as db:
        for n in (await db.execute(
                select(Notification).where(Notification.user_id == 99001))
        ).scalars().all():
            await db.delete(n)
        from app.models.system import AppSetting
        for k in ("sched_last_briefing_date",):
            row = await db.get(AppSetting, k)
            if row:
                await db.delete(row)
        u = await db.get(User, 99001)
        if u:
            await db.delete(u)
        await db.commit()
    briefing._last_briefing_date = ""


# ---------------- startup recovery ----------------

@pytest.mark.asyncio
async def test_recover_interrupted_work(db_session):
    u = await _mk_user(db_session, n=7)
    from app.models.agents import AgentInstance
    db_session.add(AgentInstance(id="exec_test", name="x", status="EXECUTING",
                                 enabled=True, current_task_id=1))
    m = Mission(user_id=u.id, title="t", instruction="i", status="RUNNING")
    db_session.add(m)
    await db_session.flush()
    db_session.add(Task(mission_id=m.id, agent_id="exec_test", title="t",
                        status="RUNNING", started_at=utcnow()))
    await db_session.commit()

    n = await recover_interrupted_work(db_session)
    assert n == 1
    m2 = await db_session.get(Mission, m.id)
    assert m2.status == "FAILED"
    assert "interrupted by backend restart" in m2.result_summary
    t2 = (await db_session.execute(
        select(Task).where(Task.mission_id == m.id))).scalars().one()
    assert t2.status == "CANCELLED"
    a2 = await db_session.get(AgentInstance, "exec_test")
    assert a2.status == "IDLE" and a2.current_task_id is None


# ---------------- founder Brain authority ----------------

@pytest.mark.asyncio
async def test_founder_can_reclassify_confirmed_record(db_session):
    """Founder edits bypass the agent downgrade guard — previously a PATCH
    lowering a CONFIRMED record spawned a phantom 'conflict' record instead."""
    svc = BrainService(db_session)
    rec = await svc.write(user_id=1, kind="fact", subject_key="k1",
                          content="original", classification="CONFIRMED",
                          source_agent="founder", confidence=1.0)
    await db_session.flush()
    assert rec.verified is True

    upd = await svc.update(1, rec.id, content="revised", classification="REPORTED",
                           source_agent="founder")
    assert upd is not None and upd.id == rec.id
    assert upd.classification == "REPORTED"
    # No phantom conflict record created.
    conflicts = (await db_session.execute(
        select(BrainRecord).where(BrainRecord.subject_key.like("%::conflict%"))
    )).scalars().all()
    assert conflicts == []

    # Founder marking CONFIRMED verifies the record.
    upd2 = await svc.update(1, rec.id, classification="CONFIRMED",
                            source_agent="founder")
    assert upd2.verified is True
    assert upd2.pending_approval is False


@pytest.mark.asyncio
async def test_agent_cannot_self_confirm_via_update(db_session):
    """An agent-sourced update must still hit the trust-rank guard."""
    svc = BrainService(db_session)
    rec = await svc.write(user_id=1, kind="fact", subject_key="k2",
                          content="v1", classification="CONFIRMED",
                          source_agent="founder")
    await db_session.flush()
    upd = await svc.update(1, rec.id, content="agent says otherwise",
                           classification="OBSERVED", source_agent="research")
    # Guard keeps the confirmed record and files a pending conflict instead.
    assert upd.id == rec.id
    assert upd.content == "v1"
    conf = (await db_session.execute(
        select(BrainRecord).where(
            BrainRecord.subject_key.like(f"{rec.subject_key}::conflict%"))
    )).scalars().all()
    assert len(conf) == 1 and conf[0].pending_approval is True


# ---------------- backup / restore workflow ----------------

@pytest.mark.asyncio
async def test_backup_list_and_restore_roundtrip(client, auth):
    """End-to-end: snapshot → mutate → restore → data reverted."""
    from app.core.database import SessionLocal
    # Seed a marker record through the API.
    r = await client.post("/api/brain/records", headers=auth, json={
        "kind": "fact", "subject_key": "restore-probe",
        "title": "probe", "content": "version-one",
        "classification": "CONFIRMED"})
    assert r.status_code == 200
    rec_id = r.json()["record"]["id"]

    r = await client.post("/api/system/backup", headers=auth)
    assert r.status_code == 200, r.text
    backup_name = r.json()["backup"]

    # Mutate after the snapshot.
    r = await client.patch(f"/api/brain/records/{rec_id}", headers=auth,
                           json={"content": "version-two"})
    assert r.status_code == 200

    # Restore is refused while missions are active (live scheduler state
    # would act on restored rows). Quiesce leftovers from earlier tests —
    # the same thing a founder does via cancel/wait.
    async with SessionLocal() as db:
        for m in (await db.execute(
                select(Mission).where(Mission.status.in_(
                    ["QUEUED", "PLANNING", "RUNNING"])))).scalars().all():
            m.status = "FAILED"
            m.completed_at = utcnow()
        await db.commit()

    # Restore requires the filename as confirmation.
    r = await client.post("/api/system/restore", headers=auth,
                          json={"backup": backup_name, "confirm": "wrong"})
    assert r.status_code == 400
    r = await client.post("/api/system/restore", headers=auth,
                          json={"backup": backup_name, "confirm": backup_name})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["restored_from"] == backup_name
    assert body["integrity"] == "ok"
    assert body["pre_restore_backup"].startswith("agworkforce-prerestore-")

    # The live DB now holds the pre-mutation state.
    r = await client.get(f"/api/brain/records/{rec_id}", headers=auth)
    assert r.json()["record"]["content"] == "version-one"

    # Traversal / bogus names rejected.
    for bad in ("../agworkforce.db", "etc/passwd", "agworkforce-nope.db"):
        r = await client.post("/api/system/restore", headers=auth,
                              json={"backup": bad, "confirm": bad})
        assert r.status_code in (400, 404), bad

    # Cleanup snapshots created by this test (backup dir is backend/backups).
    bdir = Path(__file__).resolve().parents[1] / "backups"
    r = await client.get("/api/system/backups", headers=auth)
    names = {b["name"] for b in r.json()["backups"]}
    for n in names:
        if n == backup_name or n in body["pre_restore_backup"] or \
                n.startswith("agworkforce-prerestore-"):
            (bdir / n).unlink(missing_ok=True)


# ---------------- misc regression ----------------

@pytest.mark.asyncio
async def test_mission_retry_endpoint_requeues(client, auth, monkeypatch):
    """The real retry route must requeue FAILED tasks, clear cancel state and
    resume the mission — with the scheduler stubbed so no LLM runs."""
    from app.core.database import SessionLocal
    from app.orchestration import engine as _engine
    from app.orchestration import state as _state

    async def _noop(*a, **k):
        return None
    monkeypatch.setattr(_engine, "_schedule_mission", _noop)
    monkeypatch.setattr(_engine, "_finalize_mission", _noop)

    async with SessionLocal() as db:
        # owner dep resolves the lowest-id user — mission must belong to it.
        u = (await db.execute(
            select(User).order_by(User.id).limit(1))).scalars().first()
        if not u:
            u = User(username="founder", password_hash="!",
                     created_at=datetime.now(timezone.utc).isoformat())
            db.add(u)
            await db.flush()
        m = Mission(user_id=u.id, title="t", instruction="i",
                    status="FAILED", completed_at=utcnow())
        db.add(m)
        await db.flush()
        t = Task(mission_id=m.id, agent_id="research", title="t",
                 status="FAILED", error="boom", finished_at=utcnow())
        db.add(t)
        await db.commit()
        mid, tid = m.id, t.id
        _state.request_cancel(mid)

    r = await client.post(f"/api/missions/{mid}/retry", headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["retried"] == 1

    async with SessionLocal() as db:
        m2 = await db.get(Mission, mid)
        t2 = await db.get(Task, tid)
        assert m2.status == "RUNNING" and not m2.completed_at
        assert t2.status == "QUEUED" and t2.error == ""
    assert not _state.is_cancelled(mid)

    # Cleanup: mission sits RUNNING with a stubbed scheduler — fail it
    # honestly so it can't linger as a stranded active mission.
    async with SessionLocal() as db:
        m3 = await db.get(Mission, mid)
        m3.status = "FAILED"
        m3.completed_at = utcnow()
        await db.delete(await db.get(Task, tid))
        await db.delete(m3)
        await db.commit()
