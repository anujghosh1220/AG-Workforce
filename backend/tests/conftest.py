import os
import tempfile

# Force a throwaway DB — never let an ambient DATABASE_URL point tests at real data.
_fd, _tmpdb = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmpdb}"
os.environ.setdefault("JWT_SECRET", "test-secret-key-that-is-long-enough-32bytes")
os.environ["EMBEDDING_ENABLED"] = "false"  # deterministic fast tests

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base, get_db
from app.main import app
from app.models import *  # noqa


@pytest_asyncio.fixture
async def client():
    engine = create_async_engine(os.environ["DATABASE_URL"], future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    from app.orchestration.engine import ensure_agent_instances
    async with Session() as s:
        await ensure_agent_instances(s)

    async def override_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_db
    async with AsyncClient(transport=ASGITransport(app=app),
                           base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest_asyncio.fixture
async def auth(client):
    """Single-owner mode: no credentials needed; returns empty headers."""
    return {}
