import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import routes_agents, routes_brain, routes_comms, routes_founder, routes_missions, routes_outputs, routes_system
from app.core.database import Base, SessionLocal, engine, ensure_sqlite_wal
from app.core.migrations import apply_migrations
from app.models import *  # noqa: F401,F403  (register all tables)
from app.orchestration.engine import ensure_agent_instances
from app.services.briefing import scheduler_loop
from app.tools.builtin import register_builtin_tools

async def _task_watchdog() -> None:
    """Periodic dump of live coroutine stacks — diagnoses stuck agent tasks."""
    import traceback
    while True:
        await asyncio.sleep(180)
        me = asyncio.current_task()
        for t in asyncio.all_tasks():
            if t is me or t.done():
                continue
            print(f"\n===== WATCHDOG task {t.get_name()} =====", flush=True)
            print("".join(traceback.format_list(t.get_stack())), flush=True)


LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    register_builtin_tools()
    from app.core.auth import validate_auth_config
    validate_auth_config()  # fail fast on AUTH_ENABLED + weak/missing secret
    await ensure_sqlite_wal()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as db:
        await apply_migrations(db)
        await ensure_agent_instances(db)
        # Recover missions/agents orphaned by a previous shutdown: the
        # scheduler is in-process, so anything still active is dead.
        from app.orchestration.engine import recover_interrupted_work
        await recover_interrupted_work(db)
    sched = asyncio.create_task(scheduler_loop())
    # Durable job worker — in-process by default; set JOB_WORKER_ENABLED=false
    # when a dedicated `python -m app.jobs.worker` host takes over.
    from app.core.config import get_settings as _gs
    from app.jobs import handlers as _job_handlers  # noqa: F401 (registers)
    from app.jobs.worker import run_forever as _job_run
    jobs = (asyncio.create_task(_job_run())
            if _gs().job_worker_enabled else None)
    # Stack-dump watchdog is debug tooling — off by default, enable with
    # AG_WATCHDOG=1 to diagnose stuck tasks.
    import os
    watchdog = (asyncio.create_task(_task_watchdog())
                if os.environ.get("AG_WATCHDOG") == "1" else None)
    yield
    sched.cancel()
    if jobs:
        jobs.cancel()
    if watchdog:
        watchdog.cancel()
    await engine.dispose()


app = FastAPI(title="AG Workforce", version="0.2.0", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)

# Local-only guard: even if the process is accidentally bound to a public
# interface, API/docs traffic from non-loopback clients is rejected.
@app.middleware("http")
async def local_only(request: Request, call_next):
    # LOCAL_ONLY_GUARD=false is ONLY for hosted deployments sitting behind an
    # authenticating reverse proxy with AUTH_ENABLED=true — see
    # PRODUCTION_SECURITY_CHECKLIST.md. Default keeps loopback enforcement.
    from app.core.config import get_settings
    if not get_settings().local_only_guard:
        return await call_next(request)
    client_host = request.client.host if request.client else ""
    path = request.url.path
    if path.startswith(("/api", "/auth")) and client_host not in LOCAL_HOSTS:
        return JSONResponse({"detail": "local access only"}, status_code=403)
    return await call_next(request)


# CSRF guard: the API is unauthenticated by design, so any website the founder
# visits could otherwise fire simple cross-origin POSTs (no CORS preflight) at
# state-changing endpoints — e.g. confirming Brain records or cancelling
# missions. Browsers always send Origin/Sec-Fetch-Site on such requests; we
# reject anything that is not same-origin/loopback. Non-browser clients
# (curl, the SPA's same-origin fetch) send neither header and are unaffected.
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


@app.middleware("http")
async def csrf_guard(request: Request, call_next):
    if request.method in _MUTATING_METHODS and request.url.path.startswith("/api"):
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail": "cross-site request blocked"},
                                status_code=403)
        origin = request.headers.get("origin")
        if origin:
            from urllib.parse import urlparse
            ohost = (urlparse(origin).hostname or "").lower()
            if ohost not in _LOOPBACK_HOSTS:
                from app.core.config import get_settings
                # Compare FULL normalized origins (scheme://host[:port]) —
                # matching on hostname alone would accept any scheme/port
                # on an allowed host. PUBLIC_ORIGINS entries must be full
                # origins like "https://app.example.com".
                def _okey(u: str) -> str:
                    p = urlparse(u if "://" in u else f"https://{u}")
                    port = p.port or (443 if p.scheme == "https" else 80)
                    return f"{p.scheme}://{(p.hostname or '').lower()}:{port}"
                allowed = {_okey(h) for h in
                           get_settings().public_origins.split(",") if h.strip()}
                if _okey(origin) not in allowed:
                    return JSONResponse({"detail": "cross-origin request blocked"},
                                        status_code=403)
    return await call_next(request)

from app.core.config import get_settings as _settings
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"]
        + [o.strip() for o in _settings().public_origins.split(",") if o.strip()],
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(routes_missions.router)
app.include_router(routes_agents.router)
app.include_router(routes_brain.router)
app.include_router(routes_founder.router)
app.include_router(routes_comms.router)
app.include_router(routes_outputs.router)
app.include_router(routes_system.router)


@app.get("/api/health")
async def health():
    return {"status": "ok", "mode": "single-owner-local"}


# Serve the built SPA when present (production single-process mode).
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="spa")
