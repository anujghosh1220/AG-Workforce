"""Collaboration API — mission discussions, threads, agent activity (Phase 10)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner
from app.comms.service import CollabService
from app.core.database import get_db
from app.models.agents import AgentMessage
from app.models.missions import Mission, Task
from app.models.users import User

router = APIRouter(prefix="/api/comms", tags=["comms"])


def _msg_out(m: AgentMessage) -> dict:
    return {
        "id": m.id, "mission_id": m.mission_id, "task_id": m.task_id,
        "from": m.from_agent, "to": m.to_agent, "kind": m.kind,
        "msg_type": m.msg_type or m.kind.upper(), "parent_id": m.parent_id,
        "thread_id": m.thread_id, "status": m.status,
        "subject": m.subject, "body": m.body, "meta": m.meta,
        "token_cost": m.token_cost, "resolved_by": m.resolved_by,
        "resolved_at": m.resolved_at, "created_at": m.created_at,
    }


async def _get_mission(db: AsyncSession, mission_id: int, user: User) -> Mission:
    m = await db.get(Mission, mission_id)
    if not m or m.user_id != user.id:
        raise HTTPException(404, "mission not found")
    return m


@router.get("/missions/{mission_id}/messages")
async def mission_messages(mission_id: int, thread_id: int | None = None,
                           include_audit: bool = False,
                           user: User = Depends(owner),
                           db: AsyncSession = Depends(get_db)):
    await _get_mission(db, mission_id, user)
    svc = CollabService(db)
    if thread_id is not None:
        msgs = await svc.thread_messages(thread_id)
        msgs = [m for m in msgs if m.mission_id == mission_id]
    else:
        msgs = await svc.mission_messages(mission_id, collab_only=not include_audit)
    if not include_audit:
        msgs = [m for m in msgs if m.msg_type]
    msgs = sorted(msgs, key=lambda m: m.id)
    return {"messages": [_msg_out(m) for m in msgs]}


@router.get("/missions/{mission_id}/threads")
async def mission_threads(mission_id: int,
                          user: User = Depends(owner),
                          db: AsyncSession = Depends(get_db)):
    await _get_mission(db, mission_id, user)
    threads = await CollabService(db).mission_threads(mission_id)
    return {"threads": [
        {"thread_id": t.thread_id, "participants": t.participants,
         "message_count": t.message_count, "max_depth": t.max_depth,
         "status": t.status, "last_activity": t.last_activity,
         "has_conflict": t.has_conflict}
        for t in threads
    ]}


@router.get("/missions/{mission_id}/activity")
async def mission_activity(mission_id: int,
                           user: User = Depends(owner),
                           db: AsyncSession = Depends(get_db)):
    await _get_mission(db, mission_id, user)
    svc = CollabService(db)
    activity = await svc.agent_activity(mission_id)
    unanswered = await svc.unanswered_questions(mission_id)
    msgs = await svc.mission_messages(mission_id, limit=500, collab_only=True)
    collab = msgs
    threads = await svc.mission_threads(mission_id)
    tasks = (await db.execute(
        select(Task).where(Task.mission_id == mission_id))).scalars().all()
    return {
        "agents": activity,
        "unanswered": [{"message_id": m.id, "from": m.from_agent,
                        "to": m.to_agent, "msg_type": m.msg_type,
                        "subject": m.subject} for m in unanswered],
        "stats": {
            "total_messages": len(collab),
            "total_threads": len(threads),
            "open_threads": sum(1 for t in threads if t.status == "open"),
            "resolved_threads": sum(1 for t in threads if t.status == "resolved"),
            "unresolved_conflicts": sum(1 for t in threads
                                        if t.status == "open" and t.has_conflict),
            "blocked_tasks": sum(1 for t in tasks
                                 if t.status == "FAILED" and "depend" in (t.error or "")),
            "token_cost": sum(m.token_cost for m in collab),
        },
    }


class ResolveRequest(BaseModel):
    resolved_by: str = "founder"


@router.post("/threads/{thread_id}/resolve")
async def resolve_thread(thread_id: int, body: ResolveRequest | None = None,
                         user: User = Depends(owner),
                         db: AsyncSession = Depends(get_db)):
    """Founder (or executive via tool) resolves a discussion thread."""
    svc = CollabService(db)
    msgs = await svc.thread_messages(thread_id)
    if not msgs:
        raise HTTPException(404, "thread not found")
    mission = await db.get(Mission, msgs[0].mission_id)
    if not mission or mission.user_id != user.id:
        raise HTTPException(404, "thread not found")
    n = await svc.resolve_thread(thread_id, body.resolved_by if body else "founder")
    await db.commit()
    return {"resolved_messages": n}
