"""Executive Agent planner: turns a founder instruction into a task DAG via LLM."""
import json
import re

from sqlalchemy import select

from app.agents.definitions import AGENTS, def_from_instance, get_agent
from app.core.database import SessionLocal
from app.models.agents import AgentInstance
from app.providers.base import ChatMessage
from app.providers.registry import resolve

PLANNER_PROMPT = """You are the Executive Agent of a private AI organisation. Convert the founder's instruction into a mission plan.

Available specialist agents:
{agent_roster}

Respond with ONLY a JSON object (no markdown fences) of this exact shape:
{{"title": "short mission title", "tasks": [{{"agent_id": "...", "title": "...", "description": "detailed instructions for that agent", "depends_on": [0, 2]}}]}}

Rules:
- depends_on contains INDEXES of earlier tasks in the array that must finish first.
- Use only agent_ids from the roster. Choose the minimum set of agents needed.
- Each description must be self-contained: include all context the agent needs.
- Tasks with empty depends_on may run in PARALLEL (up to 2 at once). Use this when
  agents can work independently — e.g. one gathers data while another evaluates
  assumptions. They can then exchange findings via send_agent_message.
- Where one agent must react to another's output, use depends_on instead.
- For missions needing critique or verification, include an agent whose role is to
  challenge assumptions or check evidence (e.g. business_strategist, analyst).
- When the instruction asks agents to exchange findings, verify claims, or resolve
  disagreements, say so EXPLICITLY in the relevant task descriptions: name the peer
  agent and what to ask, challenge, or hand off (e.g. "send business_strategist an
  EVIDENCE_REQUEST if your market-size claim lacks a source").
- The last task should normally be assigned to "executive" with title "Consolidate results" and a description to merge findings into a final report, including any agent disagreements.
- Keep the plan under 12 tasks.
"""


def roster_text(custom: list[str] | None = None) -> str:
    lines = [f"- {a.id}: {a.name} — {a.role}" for a in AGENTS]
    for line in custom or []:
        lines.append(line)
    return "\n".join(lines)


async def _roster_and_custom() -> tuple[str, set[str]]:
    """Enabled agents only: static roster filtered by AgentInstance.enabled,
    plus custom-agent (16+) roster lines. Returns (roster_text, valid_ids)."""
    async with SessionLocal() as db:
        rows = (await db.execute(select(AgentInstance))).scalars().all()
    by_id = {r.id: r for r in rows}
    static_ids = {a.id for a in AGENTS}
    lines = []
    valid_ids: set[str] = set()
    for a in AGENTS:
        inst = by_id.get(a.id)
        # Include static agents that are enabled, or have no instance row yet
        # (fresh DB before ensure_agent_instances ran).
        if inst is None or inst.enabled:
            lines.append(f"- {a.id}: {a.name} — {a.role}")
            valid_ids.add(a.id)
    for r in rows:
        if r.id in static_ids or not r.enabled:
            continue
        d = def_from_instance(r)
        if d:
            lines.append(f"- {d.id}: {d.name} — {d.role} [custom agent]")
            valid_ids.add(d.id)
    return "\n".join(lines), valid_ids


async def plan_mission(instruction: str, *, db=None, user_id: int = 0,
                       mission_id: int | None = None) -> dict:
    """Returns {'title': str, 'tasks': [...]} or raises."""
    exec_def = get_agent("executive")
    assert exec_def
    provider, model = resolve(exec_def.model_provider, exec_def.model_name)
    roster, valid_ids = await _roster_and_custom()

    resp = await provider.chat(
        [
            ChatMessage("system", PLANNER_PROMPT.format(agent_roster=roster)),
            ChatMessage("user", f"Founder instruction:\n{instruction}"),
        ],
        model=model,
        temperature=0.2,
        max_tokens=2048,
        timeout=180,
    )
    # Planner inference is real spend — record it so mission budgets and
    # diagnostics see the true cost, not just task-level usage.
    if db is not None:
        try:
            from app.models.system import UsageRecord
            db.add(UsageRecord(
                user_id=user_id, mission_id=mission_id, task_id=None,
                agent_id="executive", provider=resp.provider, model=resp.model,
                prompt_tokens=resp.prompt_tokens,
                completion_tokens=resp.completion_tokens,
                latency_ms=resp.latency_ms,
            ))
            await db.commit()
        except Exception:
            pass
    return parse_plan(resp.content, instruction, extra_valid_ids=valid_ids)


def parse_plan(text: str, instruction: str,
               extra_valid_ids: set[str] | None = None) -> dict:
    # Strip markdown fences if present.
    cleaned = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if m:
        cleaned = m.group(1)
    else:
        m = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if m:
            cleaned = m.group(0)
    try:
        plan = json.loads(cleaned)
        tasks = plan.get("tasks")
        if not isinstance(tasks, list) or not tasks:
            raise ValueError("empty tasks")
        valid_ids = {a.id for a in AGENTS} | (extra_valid_ids or set())
        for i, t in enumerate(tasks):
            if not isinstance(t, dict) or t.get("agent_id") not in valid_ids:
                raise ValueError(f"unknown agent {t.get('agent_id') if isinstance(t, dict) else t}")
            deps = t.get("depends_on")
            if deps is None:
                deps = []
            # depends_on must be a list of indexes into EARLIER tasks —
            # anything else (int, forward refs, strings) is malformed
            # and must fall back rather than corrupt the DAG.
            if not isinstance(deps, list) or any(
                    not isinstance(d, int) or isinstance(d, bool)
                    or d < 0 or d >= i for d in deps):
                raise ValueError(f"bad depends_on at task {i}")
            t["depends_on"] = sorted(set(deps))
        return {"title": plan.get("title") or instruction[:80], "tasks": tasks}
    except Exception:
        # Fallback: single executive task that figures it out itself.
        return {
            "title": instruction[:80],
            "tasks": [{
                "agent_id": "executive",
                "title": "Handle founder instruction",
                "description": instruction,
                "depends_on": [],
            }],
        }
