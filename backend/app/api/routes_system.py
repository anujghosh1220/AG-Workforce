"""Feed, notifications, approvals, settings, providers/status, SSE stream."""
import asyncio
import json
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner
from app.core.config import get_settings as _get_app_settings
from app.core.database import get_db
from app.core.events import bus
from app.models.agents import AgentMessage
from app.models.brain import BrainRecord
from app.models.missions import Mission, Task, utcnow
from app.models.system import AppSetting, Approval, Notification, UsageRecord
from app.models.users import User
from app.providers.registry import provider_names
from app.providers.ollama import OllamaProvider
from app.services.settings_svc import all_settings, set_setting

router = APIRouter(prefix="/api", tags=["system"])


# ---------- Feed ----------

@router.get("/feed")
async def feed(agent: str = "", category: str = "", priority: str = "",
               limit: int = 50, user: User = Depends(owner),
               db: AsyncSession = Depends(get_db)):
    """Intelligence feed: notifications + mission events + brain highlights."""
    limit = min(max(limit, 1), 200)
    items = []
    stmt = select(Notification).where(Notification.user_id == user.id)
    if priority:
        stmt = stmt.where(Notification.priority == priority)
    if category:
        stmt = stmt.where(Notification.category == category)
    notifs = (await db.execute(
        stmt.order_by(Notification.created_at.desc()).limit(limit)
    )).scalars().all()
    for n in notifs:
        items.append({
            "id": f"n{n.id}", "ts": n.created_at, "type": "notification",
            "agent": "", "priority": n.priority, "category": n.category,
            "title": n.title, "body": n.body, "ref_type": n.ref_type,
            "ref_id": n.ref_id, "read": n.read,
        })
    # Recent mission completions & important brain records.
    missions = (await db.execute(
        select(Mission).where(Mission.user_id == user.id,
                              Mission.status.in_(["COMPLETED", "FAILED", "CANCELLED"]))
        .order_by(Mission.completed_at.desc()).limit(20)
    )).scalars().all()
    for m in missions:
        items.append({
            "id": f"m{m.id}", "ts": m.completed_at or m.updated_at,
            "type": "mission", "agent": "executive",
            "priority": "normal" if m.status == "COMPLETED" else "high",
            "category": "mission", "title": f"Mission {m.status.lower()}: {m.title}",
            "body": (m.result_summary or "")[:400],
            "ref_type": "mission", "ref_id": str(m.id), "read": True,
        })
    records = (await db.execute(
        select(BrainRecord).where(
            BrainRecord.user_id == user.id,
            BrainRecord.classification.in_(["RECOMMENDED", "CONFIRMED"]),
            BrainRecord.archived.is_(False),
            BrainRecord.pending_approval.is_(False),
        ).order_by(BrainRecord.created_at.desc()).limit(20)
    )).scalars().all()
    for r in records:
        items.append({
            "id": f"b{r.id}", "ts": r.created_at, "type": "brain",
            "agent": r.source_agent or "brain", "priority": "normal",
            "category": r.kind, "title": r.title or r.subject_key,
            "body": r.content[:400], "ref_type": "brain", "ref_id": str(r.id),
            "read": True,
        })
    if agent:
        items = [i for i in items if i["agent"] == agent]
    items.sort(key=lambda x: x["ts"], reverse=True)
    return {"items": items[:limit]}


# ---------- Notifications ----------

@router.get("/notifications")
async def list_notifications(unread_only: bool = False, limit: int = 50,
                             user: User = Depends(owner),
                             db: AsyncSession = Depends(get_db)):
    limit = min(max(limit, 1), 200)
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.read.is_(False))
    rows = (await db.execute(
        stmt.order_by(Notification.created_at.desc()).limit(limit)
    )).scalars().all()
    return {"notifications": [{
        "id": n.id, "priority": n.priority, "category": n.category,
        "title": n.title, "body": n.body, "ref_type": n.ref_type,
        "ref_id": n.ref_id, "read": n.read, "created_at": n.created_at,
    } for n in rows]}


@router.post("/notifications/{notif_id}/read")
async def mark_read(notif_id: int, user: User = Depends(owner),
                    db: AsyncSession = Depends(get_db)):
    n = await db.get(Notification, notif_id)
    if n and n.user_id == user.id:
        n.read = True
        await db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
async def mark_all_read(user: User = Depends(owner),
                        db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(Notification).where(Notification.user_id == user.id,
                                   Notification.read.is_(False))
    )).scalars().all()
    for n in rows:
        n.read = True
    await db.commit()
    return {"ok": True}


# ---------- Approvals ----------

@router.get("/approvals")
async def list_approvals(user: User = Depends(owner),
                         db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(Approval).where(Approval.user_id == user.id,
                               Approval.status == "PENDING")
        .order_by(Approval.created_at.desc()).limit(200)
    )).scalars().all()
    return {"approvals": [{
        "id": a.id, "kind": a.kind, "title": a.title, "detail": a.detail,
        "payload": a.payload, "created_at": a.created_at,
    } for a in rows]}


class ApprovalAction(BaseModel):
    approve: bool


@router.post("/approvals/{approval_id}/resolve")
async def resolve_approval(approval_id: int, body: ApprovalAction,
                           user: User = Depends(owner),
                           db: AsyncSession = Depends(get_db)):
    a = await db.get(Approval, approval_id)
    if not a or a.user_id != user.id:
        raise HTTPException(404, "Approval not found")
    if a.status != "PENDING":
        raise HTTPException(409, f"approval already {a.status.lower()}")
    a.status = "APPROVED" if body.approve else "REJECTED"
    a.resolved_at = utcnow()
    # If this approval was for a brain record, resolve the record's pending
    # state either way — approve confirms it, reject leaves it REPORTED but
    # no longer pending (otherwise it strands forever with no open approval).
    if a.kind == "brain_confirm" and a.payload:
        rec_id = a.payload.get("record_id")
        try:
            rec_id = int(rec_id)
        except (TypeError, ValueError):
            rec_id = None
        if rec_id:
            from app.models.brain import BrainRecord
            rec = await db.get(BrainRecord, rec_id)
            if rec and rec.user_id == user.id:
                # The approval is pinned to the content hash captured when it
                # was created — if the record changed since, confirming it
                # would bless unreviewed content. Founder must reject and let
                # a fresh approval be raised.
                expected = a.payload.get("content_hash")
                if body.approve and expected:
                    import hashlib
                    actual = hashlib.sha256(
                        rec.content.encode()).hexdigest()[:16]
                    if actual != expected:
                        raise HTTPException(
                            409, "record changed since this approval was "
                                 "requested — reject it and re-request review")
                rec.pending_approval = False
                if body.approve:
                    rec.classification = "CONFIRMED"
                    rec.verified = True
    await db.commit()
    return {"status": a.status}


# ---------- Settings ----------

@router.get("/settings")
async def read_settings(user: User = Depends(owner),
                       db: AsyncSession = Depends(get_db)):
    return {"settings": await all_settings(db)}


class SettingsIn(BaseModel):
    values: dict[str, str]


@router.put("/settings")
async def put_settings(body: SettingsIn, user: User = Depends(owner),
                       db: AsyncSession = Depends(get_db)):
    # Validate every key BEFORE writing anything — set_setting commits per
    # key, so an invalid key mid-dict would otherwise leave a partial update.
    from app.services.settings_svc import _KEY_RE
    for k, v in body.values.items():
        if not _KEY_RE.match(k) or len(str(v)) > 500:
            raise HTTPException(400, f"invalid setting '{k[:40]}'")
    for k, v in body.values.items():
        await set_setting(db, k, str(v))
    return {"settings": await all_settings(db)}


# ---------- Providers / status ----------

@router.get("/providers")
async def providers(user: User = Depends(owner)):
    ollama = OllamaProvider()
    return {
        "providers": [
            {"name": "ollama", "available": await ollama.available(),
             "models": await ollama.list_models(), "type": "local"},
            {"name": "groq", "available": bool(_get_app_settings().groq_api_key),
             "type": "cloud_optional"},
        ],
        "registered": provider_names(),
    }


@router.get("/status")
async def status(user: User = Depends(owner), db: AsyncSession = Depends(get_db)):
    from app.models.agents import AgentInstance
    agents = (await db.execute(select(AgentInstance))).scalars().all()
    active = sum(1 for a in agents if a.status not in ("IDLE", "PAUSED"))
    running_missions = (await db.execute(
        select(func.count(Mission.id)).where(
            Mission.user_id == user.id,
            Mission.status.in_(["PLANNING", "RUNNING", "QUEUED"]))
    )).scalar_one()
    usage = (await db.execute(
        select(func.coalesce(func.sum(UsageRecord.prompt_tokens + UsageRecord.completion_tokens), 0))
        .where(UsageRecord.user_id == user.id)
    )).scalar_one()
    return {
        "agents_total": len(agents), "agents_active": active,
        "missions_active": running_missions, "tokens_used_total": int(usage),
        "ollama_available": await OllamaProvider().available(),
    }


# ---------- Integrations registry ----------

@router.get("/integrations")
async def integrations(user: User = Depends(owner)):
    """Honest status of every external integration. `configured` means a key
    is present in backend env; `available` means reachable/tested."""
    from app.core.config import get_settings
    from app.providers.embeddings import EmbeddingProvider
    s = get_settings()
    ollama = OllamaProvider()
    emb = EmbeddingProvider()
    out = []

    def _add(name, kind, configured, available, detail, required_key=""):
        out.append({"name": name, "kind": kind, "configured": configured,
                    "available": available, "detail": detail,
                    "required_key": required_key})

    _add("ollama", "model_provider", True, await ollama.available(),
         "Local inference — no key required", "")
    _add("groq", "model_provider", bool(s.groq_api_key), bool(s.groq_api_key),
         "Optional cloud LLM — set GROQ_API_KEY in backend/.env", "GROQ_API_KEY")
    _add("tavily", "research", bool(s.tavily_api_key), bool(s.tavily_api_key),
         "Preferred web research — set TAVILY_API_KEY in backend/.env",
         "TAVILY_API_KEY")
    _add("duckduckgo", "research", True, True,
         "Keyless fallback search (lite.duckduckgo.com)", "")
    _add("wikipedia", "research", True, True,
         "Keyless fallback search (Wikipedia opensearch)", "")
    _add("embeddings", "memory", s.embedding_enabled,
         await emb.available() if s.embedding_enabled else False,
         f"Local embeddings via Ollama ({s.embedding_model})", "")
    _add("email_send", "external_action", False, False,
         "Not implemented — all outreach remains founder-reviewed drafts", "")
    _add("whatsapp_send", "external_action", False, False,
         "Not implemented — drafts only", "")
    _add("social_publish", "external_action", False, False,
         "Not implemented — drafts only", "")
    return {"integrations": out}


# ---------- Tool registry ----------

@router.get("/tools")
async def list_tools(user: User = Depends(owner),
                     db: AsyncSession = Depends(get_db)):
    """Registered tools with risk class and which agents may call them."""
    from app.agents.definitions import AGENTS, def_from_instance, get_agent
    from app.models.agents import AgentInstance
    from app.tools.builtin import register_builtin_tools
    from app.tools.registry import registry
    register_builtin_tools()
    tools = [{"name": t.name, "description": t.description,
              "risk": t.risk, "requires_mission": t.requires_mission}
             for t in registry._tools.values()]
    insts = (await db.execute(select(AgentInstance))).scalars().all()
    inst_map = {i.id: i for i in insts}
    agent_access: dict[str, list[str]] = {}
    for a in AGENTS:
        agent_access[a.id] = a.tools
    for i in insts:
        if i.id not in agent_access:
            d = def_from_instance(i)
            agent_access[i.id] = d.tools if d else []
    # Reverse map: tool -> agents permitted.
    tool_agents: dict[str, list[str]] = {t["name"]: [] for t in tools}
    for aid, tlist in agent_access.items():
        for t in tlist:
            if t in tool_agents:
                tool_agents[t].append(aid)
    for t in tools:
        t["agents"] = sorted(tool_agents[t["name"]])
    return {"tools": tools}


# ---------- System diagnostics ----------

@router.get("/system/diagnostics")
async def diagnostics(user: User = Depends(owner),
                      db: AsyncSession = Depends(get_db)):
    import os
    import platform
    import shutil
    import time
    from app.core.config import get_settings
    from app.models.agents import AgentInstance
    s = get_settings()

    db_url = s.database_url
    is_sqlite = "sqlite" in db_url
    db_info = {"type": "sqlite" if is_sqlite else "postgresql",
               "url_masked": db_url.split("///")[-1] if is_sqlite else "***",
               "wal": None, "size_bytes": None, "integrity": None}
    if is_sqlite:
        path = db_url.split("///")[-1]
        if os.path.exists(path):
            db_info["size_bytes"] = os.path.getsize(path)
            try:
                import sqlite3
                # integrity_check scans every page — run off the event loop
                # or a large DB would stall all agents/API for seconds.
                def _pragma_check():
                    con = sqlite3.connect(path)
                    try:
                        return (con.execute("PRAGMA integrity_check").fetchone()[0],
                                con.execute("PRAGMA journal_mode").fetchone()[0])
                    finally:
                        con.close()
                integrity, wal = await asyncio.to_thread(_pragma_check)
                db_info["integrity"] = integrity
                db_info["wal"] = wal
            except Exception as e:
                db_info["integrity"] = f"error: {e}"

    agents = (await db.execute(select(AgentInstance))).scalars().all()
    counts = {}
    for model, name in ((Mission, "missions"), (Task, "tasks"),
                        (BrainRecord, "brain_records"), (Notification, "notifications"),
                        (UsageRecord, "usage_records"), (AgentMessage, "agent_messages")):
        counts[name] = (await db.execute(select(func.count(model.id)))).scalar_one()

    started = getattr(diagnostics, "_started", None)
    if started is None:
        started = time.time()
        diagnostics._started = started

    return {
        "uptime_seconds": int(time.time() - started),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "database": db_info,
        "output_dir": str(__import__("pathlib").Path(s.output_dir).resolve()),
        "disk_free_bytes": shutil.disk_usage(
            os.path.dirname(os.path.abspath(__file__))).free,
        "table_counts": counts,
        "agents": {"total": len(agents),
                   "custom": sum(1 for a in agents if not get_agent_local(a.id))},
        "config": {
            "default_model": s.default_model,
            "embedding_model": s.embedding_model,
            "embedding_enabled": s.embedding_enabled,
            "max_tasks_per_mission": s.max_tasks_per_mission,
            "max_delegation_depth": s.max_delegation_depth,
            "max_parallel_tasks": s.max_parallel_tasks,
            "agent_max_steps": s.agent_max_steps,
            "default_task_timeout_seconds": s.default_task_timeout_seconds,
            "collab_max_per_mission": s.collab_max_per_mission,
        },
    }


def get_agent_local(agent_id: str):
    from app.agents.definitions import get_agent
    return get_agent(agent_id)


# ---------- Backup ----------

def _backup_dir() -> "Path":
    from pathlib import Path
    bdir = Path(__file__).resolve().parents[2] / "backups"
    bdir.mkdir(exist_ok=True)
    return bdir


def _sqlite_backup_file(src_path: str, dest: "Path") -> None:
    """Consistent snapshot via the SQLite online backup API (WAL-safe).
    Runs synchronously — callers must offload via asyncio.to_thread."""
    import sqlite3
    src_con = sqlite3.connect(src_path)
    dst_con = sqlite3.connect(str(dest))
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()


def _rotate_backups(bdir: "Path", keep: int = 20) -> None:
    """Keep the newest `keep` snapshots; only our own naming pattern is ever
    touched, and only after a fresh backup exists."""
    try:
        snaps = sorted(bdir.glob("agworkforce-*.db"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        for old in snaps[keep:]:
            old.unlink()
    except Exception:
        pass  # rotation failure must not fail the backup itself


@router.post("/system/backup")
async def backup_db(user: User = Depends(owner)):
    """Snapshot the SQLite database into backend/backups/."""
    import asyncio
    import os
    from datetime import datetime, timezone
    from app.core.config import get_settings
    s = get_settings()
    if "sqlite" not in s.database_url:
        raise HTTPException(400, "backup is only implemented for SQLite")
    src = s.database_url.split("///")[-1]
    if not os.path.exists(src):
        raise HTTPException(404, "database file not found")
    bdir = _backup_dir()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    dest = bdir / f"agworkforce-{stamp}.db"
    await asyncio.to_thread(_sqlite_backup_file, src, dest)
    _rotate_backups(bdir)
    return {"backup": dest.name, "bytes": dest.stat().st_size}


@router.get("/system/backups")
async def list_backups(user: User = Depends(owner)):
    """List restorable database snapshots (newest first)."""
    import os
    from datetime import datetime, timezone
    from app.core.config import get_settings as _app_settings
    bdir = _backup_dir()
    out = []
    for p in sorted(bdir.glob("agworkforce-*.db"),
                    key=lambda x: x.stat().st_mtime, reverse=True):
        st = p.stat()
        out.append({
            "name": p.name, "bytes": st.st_size,
            "created_at": datetime.fromtimestamp(
                st.st_mtime, tz=timezone.utc).isoformat(),
        })
    return {"backups": out, "live_db": os.path.basename(
        _app_settings().database_url.split("///")[-1])}


class RestoreIn(BaseModel):
    backup: str
    confirm: str = ""


@router.post("/system/restore")
async def restore_db(body: RestoreIn, user: User = Depends(owner),
                     db: AsyncSession = Depends(get_db)):
    """Restore the live database from a snapshot in backend/backups/.

    Safety sequence: explicit confirmation → backup-file integrity check →
    fresh pre-restore snapshot of the CURRENT database → restore via the
    SQLite online backup API → post-restore integrity check. If anything
    fails before the restore write, the live database is untouched; the
    pre-restore snapshot allows manual recovery. A backend restart is
    recommended afterwards (in-memory scheduler state may be stale)."""
    import asyncio
    import os
    import sqlite3
    from datetime import datetime, timezone
    from app.core.config import get_settings
    s = get_settings()
    if "sqlite" not in s.database_url:
        raise HTTPException(400, "restore is only implemented for SQLite")
    live = s.database_url.split("///")[-1]
    if not os.path.exists(live):
        raise HTTPException(404, "live database file not found")
    name = os.path.basename(body.backup or "")
    if not name.startswith("agworkforce-") or not name.endswith(".db"):
        raise HTTPException(400, "invalid backup name")
    src_path = _backup_dir() / name
    if not src_path.is_file():
        raise HTTPException(404, "backup not found")
    if body.confirm != name:
        raise HTTPException(400, "confirmation required: set confirm to the backup filename")

    # Refuse to swap the DB under live schedulers: in-memory mission/task
    # state would act on restored rows. Restore requires quiescence.
    from sqlalchemy import func as _func
    active = (await db.execute(
        select(_func.count(Mission.id)).where(
            Mission.status.in_(["QUEUED", "PLANNING", "RUNNING"]))
    )).scalar_one()
    if active:
        raise HTTPException(
            409, f"{active} mission(s) still active — cancel or wait for "
                 "them to finish before restoring")

    def _check_integrity(path: str) -> str:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return con.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            con.close()

    # 1. Validate the snapshot before touching anything live.
    integrity = await asyncio.to_thread(_check_integrity, str(src_path))
    if integrity != "ok":
        raise HTTPException(400, f"backup failed integrity check: {integrity}")

    # 2. Pre-restore snapshot of the CURRENT database.
    bdir = _backup_dir()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    pre = bdir / f"agworkforce-prerestore-{stamp}.db"
    await asyncio.to_thread(_sqlite_backup_file, live, pre)

    # 3. Restore: backup API writes INTO the live db file with proper
    #    locking — safe while the app runs (WAL).
    def _restore() -> None:
        src_con = sqlite3.connect(str(src_path))
        dst_con = sqlite3.connect(live)
        try:
            src_con.backup(dst_con)
        finally:
            dst_con.close()
            src_con.close()

    try:
        await asyncio.to_thread(_restore)
    except Exception as e:
        # Live db may be partially overwritten — the pre-restore snapshot is
        # the recovery path; surface it explicitly.
        raise HTTPException(500,
            f"restore failed mid-write: {e}. Pre-restore snapshot: {pre.name}")

    # 4. Post-restore verification.
    post = await asyncio.to_thread(_check_integrity, live)
    _rotate_backups(bdir)
    return {
        "restored_from": name,
        "pre_restore_backup": pre.name,
        "integrity": post,
        "restart_recommended": True,
        "note": ("Database restored. Restart the backend to clear in-memory "
                 "scheduler state. Output files on disk are NOT affected by "
                 "restore."),
    }


# ---------- SSE stream ----------

@router.get("/stream")
async def stream(request: Request,
                 user: User = Depends(owner)):
    # NOTE: no get_db dependency here — it would hold a SQLite session open
    # for the entire lifetime of the SSE connection.
    async def gen() -> AsyncIterator[str]:
        import asyncio
        # Initial snapshot.
        yield f"data: {json.dumps({'event': 'connected'})}\n\n"
        it = bus.subscribe()
        try:
            while True:
                try:
                    payload = await asyncio.wait_for(it.__anext__(), timeout=25)
                except asyncio.TimeoutError:
                    # Heartbeat keeps proxies alive and detects silent clients.
                    if await request.is_disconnected():
                        break
                    yield ": keepalive\n\n"
                    continue
                if await request.is_disconnected():
                    break
                yield f"data: {payload}\n\n"
        finally:
            await it.aclose()

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


# ---------- Ops: readiness, usage & cost, jobs ----------

@router.get("/ready")
async def ready(db: AsyncSession = Depends(get_db)):
    """Readiness probe — 200 only when the DB answers. Used by orchestrators
    and uptime checks; /api/health stays a cheap liveness ping."""
    try:
        await db.execute(select(func.count(UsageRecord.id)).limit(1))
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"database not ready: {e}")
    return {"status": "ready"}


@router.get("/system/usage")
async def usage_report(user: User = Depends(owner),
                       db: AsyncSession = Depends(get_db)):
    """AI usage + cost accounting. Costs are UNKNOWN unless a provider's
    pricing is configured — we never invent a zero."""
    from app.jobs import service as job_svc
    from app.jobs import handlers as job_handlers
    from app.models.jobs import Job
    s = _get_app_settings()

    by_provider = (await db.execute(
        select(UsageRecord.provider, UsageRecord.model,
               func.count(UsageRecord.id),
               func.coalesce(func.sum(UsageRecord.prompt_tokens), 0),
               func.coalesce(func.sum(UsageRecord.completion_tokens), 0))
        .where(UsageRecord.user_id == user.id)
        .group_by(UsageRecord.provider, UsageRecord.model)
    )).all()

    job_counts = dict((await db.execute(
        select(Job.status, func.count(Job.id)).group_by(Job.status)
    )).all())

    warnings = []
    if s.zero_budget_mode:
        warnings.append("ZERO_BUDGET_MODE active — metered providers blocked")
    if not s.zero_budget_mode and (s.groq_api_key or s.tavily_api_key):
        warnings.append("Paid provider keys configured and ZERO_BUDGET_MODE is off — usage may incur cost")

    providers = {}
    for name in provider_names():
        try:
            from app.providers.registry import get_provider, is_metered
            p = get_provider(name)
            providers[name] = {
                "available": await p.available(),
                "metered": is_metered(name),
                "blocked_by_zero_budget": bool(s.zero_budget_mode and is_metered(name)),
            }
        except Exception as e:
            providers[name] = {"available": False, "error": str(e)}

    return {
        "zero_budget_mode": s.zero_budget_mode,
        "app_env": s.app_env,
        "auth_enabled": s.auth_enabled,
        "ai_requests": int(sum(r[2] for r in by_provider)),
        "by_provider_model": [
            {"provider": r[0] or "unknown", "model": r[1] or "unknown",
             "requests": int(r[2]), "prompt_tokens": int(r[3]),
             "completion_tokens": int(r[4]),
             "cost_estimate": "UNKNOWN"}
            for r in by_provider
        ],
        "jobs": {**{k: int(v) for k, v in job_counts.items()},
                 "handlers": job_handlers.registered()},
        "providers": providers,
        # Reuse the probe already done in the provider loop — a second
        # Ollama availability call would double the endpoint's worst-case
        # latency when Ollama is down.
        "ollama_reachable": providers.get("ollama", {}).get("available", False),
        "warnings": warnings,
    }


@router.get("/system/jobs")
async def list_jobs(status: str = "", limit: int = 50,
                    user: User = Depends(owner),
                    db: AsyncSession = Depends(get_db)):
    from app.models.jobs import Job
    q = select(Job).order_by(Job.id.desc()).limit(max(1, min(limit, 200)))
    if status:
        q = q.where(Job.status == status.upper())
    rows = (await db.execute(q)).scalars().all()
    return {"jobs": [
        {"id": j.id, "type": j.type, "status": j.status, "attempts": j.attempts,
         "max_attempts": j.max_attempts, "priority": j.priority,
         "run_at": j.run_at, "lease_owner": j.lease_owner,
         "error": j.error[:300], "created_at": j.created_at,
         "finished_at": j.finished_at}
        for j in rows
    ]}


@router.post("/system/jobs")
async def enqueue_job(body: dict, user: User = Depends(owner),
                      db: AsyncSession = Depends(get_db)):
    """Founder-facing enqueue — used for ops jobs like briefing.check."""
    from app.jobs import service as job_svc
    from app.jobs import handlers as job_handlers
    type_ = str(body.get("type", ""))
    if type_ not in job_handlers.registered():
        raise HTTPException(400, f"unknown job type '{type_}'; "
                                 f"available: {job_handlers.registered()}")
    payload = body.get("payload") or {}
    if not isinstance(payload, dict):
        raise HTTPException(422, "payload must be an object")
    try:
        priority = int(body.get("priority", 100))
        max_attempts = int(body.get("max_attempts", 5))
    except (TypeError, ValueError):
        raise HTTPException(422, "priority and max_attempts must be integers")
    if max_attempts < 1:
        raise HTTPException(422, "max_attempts must be >= 1")
    job = await job_svc.enqueue(
        db, type_, payload,
        idempotency_key=str(body.get("idempotency_key", "")),
        priority=priority, max_attempts=max_attempts)
    return {"id": job.id, "status": job.status}


# ---------- Auth (hosted mode only) ----------

class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/auth/login")
async def login(body: LoginIn, db: AsyncSession = Depends(get_db)):
    """Founder login — only functional when AUTH_ENABLED=true and the user
    row has a real password_hash. Returns a signed session token."""
    from app.core.auth import create_session_token, verify_password
    from app.core.config import get_settings
    s = get_settings()
    if not s.auth_enabled:
        raise HTTPException(404, "auth not enabled")
    user = (await db.execute(
        select(User).where(User.username == body.username)
    )).scalars().first()
    if not user or not verify_password(body.password, user.password_hash or ""):
        raise HTTPException(401, "invalid credentials")
    return {"token": create_session_token(user.id), "username": user.username}
