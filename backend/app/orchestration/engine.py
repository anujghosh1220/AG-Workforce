"""Mission engine: creates missions, plans via Executive Agent, schedules tasks
respecting dependencies/budgets/depth, consolidates results, reports."""
import asyncio
import hashlib
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.definitions import AGENTS, get_agent, resolve_def
from app.agents.runtime import cancel_mission, run_task
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.events import bus
from app.models.agents import AgentInstance, AgentMessage
from app.models.missions import Mission, Task, utcnow
from app.models.system import Approval, AuditLog, Notification
from app.orchestration.planner import plan_mission
from app.orchestration.state import is_cancelled as _state_cancelled
from app.orchestration.state import request_cancel as _request_cancel

_running_missions: set[int] = set()
# Missions whose retry-resume is in flight (prevents duplicate schedulers).
_resuming_missions: set[int] = set()
_sched_locks: dict[int, asyncio.Lock] = {}


def _sched_lock(mission_id: int) -> asyncio.Lock:
    return _sched_locks.setdefault(mission_id, asyncio.Lock())


def _audit(db, user_id, actor, action, entity_type="", entity_id="", detail=""):
    db.add(AuditLog(user_id=user_id, actor=actor, action=action,
                    entity_type=entity_type, entity_id=str(entity_id), detail=detail[:500]))


async def _notify(db, user_id, priority, category, title, body="",
                  ref_type="", ref_id=""):
    db.add(Notification(user_id=user_id, priority=priority, category=category,
                        title=title[:300], body=body, ref_type=ref_type,
                        ref_id=str(ref_id)))
    bus.publish("notification", {"title": title, "priority": priority,
                                 "category": category})


async def recover_interrupted_work(db: AsyncSession) -> int:
    """Startup recovery: the scheduler is in-process, so anything still
    QUEUED/PLANNING/RUNNING from a previous run is dead — fail those missions
    honestly, cancel their live tasks, and reset agents stuck mid-execution.
    Returns the number of missions interrupted."""
    from app.models.agents import AgentInstance
    stale = (await db.execute(
        select(Mission).where(Mission.status.in_(
            ["QUEUED", "PLANNING", "RUNNING"])))).scalars().all()
    for m in stale:
        m.status = "FAILED"
        m.result_summary = (m.result_summary or "") + \
            "\n\n_[mission interrupted by backend restart]_"
        m.completed_at = utcnow()
        tasks = (await db.execute(
            select(Task).where(Task.mission_id == m.id,
                               Task.status.in_(["QUEUED", "WAITING", "RUNNING"]))
        )).scalars().all()
        for t in tasks:
            t.status = "CANCELLED"
            t.finished_at = t.finished_at or utcnow()
    stuck = (await db.execute(
        select(AgentInstance).where(
            AgentInstance.status.notin_(["IDLE", "PAUSED"])))).scalars().all()
    for a in stuck:
        a.status = "IDLE" if a.enabled else "PAUSED"
        a.current_task_id = None
    if stale or stuck:
        await db.commit()
    return len(stale)


async def ensure_agent_instances(db: AsyncSession) -> None:
    """Upsert AgentInstance rows from static definitions."""
    for d in AGENTS:
        inst = await db.get(AgentInstance, d.id)
        if not inst:
            db.add(AgentInstance(
                id=d.id, name=d.name, division=d.division, role=d.role,
                status="IDLE", enabled=True,
            ))
        else:
            inst.name, inst.division, inst.role = d.name, d.division, d.role
    await db.commit()


async def create_mission(db: AsyncSession, user_id: int, instruction: str,
                         preset_plan: dict | None = None) -> Mission:
    mission = Mission(user_id=user_id, title=instruction[:80],
                      instruction=instruction, status="QUEUED")
    db.add(mission)
    await db.flush()
    _audit(db, user_id, "founder", "mission.create", "mission", mission.id,
           instruction[:300])
    if preset_plan:
        mission.plan = preset_plan
    await db.commit()
    bus.publish("mission_update", {"mission_id": mission.id, "status": "QUEUED"})
    asyncio.create_task(run_mission(mission.id))
    return mission


async def submit_task(
    db: AsyncSession,
    *,
    mission: Mission,
    agent_id: str,
    title: str,
    description: str,
    parent_task_id: int | None = None,
    depth: int = 0,
    created_by_agent: str = "executive",
) -> Task | None:
    """Validate and create a task. Returns None if rejected by limits."""
    s = get_settings()

    # Closed missions accept no new work — covers agent create_task calls
    # from orphaned workers after cancel/timeout/finalization. The mission
    # object may be stale (cancel committed by another session while this
    # one planned) — refresh the status column before trusting it.
    try:
        await db.refresh(mission, attribute_names=["status"])
    except Exception:
        pass
    if mission.status in ("CANCELLED", "FAILED", "COMPLETED"):
        return None

    # Delegation depth is computed server-side from the parent task — a
    # model-supplied `depth` argument must never lower it.
    if parent_task_id:
        parent = await db.get(Task, parent_task_id)
        depth = (parent.depth + 1) if parent else 1
    else:
        depth = 0

    if depth > s.max_delegation_depth:
        return None

    # Agent must exist and be enabled.
    inst = await db.get(AgentInstance, agent_id)
    if not inst or not inst.enabled:
        return None

    # Delegation allow-list: the creating agent may only delegate to permitted
    # agents. The executive is the orchestrator — it may task any enabled
    # agent (its static allow-list predates custom agents 16+).
    creator_def = await resolve_def(created_by_agent, db)
    if (creator_def is not None
            and created_by_agent not in ("founder", "executive")
            and (agent_id == created_by_agent
                 or agent_id not in creator_def.can_delegate_to)):
        return None

    # Task count budget.
    count = (await db.execute(
        select(func.count(Task.id)).where(Task.mission_id == mission.id)
    )).scalar_one()
    if count >= s.max_tasks_per_mission:
        return None

    # Duplicate detection: same agent + same description hash within mission.
    input_hash = hashlib.sha256(
        f"{agent_id}|{title}|{description}".encode()
    ).hexdigest()[:32]
    dup = (await db.execute(
        select(Task.id).where(
            Task.mission_id == mission.id,
            Task.agent_id == agent_id,
            Task.input_hash == input_hash,
        )
    )).scalar_one_or_none()
    if dup:
        # Flag the duplicate so callers can distinguish "existing task"
        # from a freshly created one — the plan loop must not overwrite its
        # depends_on or alias it into the index map incorrectly.
        existing = await db.get(Task, dup)
        existing._plan_dup = True
        return existing

    task = Task(
        mission_id=mission.id, agent_id=agent_id, title=title[:300],
        description=description, depth=depth, parent_task_id=parent_task_id,
        input_hash=input_hash, depends_on=[],
    )
    db.add(task)
    await db.flush()
    bus.publish("task_update", {"task_id": task.id, "mission_id": mission.id,
                                "agent_id": agent_id, "status": "QUEUED",
                                "title": title})
    return task


async def run_mission(mission_id: int) -> None:
    if mission_id in _running_missions:
        return
    _running_missions.add(mission_id)
    try:
        await _run_mission_inner(mission_id)
    except Exception as e:
        # Safety net: an exception outside the guarded sections (e.g. a DB
        # lock during PLANNING) must not leave the mission stranded in
        # QUEUED/PLANNING/RUNNING forever.
        print(f"[engine] mission {mission_id} crashed outside scheduler: {e}")
        try:
            async with SessionLocal() as db2:
                m2 = await db2.get(Mission, mission_id)
                if m2 and m2.status in ("QUEUED", "PLANNING", "RUNNING"):
                    m2.status = "FAILED"
                    m2.result_summary = (m2.result_summary or "") + \
                        f"\n\n_[mission failed: engine error: {str(e)[:200]}]_"
                    m2.completed_at = utcnow()
                    await db2.commit()
                    bus.publish("mission_update",
                                {"mission_id": mission_id, "status": "FAILED"})
        except Exception as e2:
            print(f"[engine] failed to mark mission {mission_id} FAILED: {e2}")
    finally:
        _running_missions.discard(mission_id)


async def _run_mission_inner(mission_id: int) -> None:
    async with SessionLocal() as db:
        mission = await db.get(Mission, mission_id)
        if not mission:
            return
        # A cancel that landed before the scheduler started must not be
        # overwritten back to PLANNING/RUNNING.
        if mission.status == "CANCELLED" or _state_cancelled(mission_id):
            return
        user_id = mission.user_id

        # --- Planning phase ---
        mission.status = "PLANNING"
        mission.updated_at = utcnow()
        await db.commit()
        bus.publish("mission_update", {"mission_id": mission_id, "status": "PLANNING"})

        try:
            if mission.plan and mission.plan.get("tasks"):
                plan = mission.plan  # preset plan (e.g. direct agent assignment)
            else:
                plan = await plan_mission(
                    mission.instruction, db=db, user_id=user_id,
                    mission_id=mission_id)
        except Exception as e:
            plan = {"title": mission.instruction[:80], "tasks": [{
                "agent_id": "executive", "title": "Handle founder instruction",
                "description": mission.instruction, "depends_on": []}]}
            await _notify(db, user_id, "normal", "system",
                          "Planner fallback used", str(e)[:200],
                          "mission", mission_id)

        mission.title = plan.get("title", mission.title)[:300]
        mission.plan = plan
        await db.commit()

        # --- Create planned tasks ---
        # Any failure here must not strand the mission in PLANNING.
        try:
            idx_to_id: dict[int, int] = {}
            rejected: set[int] = set()
            for i, t in enumerate(plan.get("tasks", [])):
                raw_deps = t.get("depends_on") or []
                if not isinstance(raw_deps, list):
                    raw_deps = []
                deps_idx = [d for d in raw_deps
                            if isinstance(d, int) and not isinstance(d, bool)]
                task = await submit_task(
                    db, mission=mission, agent_id=t.get("agent_id", ""),
                    title=t.get("title", f"Task {i+1}"),
                    description=t.get("description", ""),
                    depth=0, created_by_agent="founder",
                )
                if task is None:
                    rejected.add(i)
                    continue
                if getattr(task, "_plan_dup", False):
                    # Plan contained an identical earlier entry — keep the
                    # original task (and its dependencies) untouched; later
                    # depends_on indices still resolve to the same task.
                    idx_to_id[i] = task.id
                    continue
                dep_ids = []
                bad_dep = False
                for d in deps_idx:
                    if d in idx_to_id:
                        dep_ids.append(idx_to_id[d])
                    else:
                        # Dependency on a rejected, invalid or forward task —
                        # running without it would fabricate ordering, so the
                        # task fails honestly instead.
                        bad_dep = True
                task.depends_on = dep_ids
                if bad_dep:
                    task.status = "FAILED"
                    task.error = "dependency unavailable"
                    task.finished_at = utcnow()
                idx_to_id[i] = task.id
            await db.commit()
        except Exception as e:
            print(f"[engine] mission {mission_id} task creation failed: {e}")
            # Roll back any partially-created tasks, then fail cleanly —
            # a half-built DAG must not run.
            await db.rollback()
            try:
                m2 = await db.get(Mission, mission_id)
                if m2 and m2.status not in ("CANCELLED", "COMPLETED", "FAILED"):
                    m2.status = "FAILED"
                    m2.result_summary = ("Mission planning failed while "
                                         "creating tasks.")
                    m2.completed_at = utcnow()
                    await db.commit()
                    bus.publish("mission_update",
                                {"mission_id": mission_id, "status": "FAILED"})
            except Exception as e2:
                print(f"[engine] failed to mark mission {mission_id} FAILED: {e2}")
            return

        # Cancel may have landed during planning/task creation — the tasks
        # just created must not survive as QUEUED under a CANCELLED mission.
        if _state_cancelled(mission_id):
            mission.status = "CANCELLED"
            orphans = (await db.execute(
                select(Task).where(
                    Task.mission_id == mission_id,
                    Task.status.in_(["QUEUED", "WAITING", "RUNNING"]))
            )).scalars().all()
            for t in orphans:
                t.status = "CANCELLED"
                t.finished_at = t.finished_at or utcnow()
            await db.commit()
            return

        mission.status = "RUNNING"
        mission.updated_at = utcnow()
        await db.commit()
        bus.publish("mission_update", {"mission_id": mission_id, "status": "RUNNING"})

    # A plan that produced zero executable tasks (e.g. every agent disabled)
    # is a failure, not an empty success.
    if not idx_to_id:
        async with SessionLocal() as db2:
            m2 = await db2.get(Mission, mission_id)
            if m2 and m2.status not in ("CANCELLED",):
                m2.status = "FAILED"
                m2.result_summary = ("The planner could not create any "
                                     "executable tasks — check agent "
                                     "availability and permissions.")
                m2.completed_at = utcnow()
                await db2.commit()
                bus.publish("mission_update",
                            {"mission_id": mission_id, "status": "FAILED"})
        return

    # --- Scheduling loop: run ready tasks sequentially (local-model friendly) ---
    try:
        # Hold the per-mission scheduler lock so a concurrent retry-resume
        # can never run a second scheduler over the same tasks.
        async with _sched_lock(mission_id):
            await _schedule_mission(mission_id)
            # --- Consolidation / reporting ---
            await _finalize_mission(mission_id)
    except Exception as e:
        # Never leave a mission stranded in RUNNING because the scheduler died.
        print(f"[engine] mission {mission_id} scheduler crashed: {e}")
        try:
            async with SessionLocal() as db2:
                m2 = await db2.get(Mission, mission_id)
                if m2 and m2.status not in ("CANCELLED", "COMPLETED"):
                    m2.status = "FAILED"
                    m2.result_summary = (m2.result_summary or "") + \
                        f"\n\n_[mission failed: scheduler error: {str(e)[:200]}]_"
                    m2.completed_at = utcnow()
                    await _notify(db2, m2.user_id, "high", "mission",
                                  f"Mission failed: {m2.title[:80]}",
                                  str(e)[:300], "mission", mission_id)
                    await db2.commit()
                    bus.publish("mission_update",
                                {"mission_id": mission_id, "status": "FAILED"})
        except Exception as e2:
            print(f"[engine] failed to mark mission {mission_id} FAILED: {e2}")


async def _schedule_mission(mission_id: int) -> None:
    s = get_settings()
    while True:
        async with SessionLocal() as db:
            mission = await db.get(Mission, mission_id)
            if not mission or mission.status in ("CANCELLED", "FAILED"):
                return
            tasks = (await db.execute(
                select(Task).where(Task.mission_id == mission_id)
            )).scalars().all()

            # Reap tasks stuck RUNNING past their deadline (e.g. a guarded
            # timeout whose FAILED-write lost a lock race).
            from datetime import datetime, timezone
            reap_limit = s.default_task_timeout_seconds + 120
            now = datetime.now(timezone.utc)
            reaped = False
            for t in tasks:
                if t.status == "RUNNING" and t.started_at:
                    try:
                        st = datetime.fromisoformat(t.started_at)
                        if st.tzinfo is None:
                            st = st.replace(tzinfo=timezone.utc)
                        if (now - st).total_seconds() > reap_limit:
                            t.status = "FAILED"
                            t.error = "stale running task reaped"
                            t.finished_at = utcnow()
                            reaped = True
                    except Exception:
                        pass
            if reaped:
                await db.commit()
                tasks = (await db.execute(
                    select(Task).where(Task.mission_id == mission_id)
                )).scalars().all()

            statuses = {t.status for t in tasks}
            if statuses <= {"COMPLETED", "FAILED", "CANCELLED"}:
                return
            if _cancelled(mission_id):
                mission.status = "CANCELLED"
                for t in tasks:
                    if t.status in ("QUEUED", "RUNNING", "WAITING"):
                        t.status = "CANCELLED"
                        t.finished_at = utcnow()
                await db.commit()
                return

            # Mission token budget: stop dispatching new work once the mission
            # has consumed its inference allowance. In-flight tasks finish;
            # remaining queued work is failed honestly, not silently dropped.
            total_tokens = sum(int(t.tokens_used or 0) for t in tasks)
            if total_tokens >= s.mission_token_budget:
                for t in tasks:
                    if t.status in ("QUEUED", "WAITING"):
                        t.status = "FAILED"
                        t.error = ("mission token budget exhausted "
                                   f"({total_tokens}/{s.mission_token_budget})")
                        t.finished_at = utcnow()
                await db.commit()
                bus.publish("mission_update", {"mission_id": mission_id,
                                               "status": "BUDGET_EXCEEDED"})
                await asyncio.sleep(2)
                continue

            # Global pause switch.
            from app.services.settings_svc import get_setting
            if (await get_setting(db, "agent_pause_all")).lower() == "true":
                await asyncio.sleep(5)
                continue

            # Ready = QUEUED/WAITING whose deps are all COMPLETED.
            done_ids = {t.id for t in tasks if t.status == "COMPLETED"}
            ready = [
                t for t in tasks
                if t.status in ("QUEUED", "WAITING")
                and all(d in done_ids for d in (t.depends_on or []))
            ]

            # --- Collaboration mail wakeups ---
            # An agent with unread collaboration mail and no live task gets a
            # bounded "respond to mail" task so discussions actually close.
            # All content is still produced by the real agent runtime.
            from app.comms.service import CollabService
            from app.models.agents import AgentMessage as _AM
            mail_rows = (await db.execute(
                select(_AM.to_agent).where(
                    _AM.mission_id == mission_id,
                    _AM.msg_type != "",
                    _AM.status.in_(["pending", "delivered"]),
                ).distinct()
            )).scalars().all()
            live_agents = {t.agent_id for t in tasks
                           if t.status in ("QUEUED", "RUNNING", "WAITING")}
            for aid in mail_rows:
                if aid in live_agents or aid in ("founder", "system"):
                    continue
                if get_agent(aid) is None and await db.get(AgentInstance, aid) is None:
                    continue
                # Bound auto-response tasks per agent per mission.
                prior = (await db.execute(
                    select(func.count(Task.id)).where(
                        Task.mission_id == mission_id,
                        Task.agent_id == aid,
                        Task.title.like("[collab]%"),
                    ))).scalar_one()
                if prior >= 3:
                    continue
                n_mail = (await db.execute(
                    select(func.count(_AM.id)).where(
                        _AM.mission_id == mission_id,
                        _AM.to_agent == aid,
                        _AM.msg_type != "",
                        _AM.status.in_(["pending", "delivered"]),
                    ))).scalar_one()
                resp = await submit_task(
                    db, mission=mission, agent_id=aid,
                    title=f"[collab] Respond to {n_mail} message(s)",
                    description=(
                        "You have unread collaboration messages in this mission. "
                        "Call read_inbox, then for each message respond with "
                        "send_agent_message using the correct msg_type and "
                        "parent_id (ANSWER, EVIDENCE_RESPONSE, AGREEMENT, "
                        "DISAGREEMENT, or a follow-up QUESTION/CHALLENGE). If "
                        "new evidence changes your conclusion, say so honestly "
                        "and update the Brain if needed. When done, call "
                        "submit_result summarizing what you replied."),
                    depth=1, created_by_agent="system",
                )
                if resp:
                    live_agents.add(aid)
            # Also pick up agent-delegated children (depth>0) whose parents finished.
            if not ready:
                # Everything else is RUNNING (shouldn't happen—sequential) or blocked.
                blocked = [t for t in tasks if t.status == "QUEUED" and t.depends_on
                           and not all(d in done_ids for d in t.depends_on)]
                if blocked and not any(t.status == "RUNNING" for t in tasks):
                    # Deps failed -> mark blocked tasks failed.
                    for t in blocked:
                        t.status = "FAILED"
                        t.error = "dependency failed"
                        t.finished_at = utcnow()
                    await db.commit()
                    continue
                if not any(t.status == "RUNNING" for t in tasks):
                    return
                await asyncio.sleep(1)
                continue

            # Bounded parallelism: up to max_parallel_tasks ready tasks run
            # concurrently so agents can exchange messages mid-execution.
            # Dependencies are still strictly enforced via `ready`.
            batch = ready[: max(1, s.max_parallel_tasks)]
            batch_ids = []
            for t in batch:
                t.status = "RUNNING"
                batch_ids.append(t.id)
            await db.commit()

        # Run outside the session; runtime manages its own session. A failure
        # in one guarded task must not kill the whole scheduler loop.
        results = await asyncio.gather(
            *[_run_task_guarded(tid) for tid in batch_ids],
            return_exceptions=True)
        for r in results:
            if isinstance(r, Exception):
                print(f"[scheduler] guarded task error: {r}")


async def _run_task_guarded(task_id: int) -> None:
    """Run one task with a hard deadline. asyncio.wait (not wait_for) is used
    deliberately: if the task ignores cancellation (e.g. stuck in a DB call),
    the scheduler must still move on — the orphan is marked FAILED here and
    any late write is guarded in run_task."""
    s = get_settings()
    # Matches the shared per-task deadline budget in runtime._execute_task_loop.
    limit = s.default_task_timeout_seconds * 2 + 60
    t = asyncio.create_task(run_task(task_id))
    done, pending = await asyncio.wait({t}, timeout=limit)
    if pending:
        for p in pending:
            p.cancel()
        try:
            async with SessionLocal() as db:
                row = await db.get(Task, task_id)
                if row and row.status == "RUNNING":
                    row.status = "FAILED"
                    row.error = "task timed out"
                    row.finished_at = utcnow()
                    await db.commit()
        except Exception as e:
            # The orphan may still hold a DB lock — never let this kill the
            # scheduler; the stale-task reaper / next loop handles it.
            print(f"[scheduler] failed to mark task {task_id} FAILED: {e}")
        bus.publish("task_update", {"task_id": task_id, "status": "FAILED",
                                    "error": "task timed out"})
        return
    try:
        exc = t.exception() if not t.cancelled() else None
    except Exception:
        exc = None
    if exc:
        try:
            async with SessionLocal() as db:
                row = await db.get(Task, task_id)
                if row and row.status == "RUNNING":
                    row.status = "FAILED"
                    row.error = f"scheduler error: {exc}"[:500]
                    row.finished_at = utcnow()
                    await db.commit()
        except Exception as e:
            print(f"[scheduler] failed to mark task {task_id} FAILED: {e}")


def _cancelled(mission_id: int) -> bool:
    return _state_cancelled(mission_id)


async def cancel_mission_request(mission_id: int, user_id: int) -> bool:
    from fastapi import HTTPException
    async with SessionLocal() as db:
        mission = await db.get(Mission, mission_id)
        if not mission or mission.user_id != user_id:
            return False
        if mission.status in ("COMPLETED", "FAILED", "CANCELLED"):
            raise HTTPException(409, f"mission already {mission.status.lower()}")
        mission.status = "CANCELLED"
        tasks = (await db.execute(
            select(Task).where(Task.mission_id == mission_id)
        )).scalars().all()
        for t in tasks:
            if t.status in ("QUEUED", "WAITING", "RUNNING"):
                t.status = "CANCELLED"
                t.finished_at = utcnow()
        _audit(db, user_id, "founder", "mission.cancel", "mission", mission_id)
        await db.commit()
    _request_cancel(mission_id)
    cancel_mission(mission_id)
    bus.publish("mission_update", {"mission_id": mission_id, "status": "CANCELLED"})
    return True


async def _finalize_mission(mission_id: int) -> None:
    async with SessionLocal() as db:
        mission = await db.get(Mission, mission_id)
        # Terminal missions must not be rewritten — e.g. a FAILED mission
        # reached via a crashed scheduler must stay FAILED, and an already
        # finalized COMPLETED mission must not get a second report.
        if not mission or mission.status in ("CANCELLED", "FAILED", "COMPLETED"):
            _sched_locks.pop(mission_id, None)
            from app.orchestration.state import clear_cancel
            clear_cancel(mission_id)
            return
        user_id = mission.user_id
        tasks = (await db.execute(
            select(Task).where(Task.mission_id == mission_id)
            .order_by(Task.id)
        )).scalars().all()

        completed = [t for t in tasks if t.status == "COMPLETED"]
        failed = [t for t in tasks if t.status == "FAILED"]

        # If the executive consolidation task exists and completed, use its result.
        summary = ""
        exec_task = next((t for t in completed if t.agent_id == "executive"), None)
        if exec_task and exec_task.result:
            summary = exec_task.result
        else:
            parts = [f"## Mission: {mission.title}\n"]
            for t in completed:
                parts.append(f"### {t.agent_id}: {t.title}\n{(t.result or '')[:1500]}\n")
            if failed:
                parts.append("### Failed tasks\n" + "\n".join(
                    f"- {t.agent_id}: {t.title} — {t.error[:200]}" for t in failed))
            summary = "\n".join(parts)

        # --- Collaboration outcomes: threads, conflicts, unresolved questions ---
        from app.comms.service import CollabService
        collab = CollabService(db)
        threads = await collab.mission_threads(mission_id)
        collab_msgs = await collab.mission_messages(mission_id, collab_only=True)
        collab_section = ""
        if threads:
            collab_section = "\n\n## Collaboration outcomes\n"
            collab_section += f"- Messages exchanged: {len(collab_msgs)} across {len(threads)} thread(s)\n"
            open_threads = [t for t in threads if t.status == "open"]
            resolved_threads = [t for t in threads if t.status == "resolved"]
            collab_section += f"- Resolved threads: {len(resolved_threads)} | Open threads: {len(open_threads)}\n"
            for t in threads:
                collab_section += (f"- Thread #{t.thread_id} ({', '.join(t.participants)}): "
                                   f"{t.message_count} msgs, status={t.status}"
                                   + (" [CONFLICT]" if t.has_conflict else "") + "\n")
            unanswered = await collab.unanswered_questions(mission_id)
            if unanswered:
                collab_section += "- Unresolved questions:\n" + "\n".join(
                    f"  - {m.from_agent} → {m.to_agent}: {m.subject or m.body[:120]}"
                    for m in unanswered[:10])

        mission.result_summary = (summary + collab_section)[:20000]
        # A mission where nothing succeeded is a failure, not a completion.
        mission.status = "FAILED" if failed and not completed else "COMPLETED"
        mission.completed_at = utcnow()
        mission.updated_at = utcnow()
        # Commit the terminal state BEFORE Brain writes: brain.write() runs
        # embedding HTTP calls, and an uncommitted mission UPDATE would hold
        # the SQLite write lock across them, stalling parallel tasks.
        await db.commit()

        # Store final report in Brain.
        from app.brain.service import BrainService
        brain = BrainService(db)
        await brain.write(
            user_id=user_id, kind="report", subject_key=f"mission-{mission_id}",
            title=f"Mission report: {mission.title}", content=summary[:8000],
            classification="REPORTED", source_agent="executive",
            mission_id=mission_id, confidence=0.9,
        )

        # Collaboration lesson: persist durable agreements/disagreements as a
        # Brain record — one summary, not every message. REPORTED confidence.
        if collab_msgs:
            agreements = [m for m in collab_msgs if m.msg_type == "AGREEMENT"]
            disagreements = [m for m in collab_msgs if m.msg_type == "DISAGREEMENT"]
            challenges = [m for m in collab_msgs if m.msg_type == "CHALLENGE"]
            if agreements or disagreements or challenges:
                lines = [f"Mission {mission_id} ({mission.title}) collaboration summary:"]
                if agreements:
                    lines.append(f"Agreements ({len(agreements)}): " +
                                 "; ".join(m.subject or m.body[:100] for m in agreements[:5]))
                if disagreements:
                    lines.append(f"Disagreements ({len(disagreements)}): " +
                                 "; ".join(m.subject or m.body[:100] for m in disagreements[:5]))
                if challenges:
                    lines.append(f"Challenges raised ({len(challenges)}): " +
                                 "; ".join(f"{m.from_agent}→{m.to_agent}: "
                                           f"{(m.subject or m.body)[:80]}"
                                           for m in challenges[:5]))
                if open_threads := [t for t in threads if t.status == "open"]:
                    lines.append(f"Unresolved threads: {len(open_threads)} "
                                 f"(ids {[t.thread_id for t in open_threads]})")
                await brain.write(
                    user_id=user_id, kind="lesson",
                    subject_key=f"collab-mission-{mission_id}",
                    title=f"Collaboration outcomes: {mission.title[:60]}",
                    content="\n".join(lines)[:6000],
                    classification="REPORTED", source_agent="executive",
                    mission_id=mission_id, confidence=0.7,
                )

        # Notify founder.
        n_fail = len(failed)
        await _notify(
            db, user_id,
            "high" if n_fail else "normal",
            "mission",
            f"Mission completed: {mission.title[:80]}",
            f"{len(completed)} tasks completed" + (f", {n_fail} failed" if n_fail else ""),
            "mission", mission_id,
        )
        _audit(db, user_id, "system", "mission.complete", "mission", mission_id,
               f"{len(completed)} ok, {n_fail} failed")
        # A cancel that landed during the (slow) report-building phase must
        # win — never overwrite CANCELLED with COMPLETED/FAILED.
        await db.refresh(mission)
        if mission.status == "CANCELLED" or _state_cancelled(mission_id):
            await db.rollback()
            return
        await db.commit()
        bus.publish("mission_update", {"mission_id": mission_id,
                                       "status": mission.status})
        # Per-mission in-memory state is dead once finalized — don't let the
        # locks/events maps grow forever.
        _sched_locks.pop(mission_id, None)
        from app.orchestration.state import clear_cancel
        clear_cancel(mission_id)
