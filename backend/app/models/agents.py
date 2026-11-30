from sqlalchemy import JSON, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.missions import utcnow


class AgentInstance(Base):
    __tablename__ = "agents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    division: Mapped[str] = mapped_column(String(60), default="")
    role: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="IDLE", index=True)
    current_task_id: Mapped[int | None] = mapped_column(nullable=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    model_provider: Mapped[str] = mapped_column(String(40), default="")
    model_name: Mapped[str] = mapped_column(String(80), default="")
    # Custom-agent definition fields (agents registered via API, slots 16+).
    # Empty system_prompt => row mirrors a static AgentDef.
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    tools: Mapped[list | None] = mapped_column(JSON, nullable=True)
    can_delegate_to: Mapped[list | None] = mapped_column(JSON, nullable=True)
    memory_kinds: Mapped[list | None] = mapped_column(JSON, nullable=True)
    temperature: Mapped[float | None] = mapped_column(nullable=True)
    max_tokens: Mapped[int | None] = mapped_column(nullable=True)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    last_heartbeat: Mapped[str] = mapped_column(String(40), default=utcnow)
    updated_at: Mapped[str] = mapped_column(String(40), default=utcnow, onupdate=utcnow)


class AgentMessage(Base):
    """Auditable agent-to-agent / agent-to-system message.

    Phase 10: doubles as the collaboration bus. `kind` is the coarse channel
    (tool_call audit rows, result routing); `msg_type` is the collaboration
    protocol type. Legacy rows have msg_type='' and fall back to `kind`."""

    __tablename__ = "agent_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    mission_id: Mapped[int | None] = mapped_column(index=True, nullable=True)
    from_agent: Mapped[str] = mapped_column(String(64), index=True)
    to_agent: Mapped[str] = mapped_column(String(64), index=True)
    # "executive" | "intelligence" are pseudo-agents for system routing
    kind: Mapped[str] = mapped_column(String(30), default="info")
    # request_info | share_finding | challenge | clarify | blocker | result | note | tool_call
    msg_type: Mapped[str] = mapped_column(String(30), default="", index=True)
    # FINDING | QUESTION | CLARIFICATION_REQUEST | ANSWER | CHALLENGE |
    # EVIDENCE_REQUEST | EVIDENCE_RESPONSE | RECOMMENDATION | HANDOFF |
    # STATUS_UPDATE | AGREEMENT | DISAGREEMENT
    parent_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    thread_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    # pending | delivered | acknowledged | resolved
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    token_cost: Mapped[int] = mapped_column(default=0)
    dedupe_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    resolved_by: Mapped[str] = mapped_column(String(64), default="")
    resolved_at: Mapped[str] = mapped_column(String(40), default="")
    task_id: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow)
