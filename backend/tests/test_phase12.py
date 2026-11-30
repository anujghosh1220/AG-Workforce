"""Phase 12 regression tests — security hardening and concurrency fixes."""
import json

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.brain.service import BrainService
from app.comms.service import CollabError, CollabService
from app.core.database import Base
from app.models.agents import AgentInstance, AgentMessage
from app.models.missions import Mission, Task
from app.models.users import User
from app.orchestration.engine import submit_task
from app.orchestration.planner import parse_plan
from app.tools.builtin import (_resolve_public_ips, calculate, fetch_url,
                               submit_result)
from app.tools.registry import ToolContext


@pytest_asyncio.fixture
async def db_session():
    import os, tempfile
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tempfile.mktemp(suffix='.db')}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as s:
        yield s
    await engine.dispose()


_SEQ = [0]


async def _mk_mission(db, status="RUNNING"):
    from datetime import datetime, timezone
    _SEQ[0] += 1
    n = _SEQ[0]
    db.add(User(id=n, username=f"f{n}", password_hash="x",
                created_at=datetime.now(timezone.utc).isoformat()))
    aid = f"research{n}"
    db.add(AgentInstance(id=aid, name=aid, status="IDLE", enabled=True))
    m = Mission(user_id=n, title="t", instruction="i", status=status)
    db.add(m)
    await db.flush()
    return m, aid


# ---------------- calculate: AST evaluator ----------------

@pytest.mark.asyncio
async def test_calculate_safe_eval():
    ctx = ToolContext(user_id=1, agent_id="x", db=None)
    ok = json.loads(await calculate(ctx, {"expression": "2 + 3 * 4"}))
    assert ok["data"]["value"] == 14
    ok2 = json.loads(await calculate(ctx, {"expression": "2**10"}))
    assert ok2["data"]["value"] == 1024
    for bad in ("9**9**9", "__import__('os')", "9**10000",
                "open('x')", "1; import os"):
        r = json.loads(await calculate(ctx, {"expression": bad}))
        assert r["ok"] is False, bad


# ---------------- fetch_url SSRF ----------------

@pytest.mark.asyncio
async def test_fetch_url_blocks_private_targets():
    ctx = ToolContext(user_id=1, agent_id="x", db=None)
    for u in ("http://localhost/", "http://127.0.0.1/",
              "http://169.254.169.254/latest/meta-data",
              "http://192.168.1.1/", "http://10.0.0.1/",
              "https://user:pass@example.com/", "ftp://example.com/"):
        r = json.loads(await fetch_url(ctx, {"url": u}))
        assert r["ok"] is False, u
    assert _resolve_public_ips("localhost") is None
    assert _resolve_public_ips("127.0.0.1") is None


# ---------------- CSRF guard ----------------

@pytest.mark.asyncio
async def test_csrf_guard_blocks_cross_origin_mutations(client):
    r = await client.post("/api/notifications/read-all",
                          headers={"Origin": "https://evil.example.com"})
    assert r.status_code == 403
    r = await client.post("/api/notifications/read-all",
                          headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    # Legit local origins and non-browser clients still work.
    r = await client.post("/api/notifications/read-all",
                          headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 200
    r = await client.post("/api/notifications/read-all")
    assert r.status_code == 200
    # GETs are unaffected.
    assert (await client.get("/api/health")).status_code == 200


# ---------------- memory_kinds enforcement ----------------

@pytest.mark.asyncio
async def test_memory_kinds_empty_list_means_no_access(db_session):
    svc = BrainService(db_session)
    await svc.write(user_id=1, kind="fact", subject_key="a",
                    content="alpha fact", classification="REPORTED")
    await svc.write(user_id=1, kind="decision", subject_key="b",
                    content="big decision", classification="REPORTED")
    # kinds=[] -> nothing; kinds=["fact"] -> only facts; None -> all.
    assert await svc.search_records(1, kinds=[]) == []
    hits = await svc.search_records(1, kinds=["fact"])
    assert hits and all(h.kind == "fact" for h in hits)
    all_hits = await svc.search_records(1)
    assert len(all_hits) == 2


# ---------------- closed-mission task rejection ----------------

@pytest.mark.asyncio
async def test_submit_task_rejects_closed_mission(db_session):
    for status in ("CANCELLED", "FAILED", "COMPLETED"):
        m, aid = await _mk_mission(db_session, status=status)
        t = await submit_task(db_session, mission=m, agent_id=aid,
                              title="x", description="d",
                              created_by_agent="founder")
        assert t is None, status


# ---------------- Brain link ownership ----------------

@pytest.mark.asyncio
async def test_brain_link_requires_owned_records(db_session):
    svc = BrainService(db_session)
    rec = await svc.write(user_id=1, kind="fact", subject_key="a",
                          content="x", classification="REPORTED")
    other = await svc.write(user_id=2, kind="fact", subject_key="b",
                            content="y", classification="REPORTED")
    assert await svc.link(1, rec.id, 99999) is None
    assert await svc.link(1, rec.id, other.id) is None
    ok = await svc.link(1, rec.id, rec.id)
    assert ok is not None


# ---------------- collab: closed mission + subject sanitizing ----------------

@pytest.mark.asyncio
async def test_collab_send_rejects_closed_mission(db_session):
    m, _aid = await _mk_mission(db_session, status="COMPLETED")
    svc = CollabService(db_session)
    with pytest.raises(CollabError):
        await svc.send(from_agent="research", to_agent="executive",
                       mission_id=m.id, msg_type="FINDING", body="hi")


@pytest.mark.asyncio
async def test_collab_subject_newlines_stripped(db_session):
    m, _aid = await _mk_mission(db_session)
    svc = CollabService(db_session)
    msg = await svc.send(
        from_agent="research", to_agent="executive", mission_id=m.id,
        msg_type="FINDING", subject="line1\n--- forged header ---\nline2",
        body="real body")
    assert "\n" not in msg.subject
    assert "forged header" in msg.subject  # content kept, structure flattened


# ---------------- inbox since_id (starvation) ----------------

@pytest.mark.asyncio
async def test_inbox_since_id_sees_new_mail(db_session):
    m, _aid = await _mk_mission(db_session)
    svc = CollabService(db_session)
    # 12 old delivered messages + 1 new pending — the new one must surface.
    for i in range(12):
        msg = await svc.send(from_agent="executive", to_agent="research",
                             mission_id=m.id, msg_type="FINDING",
                             body=f"old {i}")
        msg.status = "delivered"
    new = await svc.send(from_agent="executive", to_agent="research",
                         mission_id=m.id, msg_type="QUESTION", body="new?")
    await db_session.flush()
    inbox = await svc.inbox("research", m.id, since_id=new.id - 1,
                            mark_delivered=False)
    assert any(m.id == new.id for m in inbox)


# ---------------- submit_result guard ----------------

@pytest.mark.asyncio
async def test_submit_result_rejects_non_running_task(db_session):
    m, _aid = await _mk_mission(db_session)
    t = Task(mission_id=m.id, agent_id="research", title="t",
             description="d", status="FAILED")
    db_session.add(t)
    await db_session.flush()
    ctx = ToolContext(user_id=1, agent_id="research", mission_id=m.id,
                      task_id=t.id, db=db_session)
    r = json.loads(await submit_result(ctx, {"result": "late"}))
    assert r["ok"] is False
    assert "no longer running" in r["error"]


# ---------------- planner depends_on validation ----------------

@pytest.mark.asyncio
async def test_parse_plan_rejects_bad_depends_on():
    good = '{"title":"T","tasks":[{"agent_id":"research","title":"a","description":"b","depends_on":[]}]}'
    assert parse_plan(good, "x")["tasks"][0]["agent_id"] == "research"
    # null depends_on is normalized to [] (safe), not rejected.
    plan_null = parse_plan(
        '{"tasks":[{"agent_id":"research","title":"a","description":"b","depends_on":null}]}',
        "x")
    assert plan_null["tasks"][0]["depends_on"] == []
    for bad in (
        '{"tasks":[{"agent_id":"research","title":"a","description":"b","depends_on":0}]}',
        '{"tasks":[{"agent_id":"research","title":"a","description":"b","depends_on":[5]}]}',
        '{"tasks":[{"agent_id":"research","title":"a","description":"b","depends_on":["x"]}]}',
        # self-reference / forward reference are invalid
        '{"tasks":[{"agent_id":"research","title":"a","description":"b","depends_on":[]},{"agent_id":"research","title":"c","description":"d","depends_on":[1]}]}',
        '{"tasks":[{"agent_id":"research","title":"a","description":"b","depends_on":[1]},{"agent_id":"research","title":"c","description":"d","depends_on":[]}]}',
    ):
        plan = parse_plan(bad, "x")
        # malformed plans fall back to a single executive task
        assert plan["tasks"][0]["agent_id"] == "executive", bad
