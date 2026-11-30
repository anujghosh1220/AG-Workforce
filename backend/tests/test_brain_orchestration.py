import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.brain.service import BrainService
from app.core.database import Base
from app.models.missions import Mission
from app.orchestration.engine import submit_task
from app.orchestration.planner import parse_plan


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


@pytest.mark.asyncio
async def test_brain_classification_rules(db_session):
    svc = BrainService(db_session)
    # Agent cannot self-confirm financial facts.
    rec = await svc.write(
        user_id=1, kind="financial", subject_key="revenue",
        content="Revenue is $10k", classification="CONFIRMED",
        source_agent="financial_analyst")
    assert rec.classification == "REPORTED"
    assert rec.pending_approval is True

    rec2 = await svc.write(
        user_id=1, kind="fact", subject_key="x", content="hello",
        classification="OBSERVED", source_agent="research")
    assert rec2.classification == "OBSERVED"
    assert rec2.pending_approval is False


@pytest.mark.asyncio
async def test_brain_search_scoping(db_session):
    svc = BrainService(db_session)
    await svc.write(user_id=1, kind="fact", subject_key="a",
                    content="alpha secret", classification="REPORTED")
    await svc.write(user_id=2, kind="fact", subject_key="b",
                    content="beta other-user", classification="REPORTED")
    hits = await svc.search(1, query="beta")
    assert hits == []
    hits = await svc.search(1, query="alpha")
    assert len(hits) == 1


@pytest.mark.asyncio
async def test_submit_task_limits(db_session):
    from app.models.users import User
    from app.models.agents import AgentInstance
    from datetime import datetime, timezone
    db_session.add(User(id=1, username="f", password_hash="x",
                        created_at=datetime.now(timezone.utc).isoformat()))
    for aid in ("research", "executive", "lead_gen"):
        db_session.add(AgentInstance(id=aid, name=aid, status="IDLE", enabled=True))
    m = Mission(user_id=1, title="t", instruction="i", status="RUNNING")
    db_session.add(m)
    await db_session.flush()

    # Founder may assign any agent.
    t1 = await submit_task(db_session, mission=m, agent_id="research",
                           title="t1", description="d1", created_by_agent="founder")
    assert t1 is not None

    # Duplicate is deduplicated (same task returned, not a new row).
    t1b = await submit_task(db_session, mission=m, agent_id="research",
                            title="t1", description="d1", created_by_agent="founder")
    assert t1b.id == t1.id

    # Depth limit enforced — computed server-side from the parent chain,
    # never from a caller-supplied depth argument.
    from app.core.config import get_settings
    from app.models.missions import Task as _Task
    maxd = get_settings().max_delegation_depth
    parent = _Task(mission_id=m.id, agent_id="research", title="p",
                   description="d", depth=maxd)
    db_session.add(parent)
    await db_session.flush()
    deep = await submit_task(db_session, mission=m, agent_id="lead_gen",
                             title="deep", description="d",
                             parent_task_id=parent.id,
                             created_by_agent="founder")
    assert deep is None
    # A model-supplied depth argument cannot lower the computed depth.
    shallow = await submit_task(db_session, mission=m, agent_id="lead_gen",
                                title="shallow", description="d", depth=0,
                                parent_task_id=parent.id,
                                created_by_agent="founder")
    assert shallow is None

    # Disabled agent rejected.
    inst = await db_session.get(AgentInstance, "lead_gen")
    inst.enabled = False
    await db_session.flush()
    t2 = await submit_task(db_session, mission=m, agent_id="lead_gen",
                           title="t2", description="d2", created_by_agent="founder")
    assert t2 is None


@pytest.mark.asyncio
async def test_parse_plan_fallback():
    # Garbage LLM output -> single executive fallback task.
    plan = parse_plan("I cannot help with that.", "do something")
    assert plan["tasks"][0]["agent_id"] == "executive"

    # Valid JSON plan passes through.
    plan2 = parse_plan(
        '{"title":"T","tasks":[{"agent_id":"research","title":"a","description":"b","depends_on":[]}]}',
        "x")
    assert plan2["tasks"][0]["agent_id"] == "research"

    # Unknown agent -> fallback.
    plan3 = parse_plan(
        '{"tasks":[{"agent_id":"nobody","title":"a","description":"b"}]}', "x")
    assert plan3["tasks"][0]["agent_id"] == "executive"
