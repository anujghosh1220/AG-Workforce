import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.definitions import AGENTS, get_agent, def_from_instance
from app.api.deps import owner
from app.core.database import get_db
from app.models.agents import AgentInstance
from app.models.missions import Task
from app.models.users import User
from app.tools.builtin import register_builtin_tools  # noqa: F401
from app.tools.registry import registry

router = APIRouter(prefix="/api", tags=["agents"])

_AGENT_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


def _agent_out(inst: AgentInstance) -> dict:
    d = get_agent(inst.id) or def_from_instance(inst)
    return {
        "id": inst.id, "name": inst.name, "division": inst.division,
        "role": inst.role, "status": inst.status, "enabled": inst.enabled,
        "current_task_id": inst.current_task_id, "stats": inst.stats,
        "last_heartbeat": inst.last_heartbeat,
        "model_provider": (d.model_provider if d else "") or inst.model_provider,
        "model_name": (d.model_name if d else "") or inst.model_name,
        "tools": d.tools if d else (inst.tools or []),
        "can_delegate_to": d.can_delegate_to if d else (inst.can_delegate_to or []),
        "system_prompt": d.system_prompt if d else "",
        "capabilities": d.role if d else "",
        "custom": get_agent(inst.id) is None,
    }


@router.get("/agents")
async def list_agents(user: User = Depends(owner),
                      db: AsyncSession = Depends(get_db)):
    insts = (await db.execute(select(AgentInstance))).scalars().all()
    inst_map = {i.id: i for i in insts}
    # Include any static defs missing a DB row.
    out = [_agent_out(inst_map[a.id]) for a in AGENTS if a.id in inst_map]
    out += [_agent_out(i) for i in insts if i.id not in {a.id for a in AGENTS}]
    out.sort(key=lambda a: a["id"])
    return {"agents": out}


@router.get("/agents/{agent_id}")
async def get_agent_detail(agent_id: str, user: User = Depends(owner),
                           db: AsyncSession = Depends(get_db)):
    inst = await db.get(AgentInstance, agent_id)
    if not inst:
        raise HTTPException(404, "Agent not found")
    tasks = (await db.execute(
        select(Task).where(Task.agent_id == agent_id)
        .order_by(Task.id.desc()).limit(20)
    )).scalars().all()
    return {
        "agent": _agent_out(inst),
        "recent_tasks": [{
            "id": t.id, "mission_id": t.mission_id, "title": t.title,
            "status": t.status, "created_at": t.created_at,
            "finished_at": t.finished_at, "result": (t.result or "")[:500],
        } for t in tasks],
    }


class AgentCreate(BaseModel):
    id: str = Field(min_length=2, max_length=41)
    name: str = Field(min_length=1, max_length=120)
    division: str = Field(default="Custom", max_length=120)
    role: str = Field(default="", max_length=500)
    system_prompt: str = Field(min_length=20, max_length=20000)
    tools: list[str] = Field(default=[], max_length=50)
    can_delegate_to: list[str] = Field(default=[], max_length=50)
    model_provider: str = Field(default="", max_length=40)
    model_name: str = Field(default="", max_length=120)
    temperature: float = Field(default=0.4, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, ge=64, le=32768)
    memory_kinds: list[str] = Field(default=["*"], max_length=50)
    enabled: bool = True


class AgentPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    division: str | None = Field(default=None, max_length=120)
    role: str | None = Field(default=None, max_length=500)
    system_prompt: str | None = Field(default=None, max_length=20000)
    tools: list[str] | None = Field(default=None, max_length=50)
    can_delegate_to: list[str] | None = Field(default=None, max_length=50)
    model_provider: str | None = Field(default=None, max_length=40)
    model_name: str | None = Field(default=None, max_length=120)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=64, le=32768)
    memory_kinds: list[str] | None = Field(default=None, max_length=50)
    enabled: bool | None = None


async def _validate_custom(db: AsyncSession, body: AgentCreate | AgentPatch,
                           *, existing_id: str | None = None) -> None:
    """Shared validation for custom agent create/update."""
    known_ids = {a.id for a in AGENTS} | {"executive", "intelligence_reporting",
                                        "system", "founder"}
    inst_ids = {i.id for i in (await db.execute(select(AgentInstance))).scalars().all()}
    delegate_targets = known_ids | inst_ids
    delegate_targets.discard(existing_id)

    if getattr(body, "tools", None) is not None:
        bad = [t for t in body.tools if registry.get(t) is None]
        if bad:
            raise HTTPException(400, f"unknown tools: {', '.join(bad)}")
        if "submit_result" not in body.tools:
            raise HTTPException(400, "tools must include 'submit_result'")
    if getattr(body, "can_delegate_to", None) is not None:
        bad = [t for t in body.can_delegate_to if t not in delegate_targets]
        if bad:
            raise HTTPException(400, f"unknown delegation targets: {', '.join(bad)}")
    if getattr(body, "model_provider", None):
        from app.providers.registry import provider_names
        if body.model_provider not in provider_names():
            raise HTTPException(400, f"unknown provider '{body.model_provider}'")


@router.post("/agents", status_code=201)
async def create_agent(body: AgentCreate, user: User = Depends(owner),
                       db: AsyncSession = Depends(get_db)):
    """Register a custom agent (slots 16+). No schema change required."""
    if not _AGENT_ID_RE.match(body.id):
        raise HTTPException(400, "id must be lowercase snake_case (2-41 chars)")
    if body.id in ("founder", "system"):
        raise HTTPException(400, f"'{body.id}' is a reserved pseudo-agent id")
    if get_agent(body.id) is not None or await db.get(AgentInstance, body.id):
        raise HTTPException(409, f"agent id '{body.id}' already exists")
    # Bound the custom roster — planner prompt and API payloads grow with it.
    custom_count = len((await db.execute(
        select(AgentInstance).where(AgentInstance.id.notin_(
            [a.id for a in AGENTS])))).scalars().all())
    if custom_count >= 20:
        raise HTTPException(400, "custom agent limit reached (20)")
    await _validate_custom(db, body)
    inst = AgentInstance(
        id=body.id, name=body.name, division=body.division, role=body.role,
        status="IDLE", enabled=body.enabled,
        model_provider=body.model_provider, model_name=body.model_name,
        system_prompt=body.system_prompt, tools=body.tools,
        can_delegate_to=body.can_delegate_to, memory_kinds=body.memory_kinds,
        temperature=body.temperature, max_tokens=body.max_tokens,
    )
    db.add(inst)
    await db.commit()
    return {"agent": _agent_out(inst)}


@router.patch("/agents/{agent_id}")
async def update_agent(agent_id: str, body: AgentPatch,
                       user: User = Depends(owner),
                       db: AsyncSession = Depends(get_db)):
    inst = await db.get(AgentInstance, agent_id)
    if not inst or get_agent(agent_id) is not None:
        raise HTTPException(404, "Custom agent not found")
    await _validate_custom(db, body, existing_id=agent_id)
    if body.system_prompt is not None and not body.system_prompt.strip():
        raise HTTPException(400, "system_prompt cannot be empty")
    for f in ("name", "division", "role", "system_prompt", "tools",
              "can_delegate_to", "model_provider", "model_name",
              "temperature", "max_tokens", "memory_kinds", "enabled"):
        v = getattr(body, f)
        if v is not None:
            setattr(inst, f, v)
    await db.commit()
    return {"agent": _agent_out(inst)}


@router.delete("/agents/{agent_id}")
async def delete_agent(agent_id: str, user: User = Depends(owner),
                       db: AsyncSession = Depends(get_db)):
    inst = await db.get(AgentInstance, agent_id)
    if not inst or get_agent(agent_id) is not None:
        raise HTTPException(404, "Custom agent not found")
    if inst.status in ("EXECUTING",) or inst.current_task_id:
        raise HTTPException(409, "agent is currently executing a task")
    live = (await db.execute(
        select(Task).where(Task.agent_id == agent_id,
                           Task.status.in_(["QUEUED", "RUNNING", "WAITING"]))
        .limit(1))).scalars().first()
    if live:
        raise HTTPException(409, "agent has pending tasks; wait or cancel them first")
    await db.delete(inst)
    await db.commit()
    return {"deleted": True}


@router.post("/agents/{agent_id}/enable")
async def enable(agent_id: str, user: User = Depends(owner),
                 db: AsyncSession = Depends(get_db)):
    inst = await db.get(AgentInstance, agent_id)
    if not inst:
        raise HTTPException(404, "Agent not found")
    inst.enabled = True
    inst.status = "IDLE"
    await db.commit()
    return {"enabled": True}


@router.post("/agents/{agent_id}/disable")
async def disable(agent_id: str, user: User = Depends(owner),
                  db: AsyncSession = Depends(get_db)):
    inst = await db.get(AgentInstance, agent_id)
    if not inst:
        raise HTTPException(404, "Agent not found")
    inst.enabled = False
    inst.status = "PAUSED"
    await db.commit()
    return {"enabled": False}
