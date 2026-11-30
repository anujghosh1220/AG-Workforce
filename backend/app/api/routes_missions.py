from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner
from app.core.database import SessionLocal, get_db
from app.models.agents import AgentInstance, AgentMessage
from app.models.missions import Mission, Task
from app.models.users import User
from app.orchestration.engine import create_mission

router = APIRouter(prefix="/api", tags=["missions"])


class CommandRequest(BaseModel):
    instruction: str = Field(max_length=8000)


class AssignRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=8000)


def _mission_out(m: Mission, task_count: int = 0, task_done_count: int = 0) -> dict:
    return {
        "id": m.id, "title": m.title, "instruction": m.instruction,
        "status": m.status, "plan": m.plan, "result_summary": m.result_summary,
        "task_count": task_count, "task_done_count": task_done_count,
        "created_at": m.created_at,
        "updated_at": m.updated_at, "completed_at": m.completed_at,
    }


def _task_out(t: Task) -> dict:
    return {
        "id": t.id, "mission_id": t.mission_id, "agent_id": t.agent_id,
        "title": t.title, "description": t.description, "status": t.status,
        "depth": t.depth, "depends_on": t.depends_on, "result": t.result,
        "structured_result": t.structured_result, "error": t.error,
        "steps": t.steps, "tokens_used": t.tokens_used,
        "started_at": t.started_at, "finished_at": t.finished_at,
        "created_at": t.created_at,
    }


@router.post("/command")
async def command(body: CommandRequest, user: User = Depends(owner),
                  db: AsyncSession = Depends(get_db)):
    if not body.instruction.strip():
        raise HTTPException(400, "Instruction is empty")
    if len(body.instruction) > 8000:
        raise HTTPException(400, "Instruction too long")
    mission = await create_mission(db, user.id, body.instruction.strip())
    return {"mission": _mission_out(mission)}


@router.get("/missions")
async def list_missions(user: User = Depends(owner),
                        db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(Mission).where(Mission.user_id == user.id)
        .order_by(Mission.created_at.desc()).limit(100)
    )).scalars().all()
    from sqlalchemy import func
    mids = [m.id for m in rows] or [0]
    cnt = dict((await db.execute(
        select(Task.mission_id, func.count(Task.id))
        .where(Task.mission_id.in_(mids))
        .group_by(Task.mission_id)
    )).all())
    done = dict((await db.execute(
        select(Task.mission_id, func.count(Task.id))
        .where(Task.mission_id.in_(mids), Task.status == "COMPLETED")
        .group_by(Task.mission_id)
    )).all())
    return {"missions": [_mission_out(m, cnt.get(m.id, 0), done.get(m.id, 0)) for m in rows]}


@router.get("/missions/{mission_id}")
async def get_mission(mission_id: int, user: User = Depends(owner),
                      db: AsyncSession = Depends(get_db)):
    m = await db.get(Mission, mission_id)
    if not m or m.user_id != user.id:
        raise HTTPException(404, "Mission not found")
    tasks = (await db.execute(
        select(Task).where(Task.mission_id == mission_id)
        .order_by(Task.id)
    )).scalars().all()
    msgs = (await db.execute(
        select(AgentMessage).where(AgentMessage.mission_id == mission_id)
        .order_by(AgentMessage.id.desc()).limit(100)
    )).scalars().all()
    return {
        "mission": _mission_out(m, len(tasks)),
        "tasks": [_task_out(t) for t in tasks],
        "messages": [{
            "id": x.id, "from_agent": x.from_agent, "to_agent": x.to_agent,
            "kind": x.kind, "subject": x.subject, "body": x.body,
            "task_id": x.task_id, "created_at": x.created_at,
        } for x in msgs],
    }


@router.post("/missions/{mission_id}/cancel")
async def cancel(mission_id: int, user: User = Depends(owner),
                 db: AsyncSession = Depends(get_db)):
    from app.orchestration.engine import cancel_mission_request
    ok = await cancel_mission_request(mission_id, user.id)
    if not ok:
        raise HTTPException(404, "Mission not found")
    return {"cancelled": True}


@router.post("/missions/{mission_id}/retry")
async def retry_mission(mission_id: int, user: User = Depends(owner),
                        db: AsyncSession = Depends(get_db)):
    """Requeue FAILED tasks and resume the scheduler. Safe: completed tasks are
    untouched, dependencies are re-evaluated, budgets still apply."""
    import asyncio
    from app.orchestration.engine import _schedule_mission, _finalize_mission
    from app.models.missions import utcnow as _now
    m = await db.get(Mission, mission_id)
    if not m or m.user_id != user.id:
        raise HTTPException(404, "Mission not found")
    if m.status in ("PLANNING", "RUNNING", "QUEUED"):
        raise HTTPException(409, "mission is already active")
    # Single-flight guard: two concurrent retries must not spawn two
    # schedulers over the same tasks. Check+add is synchronous (no await
    # between), so it is atomic on the event loop.
    from app.orchestration import engine as _engine
    if mission_id in _engine._resuming_missions:
        raise HTTPException(409, "a retry is already in progress")
    _engine._resuming_missions.add(mission_id)
    tasks = (await db.execute(
        select(Task).where(Task.mission_id == mission_id)
    )).scalars().all()
    retried = 0
    for t in tasks:
        if t.status in ("FAILED", "CANCELLED", "RUNNING"):
            # RUNNING is included: on a terminal mission no worker owns it —
            # it is an orphan from a crashed/killed scheduler, not live work.
            # Don't retry tasks whose failure was a failed dependency —
            # their deps may also be retried, so QUEUED re-evaluation handles it.
            t.status = "QUEUED"
            t.error = ""
            t.finished_at = ""
            t.started_at = ""
            retried += 1
        elif t.status in ("QUEUED", "WAITING"):
            # Runnable work left behind by a crashed scheduler — resuming the
            # mission should pick it up, not report "nothing to retry".
            retried += 1
    if retried == 0:
        _engine._resuming_missions.discard(mission_id)
        raise HTTPException(400, "no failed or cancelled tasks to retry")
    # Clear the cancel flag only now that the retry is definitely proceeding —
    # a rejected retry must not silently un-cancel a cancelled mission.
    from app.orchestration.state import clear_cancel
    clear_cancel(mission_id)
    m.status = "RUNNING"
    m.completed_at = ""
    m.updated_at = _now()
    try:
        await db.commit()
    except Exception:
        _engine._resuming_missions.discard(mission_id)
        raise

    async def _resume():
        try:
            async with _engine._sched_lock(mission_id):
                # Another scheduler may have finished the mission while we
                # waited for the lock — re-check before doing any work.
                async with SessionLocal() as db3:
                    m3 = await db3.get(Mission, mission_id)
                    if not m3 or m3.status in ("COMPLETED", "FAILED", "CANCELLED"):
                        return
                try:
                    await _schedule_mission(mission_id)
                    await _finalize_mission(mission_id)
                except Exception as e:
                    # Same stranded-mission guard as run_mission.
                    print(f"[retry] mission {mission_id} scheduler crashed: {e}")
                    try:
                        async with SessionLocal() as db2:
                            m2 = await db2.get(Mission, mission_id)
                            if m2 and m2.status not in ("CANCELLED", "COMPLETED", "FAILED"):
                                m2.status = "FAILED"
                                m2.result_summary = (m2.result_summary or "") + \
                                    f"\n\n_[retry failed: {str(e)[:200]}]_"
                                m2.completed_at = utcnow()
                                await db2.commit()
                    except Exception as e2:
                        print(f"[retry] failed to mark mission {mission_id} FAILED: {e2}")
        finally:
            _engine._resuming_missions.discard(mission_id)

    asyncio.create_task(_resume())
    return {"retried": retried}


@router.post("/agents/{agent_id}/assign")
async def assign(agent_id: int | str, body: AssignRequest,
                 user: User = Depends(owner),
                 db: AsyncSession = Depends(get_db)):
    """Direct instruction to a specialist: wraps it in a single-task mission."""
    inst = await db.get(AgentInstance, agent_id)
    if not inst:
        raise HTTPException(404, "Agent not found")
    instruction = (
        f"Direct assignment for agent '{agent_id}'.\n\n{body.instruction}\n\n"
        "Complete this task and submit your result."
    )
    plan = {"title": f"[{agent_id}] {body.instruction[:60]}", "tasks": [{
        "agent_id": agent_id, "title": body.instruction[:120],
        "description": instruction, "depends_on": []}]}
    mission = await create_mission(db, user.id, instruction, preset_plan=plan)
    return {"mission_id": mission.id}
