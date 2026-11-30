"""Agent collaboration service — Phase 10.

Persistent, threaded, policy-enforced agent messaging. Messages are DATA,
never executable instructions: they are injected into prompts clearly framed
as peer content and can never bypass system prompts, tool allowlists or
permissions.

Enforced limits (app/core/config.py):
- max 5 participants per thread
- max 3 discussion rounds (reply depth) per thread
- max 10 collaboration messages per task
- max 30 collaboration messages per mission
- body size cap, duplicate detection, mission isolation
"""
import hashlib
import json
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.definitions import AGENTS, get_agent
from app.core.config import get_settings
from app.core.events import bus
from app.models.agents import AgentInstance, AgentMessage
from app.models.missions import Mission, utcnow

MSGTYPES = {
    "FINDING", "QUESTION", "CLARIFICATION_REQUEST", "ANSWER", "CHALLENGE",
    "EVIDENCE_REQUEST", "EVIDENCE_RESPONSE", "RECOMMENDATION", "HANDOFF",
    "STATUS_UPDATE", "AGREEMENT", "DISAGREEMENT",
}

# Legacy `kind` values -> protocol msg_type (for backward compatibility).
LEGACY_MAP = {
    "share_finding": "FINDING", "request_info": "QUESTION",
    "clarify": "CLARIFICATION_REQUEST", "result": "FINDING",
    "challenge": "CHALLENGE", "blocker": "STATUS_UPDATE",
    "note": "STATUS_UPDATE",
}

# Recipients that are not AgentInstance rows but are valid routing targets.
PSEUDO_AGENTS = {"executive", "intelligence_reporting", "system", "founder"}

# Types that expect a response (used for "agent waiting" derivation).
EXPECTS_REPLY = {"QUESTION", "CLARIFICATION_REQUEST", "EVIDENCE_REQUEST", "CHALLENGE"}

QUESTIONISH = {"QUESTION", "CLARIFICATION_REQUEST", "EVIDENCE_REQUEST"}


class CollabError(Exception):
    pass


@dataclass
class ThreadInfo:
    thread_id: int
    participants: list[str]
    message_count: int
    max_depth: int
    status: str  # open | resolved
    last_activity: str
    has_conflict: bool


def _dedupe_hash(from_agent: str, to_agent: str, body: str) -> str:
    norm = " ".join(body.lower().split())
    return hashlib.sha256(f"{from_agent}|{to_agent}|{norm}".encode()).hexdigest()[:48]


class CollabService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.s = get_settings()

    # ---------------- sending ----------------

    async def send(
        self,
        *,
        from_agent: str,
        to_agent: str,
        mission_id: int | None,
        msg_type: str,
        subject: str = "",
        body: str = "",
        task_id: int | None = None,
        parent_id: int | None = None,
        metadata: dict | None = None,
        token_cost: int = 0,
        kind: str = "collab",
    ) -> AgentMessage:
        msg_type = msg_type.upper()
        if msg_type not in MSGTYPES:
            legacy = LEGACY_MAP.get(msg_type.lower())
            if legacy:
                msg_type = legacy
            else:
                raise CollabError(f"unknown message type '{msg_type}'")

        # --- authorization ---
        if from_agent not in PSEUDO_AGENTS:
            if get_agent(from_agent) is None:
                # Custom agents (16+) live in the DB, not the static roster.
                inst = await self.db.get(AgentInstance, from_agent)
                if inst is None:
                    raise CollabError(f"unknown sender agent '{from_agent}'")
        valid_targets = {a.id for a in AGENTS} | PSEUDO_AGENTS
        if to_agent not in valid_targets and get_agent(to_agent) is None:
            inst = await self.db.get(AgentInstance, to_agent)
            if inst is None:
                raise CollabError(f"unknown recipient '{to_agent}'")
        if from_agent == to_agent:
            raise CollabError("agents cannot message themselves")
        # Agents may not impersonate: callers must pass the real agent id.
        # (Enforced at tool layer via ToolContext.agent_id.)

        # --- mission isolation: agent-to-agent messages must be mission-scoped ---
        if from_agent not in ("system", "founder") and mission_id is None:
            raise CollabError("agent messages require a mission context")
        # A closed mission accepts no new mail — otherwise orphaned workers
        # keep mutating state after cancel/timeout/finalization.
        if mission_id is not None:
            m = await self.db.get(Mission, mission_id)
            if m is not None and m.status in ("CANCELLED", "FAILED", "COMPLETED"):
                raise CollabError("mission is closed")

        # --- size limits ---
        if len(body) > self.s.collab_max_body_chars:
            raise CollabError(f"message too long (max {self.s.collab_max_body_chars} chars)")
        # Collapse all whitespace (incl. newlines) — subjects are interpolated
        # into peer prompts, so embedded newlines could forge message headers.
        subject = " ".join((subject or "").split())[:300]

        # --- parent/thread resolution ---
        parent = None
        thread_id = None
        depth = 0
        if parent_id is not None:
            parent = await self.db.get(AgentMessage, parent_id)
            if not parent:
                raise CollabError("parent message not found")
            if parent.mission_id != mission_id:
                raise CollabError("cannot reply across missions")
            thread_id = parent.thread_id or parent.id
            # depth = chain length via parent links
            depth = 1
            cur = parent
            while cur.parent_id:
                cur = await self.db.get(AgentMessage, cur.parent_id)
                if cur is None:
                    break
                depth += 1
            # max rounds: depth cap (round = reply hop)
            max_depth = self.s.collab_max_rounds * 2 + 1
            if depth >= max_depth:
                raise CollabError("discussion round limit reached for this thread")

        # --- per-task limit ---
        if task_id is not None:
            cnt = (await self.db.execute(
                select(func.count(AgentMessage.id)).where(
                    AgentMessage.task_id == task_id,
                    AgentMessage.msg_type != "",
                )
            )).scalar_one()
            if cnt >= self.s.collab_max_per_task:
                raise CollabError("per-task collaboration message limit reached")

        # --- per-mission limit ---
        if mission_id is not None:
            cnt = (await self.db.execute(
                select(func.count(AgentMessage.id)).where(
                    AgentMessage.mission_id == mission_id,
                    AgentMessage.msg_type != "",
                )
            )).scalar_one()
            if cnt >= self.s.collab_max_per_mission:
                raise CollabError("per-mission collaboration message limit reached")

        # --- thread participant limit ---
        participants: set[str] = set()
        if thread_id is not None:
            rows = (await self.db.execute(
                select(AgentMessage.from_agent, AgentMessage.to_agent).where(
                    AgentMessage.thread_id == thread_id,
                    AgentMessage.msg_type != "",
                )
            )).all()
            for f, t in rows:
                participants.update([f, t])
            participants.update([from_agent, to_agent])
            if len(participants - {"system", "founder"}) > self.s.collab_max_participants:
                raise CollabError("thread participant limit reached")

        # --- duplicate detection (idempotent) ---
        dh = _dedupe_hash(from_agent, to_agent, body)
        if mission_id is not None:
            dup = (await self.db.execute(
                select(AgentMessage).where(
                    AgentMessage.mission_id == mission_id,
                    AgentMessage.dedupe_hash == dh,
                )
            )).scalar_one_or_none()
            if dup:
                return dup  # idempotent: return existing instead of erroring

        msg = AgentMessage(
            mission_id=mission_id, from_agent=from_agent, to_agent=to_agent,
            kind=kind, msg_type=msg_type, parent_id=parent_id,
            thread_id=thread_id, status="pending", subject=subject,
            body=body, meta=metadata, token_cost=token_cost,
            dedupe_hash=dh, task_id=task_id, created_at=utcnow(),
        )
        self.db.add(msg)
        await self.db.flush()
        if msg.thread_id is None:
            msg.thread_id = msg.id
            await self.db.flush()

        # A reply acknowledges the mail it actually answers — the parent
        # message and its ancestry addressed to the replier. Unrelated
        # questions in the same thread stay open.
        cur_id = parent_id
        seen_ack: set[int] = set()
        while cur_id and cur_id not in seen_ack:
            seen_ack.add(cur_id)
            pm = await self.db.get(AgentMessage, cur_id)
            if pm is None:
                break
            if (pm.to_agent == from_agent
                    and pm.status in ("pending", "delivered")):
                pm.status = "acknowledged"
            cur_id = pm.parent_id

        event = "collaboration.message.created"
        if msg_type == "CHALLENGE":
            event = "collaboration.challenge.raised"
        elif msg_type == "EVIDENCE_RESPONSE":
            event = "collaboration.evidence.submitted"
        bus.publish(event, {
            "message_id": msg.id, "mission_id": mission_id,
            "thread_id": msg.thread_id, "from": from_agent, "to": to_agent,
            "msg_type": msg_type, "subject": subject,
        })
        return msg

    # ---------------- retrieval ----------------

    async def inbox(
        self, agent_id: str, mission_id: int | None = None,
        *, mark_delivered: bool = True, limit: int = 20,
        since_id: int | None = None, pending_only: bool = False,
    ) -> list[AgentMessage]:
        """Unread collaboration messages addressed to an agent.
        Scoped to the mission — agents never see other missions' traffic.
        since_id filters in SQL (id > since_id) so a backlog of already-seen
        'delivered' mail can never starve newer messages out of the limit.
        pending_only=True returns only never-delivered mail, oldest first —
        the wakeup poll drains backlogs in order instead of skipping mail
        that fell outside a newest-first window."""
        stmt = select(AgentMessage).where(
            AgentMessage.to_agent == agent_id,
            AgentMessage.msg_type != "",
            AgentMessage.status.in_(["pending"] if pending_only
                                    else ["pending", "delivered"]),
        )
        if mission_id is not None:
            stmt = stmt.where(AgentMessage.mission_id == mission_id)
        if since_id is not None:
            stmt = stmt.where(AgentMessage.id > since_id)
        if pending_only:
            stmt = stmt.order_by(AgentMessage.id.asc()).limit(limit)
            msgs = list((await self.db.execute(stmt)).scalars().all())
        else:
            # Newest first so fresh mail is never hidden behind a stale
            # backlog; returned in chronological order for readability.
            stmt = stmt.order_by(AgentMessage.id.desc()).limit(limit)
            msgs = list((await self.db.execute(stmt)).scalars().all())
            msgs.reverse()
        if mark_delivered:
            for m in msgs:
                if m.status == "pending":
                    m.status = "delivered"
            await self.db.flush()
        return msgs

    async def thread_messages(self, thread_id: int) -> list[AgentMessage]:
        return list((await self.db.execute(
            select(AgentMessage).where(AgentMessage.thread_id == thread_id)
            .order_by(AgentMessage.id)
        )).scalars().all())

    async def mission_threads(self, mission_id: int) -> list[ThreadInfo]:
        rows = (await self.db.execute(
            select(AgentMessage).where(
                AgentMessage.mission_id == mission_id,
                AgentMessage.msg_type != "",
            ).order_by(AgentMessage.id)
        )).scalars().all()
        by_thread: dict[int, list[AgentMessage]] = {}
        for m in rows:
            tid = m.thread_id or m.id
            by_thread.setdefault(tid, []).append(m)
        out = []
        for tid, msgs in by_thread.items():
            participants = sorted({m.from_agent for m in msgs} |
                                  {m.to_agent for m in msgs} - {"system"})
            depths = []
            id_map = {m.id: m for m in msgs}
            for m in msgs:
                d, cur = 1, m
                while cur.parent_id and cur.parent_id in id_map:
                    cur = id_map[cur.parent_id]
                    d += 1
                depths.append(d)
            resolved = all(m.status == "resolved" for m in msgs)
            has_conflict = any(
                m.msg_type in ("CHALLENGE", "DISAGREEMENT") and
                m.status != "resolved" for m in msgs)
            out.append(ThreadInfo(
                thread_id=tid, participants=participants,
                message_count=len(msgs), max_depth=max(depths) if depths else 0,
                status="resolved" if resolved else "open",
                last_activity=msgs[-1].created_at if msgs else "",
                has_conflict=has_conflict,
            ))
        return out

    async def mission_messages(self, mission_id: int,
                               limit: int = 200,
                               collab_only: bool = False) -> list[AgentMessage]:
        """Mission messages, newest first. collab_only=True filters out
        kind='tool_call' audit rows in SQL — otherwise high tool volume can
        crowd real collaboration messages out of the limited window."""
        stmt = select(AgentMessage).where(
            AgentMessage.mission_id == mission_id,
        )
        if collab_only:
            stmt = stmt.where(AgentMessage.msg_type != "")
        stmt = stmt.order_by(AgentMessage.id.desc()).limit(limit)
        return list((await self.db.execute(stmt)).scalars().all())

    # ---------------- status transitions ----------------

    async def acknowledge(self, message_id: int, agent_id: str) -> bool:
        m = await self.db.get(AgentMessage, message_id)
        if not m or m.to_agent != agent_id:
            return False
        if m.status in ("pending", "delivered"):
            m.status = "acknowledged"
            await self.db.flush()
        return True

    async def resolve_thread(self, thread_id: int, resolved_by: str,
                             mission_id: int | None = None) -> int:
        msgs = await self.thread_messages(thread_id)
        # Mission scoping: a caller acting inside mission X must not be able
        # to resolve threads belonging to other missions.
        if mission_id is not None and any(
                m.mission_id != mission_id for m in msgs):
            return 0
        n = 0
        for m in msgs:
            if m.status != "resolved":
                m.status = "resolved"
                m.resolved_by = resolved_by
                m.resolved_at = utcnow()
                n += 1
        if n:
            bus.publish("collaboration.thread.resolved", {
                "thread_id": thread_id, "resolved_by": resolved_by,
                "mission_id": msgs[0].mission_id if msgs else None,
            })
            await self.db.flush()
        return n

    async def unanswered_questions(self, mission_id: int) -> list[AgentMessage]:
        """Open threads whose latest message expects a reply and has none."""
        threads = await self.mission_threads(mission_id)
        out = []
        for t in threads:
            if t.status == "resolved":
                continue
            msgs = await self.thread_messages(t.thread_id)
            last = msgs[-1] if msgs else None
            if last and last.msg_type in EXPECTS_REPLY and last.status != "resolved":
                # Only a substantive reply closes a question — another
                # question/challenge in the thread does not count as an answer.
                replied = any(
                    m.thread_id == last.thread_id and m.id > last.id
                    and m.from_agent != last.from_agent
                    and m.msg_type not in EXPECTS_REPLY
                    for m in msgs)
                if not replied:
                    out.append(last)
        return out

    # ---------------- derived agent activity ----------------

    async def agent_activity(self, mission_id: int) -> dict[str, dict]:
        """Derived collaboration state per agent for the mission."""
        msgs = await self.mission_messages(mission_id, limit=500,
                                           collab_only=True)
        collab = msgs
        state: dict[str, dict] = {}
        for m in collab:
            for agent in (m.from_agent, m.to_agent):
                state.setdefault(agent, {
                    "messages_sent": 0, "messages_received": 0,
                    "challenges_raised": 0, "evidence_requests": 0,
                    "waiting_on": [], "status": "active",
                })
            s = state[m.from_agent]
            s["messages_sent"] += 1
            if m.msg_type == "CHALLENGE":
                s["challenges_raised"] += 1
            if m.msg_type == "EVIDENCE_REQUEST":
                s["evidence_requests"] += 1
            r = state.get(m.to_agent)
            if r:
                r["messages_received"] += 1
            # waiting: sent a question-type msg with no reply yet
            if m.msg_type in EXPECTS_REPLY and m.status != "resolved":
                answered = any(
                    x.thread_id == m.thread_id and x.id > m.id
                    and x.from_agent == m.to_agent
                    and x.msg_type not in EXPECTS_REPLY
                    for x in collab)
                if not answered:
                    state[m.from_agent]["waiting_on"].append({
                        "message_id": m.id, "to": m.to_agent,
                        "msg_type": m.msg_type, "subject": m.subject,
                    })
        return state
