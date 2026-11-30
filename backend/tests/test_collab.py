"""Phase 10: collaboration service tests — messaging, threads, limits, isolation."""
import pytest
import pytest_asyncio
from sqlalchemy import select

from app.comms.service import CollabError, CollabService
from app.core.database import SessionLocal
from app.models.agents import AgentMessage
from app.models.missions import Mission, Task
from app.models.users import User


@pytest_asyncio.fixture(autouse=True)
async def _tables(client):
    """Ensure schema exists (client fixture creates tables)."""
    return client


async def _mk_mission(status="RUNNING"):
    async with SessionLocal() as db:
        u = (await db.execute(select(User))).scalars().first()
        if not u:
            u = User(username="founder", password_hash="")
            db.add(u)
            await db.flush()
        m = Mission(user_id=u.id, title="collab test", instruction="test",
                    status=status)
        db.add(m)
        await db.flush()
        t = Task(mission_id=m.id, agent_id="research", title="t",
                 description="d", status="RUNNING")
        db.add(t)
        await db.flush()
        await db.commit()
        return m.id, t.id


async def _send(mission_id, task_id, **kw):
    async with SessionLocal() as db:
        msg = await CollabService(db).send(
            mission_id=mission_id, task_id=task_id,
            from_agent=kw.pop("from_agent", "research"),
            to_agent=kw.pop("to_agent", "business_strategist"),
            msg_type=kw.pop("msg_type", "FINDING"),
            subject=kw.pop("subject", "s"),
            body=kw.pop("body", "b"), **kw)
        await db.commit()
        return msg


@pytest.mark.asyncio
async def test_send_and_thread():
    mid, tid = await _mk_mission()
    m1 = await _send(mid, tid, msg_type="FINDING", subject="market size",
                     body="TAM is large")
    assert m1.msg_type == "FINDING" and m1.status == "pending"
    assert m1.thread_id == m1.id

    # Reply in thread
    async with SessionLocal() as db:
        m2 = await CollabService(db).send(
            from_agent="business_strategist", to_agent="research",
            mission_id=mid, task_id=tid, msg_type="CHALLENGE",
            subject="evidence?", body="source?", parent_id=m1.id)
        await db.commit()
    assert m2.thread_id == m1.thread_id
    assert m2.parent_id == m1.id

    async with SessionLocal() as db:
        msgs = await CollabService(db).thread_messages(m1.thread_id)
        assert len(msgs) == 2
        threads = await CollabService(db).mission_threads(mid)
        assert len(threads) == 1
        assert threads[0].has_conflict is True
        assert set(threads[0].participants) == {"research", "business_strategist"}


@pytest.mark.asyncio
async def test_unknown_agents_rejected():
    mid, tid = await _mk_mission()
    with pytest.raises(CollabError):
        await _send(mid, tid, to_agent="nonexistent_agent")
    with pytest.raises(CollabError):
        await _send(mid, tid, from_agent="ghost_agent")
    with pytest.raises(CollabError):
        await _send(mid, tid, to_agent="research")  # self-message


@pytest.mark.asyncio
async def test_mission_isolation():
    mid1, tid1 = await _mk_mission()
    mid2, tid2 = await _mk_mission()
    m = await _send(mid1, tid1, body="secret finding")
    async with SessionLocal() as db:
        inbox2 = await CollabService(db).inbox("business_strategist", mid2)
        assert inbox2 == []
        # cross-mission reply rejected
        with pytest.raises(CollabError):
            await CollabService(db).send(
                from_agent="research", to_agent="business_strategist",
                mission_id=mid2, task_id=tid2, msg_type="ANSWER",
                body="x", parent_id=m.id)


@pytest.mark.asyncio
async def test_agent_message_requires_mission():
    with pytest.raises(CollabError):
        await _send(None, None, body="no mission")


@pytest.mark.asyncio
async def test_duplicate_detection():
    mid, tid = await _mk_mission()
    m1 = await _send(mid, tid, body="identical body here")
    m2 = await _send(mid, tid, body="identical body here")
    assert m1.id == m2.id  # idempotent return of existing


@pytest.mark.asyncio
async def test_status_transitions():
    mid, tid = await _mk_mission()
    m = await _send(mid, tid)
    async with SessionLocal() as db:
        svc = CollabService(db)
        inbox = await svc.inbox("business_strategist", mid)
        assert len(inbox) == 1 and inbox[0].status == "delivered"
        assert await svc.acknowledge(m.id, "business_strategist")
        row = await db.get(AgentMessage, m.id)
        assert row.status == "acknowledged"
        # wrong agent cannot ack
        assert not await svc.acknowledge(m.id, "research")
        n = await svc.resolve_thread(m.thread_id, "executive")
        assert n == 1
        row = await db.get(AgentMessage, m.id)
        assert row.status == "resolved" and row.resolved_by == "executive"


@pytest.mark.asyncio
async def test_per_mission_limit():
    from app.core.config import get_settings
    mid, tid = await _mk_mission()
    s = get_settings()
    # task_id=None skips the per-task cap so the per-mission cap is what binds
    for i in range(s.collab_max_per_mission):
        await _send(mid, None, body=f"msg {i} unique")
    with pytest.raises(CollabError, match="per-mission"):
        await _send(mid, None, body="one too many")


@pytest.mark.asyncio
async def test_thread_round_limit():
    mid, tid = await _mk_mission()
    m = await _send(mid, tid, body="root")
    # chain replies until depth cap
    parent = m
    senders = ["business_strategist", "research"]
    i = 0
    try:
        for _ in range(20):
            async with SessionLocal() as db:
                child = await CollabService(db).send(
                    from_agent=senders[i % 2],
                    to_agent="research" if senders[i % 2] == "business_strategist" else "business_strategist",
                    mission_id=mid, task_id=tid, msg_type="ANSWER",
                    body=f"reply {i}", parent_id=parent.id)
                await db.commit()
            parent = child
            i += 1
    except CollabError as e:
        assert "round limit" in str(e)
        return
    pytest.fail("round limit never enforced")


@pytest.mark.asyncio
async def test_unanswered_questions():
    mid, tid = await _mk_mission()
    q = await _send(mid, tid, msg_type="QUESTION", to_agent="research",
                    from_agent="business_strategist", body="what is your source?")
    async with SessionLocal() as db:
        un = await CollabService(db).unanswered_questions(mid)
        assert len(un) == 1 and un[0].msg_type == "QUESTION"
    # answer it inside the same thread
    await _send(mid, tid, msg_type="ANSWER", from_agent="research",
                to_agent="business_strategist", body="zomato listing",
                parent_id=q.id)
    async with SessionLocal() as db:
        un = await CollabService(db).unanswered_questions(mid)
        assert un == []


@pytest.mark.asyncio
async def test_inbox_scoped_to_mission():
    mid, tid = await _mk_mission()
    await _send(mid, tid, to_agent="executive", body="for exec")
    async with SessionLocal() as db:
        inbox = await CollabService(db).inbox("executive", mid)
        assert len(inbox) == 1 and inbox[0].status == "delivered"
        # second read: already delivered -> still returned? status delivered is
        # still unread-ish; ensure no crash and content present
        inbox2 = await CollabService(db).inbox("executive", mid, mark_delivered=False)
        assert len(inbox2) == 1
