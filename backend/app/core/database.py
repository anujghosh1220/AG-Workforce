from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


engine = create_async_engine(
    get_settings().database_url, echo=False, future=True,
    # SQLite: `timeout` is the busy timeout — parallel agent tasks (Phase 10)
    # each hold their own session. A single tool call (e.g. web_search with
    # retries) can hold a write txn ~75s, so the timeout must exceed that.
    connect_args={"timeout": 120} if "sqlite" in get_settings().database_url else {},
)


async def ensure_sqlite_wal() -> None:
    """Enable WAL once — persists in the DB file; allows concurrent
    readers while a writer commits (needed for parallel agent tasks)."""
    if "sqlite" not in get_settings().database_url:
        return
    async with engine.begin() as conn:
        await conn.exec_driver_sql("PRAGMA journal_mode=WAL")


if "sqlite" in get_settings().database_url:
    # Per-connection pragmas: journal_mode persists in the file, but
    # synchronous=NORMAL and foreign_keys=ON are per-connection — a pooled
    # connection that missed them would silently lose FK enforcement.
    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_connect_pragmas(dbapi_conn, _record):
        try:
            cur = dbapi_conn.cursor()
            try:
                cur.execute("PRAGMA synchronous=NORMAL")
                cur.execute("PRAGMA foreign_keys=ON")
            finally:
                cur.close()
        except Exception:
            pass  # pragma setup must never break connection establishment
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db():
    async with SessionLocal() as session:
        yield session
