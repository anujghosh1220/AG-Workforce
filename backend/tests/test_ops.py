"""Ops-layer regression tests — durable job queue, zero-budget enforcement,
usage/readiness endpoints, auth primitives, storage guardrails."""
import time

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base, SessionLocal
from app.jobs import service as job_svc
from app.models.jobs import Job
from app.models.system import UsageRecord
from app.models.users import User


@pytest_asyncio.fixture
async def session_factory():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{td}/test.db", future=True)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        Session = async_sessionmaker(engine, expire_on_commit=False)
        yield Session
        await engine.dispose()


# ---------- Job queue ----------

@pytest.mark.asyncio
async def test_enqueue_idempotent(session_factory):
    async with session_factory() as db:
        j1 = await job_svc.enqueue(db, "heartbeat", {}, idempotency_key="k1")
        j2 = await job_svc.enqueue(db, "heartbeat", {}, idempotency_key="k1")
        assert j1.id == j2.id
        n = (await db.execute(select(Job))).scalars().all()
        assert len(n) == 1


@pytest.mark.asyncio
async def test_claim_run_complete(session_factory):
    async with session_factory() as db:
        job = await job_svc.enqueue(db, "heartbeat")
        claimed = await job_svc.claim(db, "worker-A")
        assert claimed and claimed.id == job.id
        assert claimed.status == "RUNNING"
        assert claimed.lease_owner == "worker-A"
        # Second worker cannot claim the same job.
        assert await job_svc.claim(db, "worker-B") is None
        assert await job_svc.succeed(db, claimed, "worker-A", "ok") is True
        await db.refresh(claimed)
        assert claimed.status == "DONE"


@pytest.mark.asyncio
async def test_expired_lease_recovery(session_factory):
    async with session_factory() as db:
        job = await job_svc.enqueue(db, "heartbeat")
        job.status = "RUNNING"
        job.lease_owner = "dead-worker"
        job.lease_until = "2000-01-01T00:00:00+00:00"  # long expired
        job.run_at = "2000-01-01T00:00:00+00:00"
        await db.commit()
        reclaimed = await job_svc.claim(db, "worker-B")
        assert reclaimed and reclaimed.id == job.id
        assert reclaimed.attempts == 1


@pytest.mark.asyncio
async def test_fail_backoff_then_dead(session_factory):
    async with session_factory() as db:
        job = await job_svc.enqueue(db, "heartbeat", max_attempts=2)
        for expected_status in ("PENDING", "DEAD"):
            claimed = await job_svc.claim(db, "w")
            assert claimed
            assert await job_svc.fail(db, claimed, "w", "boom") is True
            await db.refresh(claimed)
            assert claimed.status == expected_status
            if expected_status == "PENDING":
                # Backoff pushed run_at into the future — not claimable yet.
                assert await job_svc.claim(db, "w") is None
                # Simulate the backoff window elapsing.
                claimed.run_at = "2000-01-01T00:00:00+00:00"
                await db.commit()


@pytest.mark.asyncio
async def test_recover_expired_sweep(session_factory):
    async with session_factory() as db:
        j = await job_svc.enqueue(db, "heartbeat")
        j.status = "RUNNING"
        j.lease_until = "2000-01-01T00:00:00+00:00"
        await db.commit()
        n = await job_svc.recover_expired(db)
        assert n == 1
        await db.refresh(j)
        assert j.status == "PENDING"


@pytest.mark.asyncio
async def test_crash_loop_dead_letters(session_factory):
    """A job whose attempts are exhausted must NOT be reclaimed after lease
    expiry — it dead-letters instead of looping forever."""
    async with session_factory() as db:
        job = await job_svc.enqueue(db, "heartbeat", max_attempts=1)
        claimed = await job_svc.claim(db, "w")   # attempts -> 1
        assert claimed
        # Simulate the worker dying mid-run: lease expires.
        claimed.lease_until = "2000-01-01T00:00:00+00:00"
        await db.commit()
        # Not claimable (attempts exhausted) and boot sweep dead-letters it.
        assert await job_svc.claim(db, "w2") is None
        n = await job_svc.recover_expired(db)
        assert n == 1
        await db.refresh(claimed)
        assert claimed.status == "DEAD"


@pytest.mark.asyncio
async def test_lease_fencing_rejects_stale_worker(session_factory):
    """succeed/fail from a worker that lost its lease must be discarded."""
    async with session_factory() as db:
        job = await job_svc.enqueue(db, "heartbeat")
        claimed = await job_svc.claim(db, "worker-A")
        assert claimed
        # worker-B cannot complete worker-A's job.
        assert await job_svc.succeed(db, claimed, "worker-B", "sneaky") is False
        assert await job_svc.fail(db, claimed, "worker-B", "sneaky") is False
        await db.refresh(claimed)
        assert claimed.status == "RUNNING"
        assert claimed.lease_owner == "worker-A"


@pytest.mark.asyncio
async def test_worker_process_one_end_to_end(session_factory, monkeypatch):
    """The real worker path: claim -> handler -> DONE via process_one,
    with SessionLocal pointed at the test engine."""
    import app.jobs.worker as worker_mod
    import app.jobs.handlers  # noqa: F401 — registers handlers
    monkeypatch.setattr(worker_mod, "SessionLocal", session_factory)
    async with session_factory() as db:
        await job_svc.enqueue(db, "heartbeat")
    assert await worker_mod.process_one("test-worker") is True
    async with session_factory() as db:
        job = (await db.execute(select(Job))).scalars().one()
        assert job.status == "DONE"
        assert "pong" in job.result
        # Queue empty now.
        assert await worker_mod.process_one("test-worker") is False


@pytest.mark.asyncio
async def test_worker_unknown_type_dead_letters(session_factory, monkeypatch):
    import app.jobs.worker as worker_mod
    monkeypatch.setattr(worker_mod, "SessionLocal", session_factory)
    async with session_factory() as db:
        await job_svc.enqueue(db, "no.such.handler", max_attempts=1)
    assert await worker_mod.process_one("w") is True
    async with session_factory() as db:
        job = (await db.execute(select(Job))).scalars().one()
        assert job.status == "DEAD"


# ---------- Zero-budget enforcement ----------

@pytest.mark.asyncio
async def test_zero_budget_blocks_metered(monkeypatch):
    from app.core.config import get_settings
    from app.providers import registry
    monkeypatch.setenv("ZERO_BUDGET_MODE", "true")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="ZERO_BUDGET_MODE"):
            registry.resolve("groq", "llama-3")
        # Ollama still resolves.
        provider, model = registry.resolve("", "qwen2.5:7b")
        assert provider.name == "ollama"
    finally:
        monkeypatch.delenv("ZERO_BUDGET_MODE", raising=False)
        get_settings.cache_clear()


# ---------- Auth primitives ----------

def test_password_hash_roundtrip():
    from app.core.auth import hash_password, verify_password
    h = hash_password("correct horse battery staple")
    assert h.startswith("pbkdf2$")
    assert verify_password("correct horse battery staple", h)
    assert not verify_password("wrong", h)


def test_session_token_roundtrip(monkeypatch):
    from app.core.auth import create_session_token, verify_session_token
    monkeypatch.setenv("AUTH_TOKEN_SECRET", "test-secret-0123456789abcdef")
    tok = create_session_token(42)
    assert verify_session_token(tok) == 42
    assert verify_session_token(tok + "x") is None
    assert verify_session_token("garbage") is None


def test_session_token_expiry_and_wrong_secret(monkeypatch):
    import json, base64, time
    from app.core.auth import (create_session_token, verify_session_token,
                               _b64e, _secret)
    import hmac, hashlib
    monkeypatch.setenv("AUTH_TOKEN_SECRET", "test-secret-0123456789abcdef")
    # Expired token: forge payload with past exp, sign with the real secret.
    body = _b64e(json.dumps({"sub": 7, "exp": int(time.time()) - 10}).encode())
    sig = _b64e(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    assert verify_session_token(f"{body}.{sig}") is None
    # Token signed with a DIFFERENT secret must not verify.
    other = hmac.new(b"attacker-secret-0000000000", body.encode(),
                     hashlib.sha256).digest()
    assert verify_session_token(f"{body}.{_b64e(other)}") is None
    # Sanity: a fresh token still works.
    assert verify_session_token(create_session_token(7)) == 7


def test_auth_secret_required_when_enabled(monkeypatch):
    """No silent fallback: AUTH_ENABLED with a missing/short secret must
    fail loudly, never sign with a default key."""
    from app.core.auth import validate_auth_config
    from app.core.config import get_settings
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.delenv("AUTH_TOKEN_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="AUTH_TOKEN_SECRET"):
            validate_auth_config()
        # And token creation fails closed too.
        with pytest.raises(RuntimeError):
            from app.core.auth import create_session_token
            create_session_token(1)
    finally:
        monkeypatch.delenv("AUTH_ENABLED", raising=False)
        get_settings.cache_clear()


# ---------- Storage guardrails ----------

def test_storage_write_cap_and_traversal(tmp_path):
    from app.services.storage import LocalStorage, StorageError, MAX_OUTPUT_BYTES
    st = LocalStorage(root=tmp_path)
    # Oversize write rejected.
    with pytest.raises(StorageError):
        st.write("big.md", "x" * (MAX_OUTPUT_BYTES + 1))
    # Traversal / unsafe names rejected.
    for bad in ("../evil.md", "a/b.md", "..\\win.md", "name.", "with space.md"):
        with pytest.raises(StorageError):
            st.write(bad, "x")
        with pytest.raises(StorageError):
            st.read(bad)
    # Normal write/read roundtrip + atomic file exists.
    p = st.write("report-2026.md", "hello")
    assert p.read_text() == "hello"
    assert st.read("report-2026.md") == "hello"
    assert st.exists("report-2026.md")


# ---------- API endpoints ----------

@pytest.mark.asyncio
async def test_ready_endpoint(client):
    r = await client.get("/api/ready")
    assert r.status_code == 200 and r.json()["status"] == "ready"


@pytest.mark.asyncio
async def test_usage_endpoint(client):
    r = await client.get("/api/system/usage")
    assert r.status_code == 200
    body = r.json()
    assert "zero_budget_mode" in body and "providers" in body
    assert "jobs" in body and "warnings" in body
    assert body["ai_requests"] >= 0


@pytest.mark.asyncio
async def test_jobs_endpoint_roundtrip(client):
    r = await client.post("/api/system/jobs",
                          json={"type": "heartbeat", "idempotency_key": "api-k1"})
    assert r.status_code == 200 and r.json()["status"] == "PENDING"
    # Same key → same job, no duplicate.
    r2 = await client.post("/api/system/jobs",
                           json={"type": "heartbeat", "idempotency_key": "api-k1"})
    assert r2.json()["id"] == r.json()["id"]
    r3 = await client.post("/api/system/jobs", json={"type": "bogus.type"})
    assert r3.status_code == 400
    r4 = await client.get("/api/system/jobs?status=PENDING")
    assert any(j["type"] == "heartbeat" for j in r4.json()["jobs"])
    # Invalid input → 422, not 500 / instant-DEAD.
    r5 = await client.post("/api/system/jobs",
                           json={"type": "heartbeat", "max_attempts": 0})
    assert r5.status_code == 422
    r6 = await client.post("/api/system/jobs",
                           json={"type": "heartbeat", "priority": "abc"})
    assert r6.status_code == 422
    r7 = await client.post("/api/system/jobs",
                           json={"type": "heartbeat", "payload": "notadict"})
    assert r7.status_code == 422


@pytest.mark.asyncio
async def test_auth_login_disabled_by_default(client):
    r = await client.post("/api/auth/login",
                          json={"username": "founder", "password": "x"})
    assert r.status_code == 404  # auth not enabled in local mode


@pytest.mark.asyncio
async def test_owner_requires_token_when_auth_enabled(session_factory, monkeypatch):
    """AUTH_ENABLED=true → owner dep demands a valid bearer token."""
    from fastapi import HTTPException
    from app.api.deps import owner
    from app.core.auth import create_session_token, hash_password
    from app.core.config import get_settings
    from app.models.users import User
    from app.models.missions import utcnow

    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("AUTH_TOKEN_SECRET", "test-secret-0123456789abcdef")
    get_settings.cache_clear()
    try:
        async with session_factory() as db:
            u = User(username="founder", password_hash=hash_password("pw"),
                     created_at=utcnow())
            db.add(u); await db.commit(); await db.refresh(u)

            class FakeReq:
                def __init__(self, auth=None):
                    self.headers = ({"authorization": auth} if auth else {})

            # No token → 401
            with pytest.raises(HTTPException) as e:
                await owner(FakeReq(), db)
            assert e.value.status_code == 401
            # Bad token → 401
            with pytest.raises(HTTPException):
                await owner(FakeReq("Bearer garbage"), db)
            # Valid token → the user
            got = await owner(FakeReq(f"Bearer {create_session_token(u.id)}"), db)
            assert got.id == u.id
    finally:
        monkeypatch.delenv("AUTH_ENABLED", raising=False)
        monkeypatch.delenv("AUTH_TOKEN_SECRET", raising=False)
        get_settings.cache_clear()
