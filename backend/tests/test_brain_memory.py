import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.brain.service import BrainService
from app.core.database import Base
from app.models.brain import MemoryRecall


@pytest_asyncio.fixture
async def db():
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
async def test_dedupe_updates_not_duplicates(db):
    svc = BrainService(db)
    r1 = await svc.write(user_id=1, kind="fact", subject_key="cafe-x",
                         content="Cafe X opens at 9", classification="REPORTED")
    r2 = await svc.write(user_id=1, kind="fact", subject_key="cafe-x",
                         content="Cafe X opens at 9 and closes at 10",
                         classification="REPORTED")
    assert r1.id == r2.id
    assert "closes at 10" in r2.content


@pytest.mark.asyncio
async def test_lifecycle_archive_verify_delete(db):
    svc = BrainService(db)
    r = await svc.write(user_id=1, kind="fact", subject_key="k1",
                        content="memory-alpha content", classification="REPORTED")
    await svc.archive(1, r.id, True)
    hits = await svc.search(1, query="memory-alpha")
    assert hits == []
    hits = await svc.search(1, query="memory-alpha", include_archived=True)
    assert len(hits) == 1
    await svc.verify(1, r.id)
    assert r.verified and r.classification == "CONFIRMED"
    assert await svc.delete(1, r.id) is True
    assert await svc.get(1, r.id) is None


@pytest.mark.asyncio
async def test_relationships_bidirectional(db):
    svc = BrainService(db)
    a = await svc.write(user_id=1, kind="project", subject_key="p1",
                        content="Project one", classification="CONFIRMED")
    b = await svc.write(user_id=1, kind="decision", subject_key="d1",
                        content="Decision one", classification="CONFIRMED")
    await svc.link(1, b.id, a.id, "implements")
    rel_b = await svc.related(1, b.id)
    rel_a = await svc.related(1, a.id)
    assert any(x["relation"] == "implements" and x["direction"] == "out"
               for x in rel_b)
    assert any(x["relation"] == "implements" and x["direction"] == "in"
               for x in rel_a)
    # duplicate link is idempotent
    await svc.link(1, b.id, a.id, "implements")
    links = await svc.links_for(1, b.id)
    assert len(links) == 1


@pytest.mark.asyncio
async def test_verified_not_downgraded(db):
    svc = BrainService(db)
    r = await svc.write(user_id=1, kind="fact", subject_key="fact-1",
                        content="Confirmed fact content", classification="CONFIRMED")
    # Agent tries to overwrite with low-trust observation.
    out = await svc.update(1, r.id, content="contradicting claim",
                           classification="OBSERVED", source_agent="research")
    # Original record preserved; conflict stored separately.
    assert "Confirmed fact content" in out.content
    conflicts = await svc.search(1, query="contradicting", include_pending=True)
    assert len(conflicts) == 1
    rel = await svc.related(1, conflicts[0][0].id)
    assert any(x["relation"] == "contradicts" for x in rel)


@pytest.mark.asyncio
async def test_recall_logging(db):
    svc = BrainService(db)
    await svc.write(user_id=1, kind="decision", subject_key="dec-x",
                    content="Always verify sources", classification="CONFIRMED")
    hits = await svc.recall_for_task(
        1, agent_id="research", task_id=5, mission_id=2,
        query="verify sources research", limit=3)
    assert len(hits) >= 1
    recs = (await db.execute(
        __import__("sqlalchemy").select(MemoryRecall)
    )).scalars().all()
    assert len(recs) == len(hits)
    assert recs[0].agent_id == "research" and recs[0].task_id == 5


@pytest.mark.asyncio
async def test_keyword_fallback_without_embeddings(db):
    svc = BrainService(db)
    await svc.write(user_id=1, kind="research", subject_key="r1",
                    content="Kolkata cafe scene is growing rapidly",
                    classification="REPORTED")
    hits = await svc.search(1, query="Kolkata cafe", mode="keyword")
    assert len(hits) == 1
    hits_kw = await svc.search(1, query="nonexistent-term-xyz", mode="keyword")
    assert hits_kw == []
    # semantic mode degrades gracefully when embeddings disabled
    hits_sem = await svc.search(1, query="cafe kolkata", mode="semantic")
    assert isinstance(hits_sem, list)
