from datetime import datetime, timezone

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class Mission(Base):
    __tablename__ = "missions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    instruction: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    # QUEUED | PLANNING | RUNNING | WAITING_APPROVAL | COMPLETED | FAILED | CANCELLED
    plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    result_summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow)
    updated_at: Mapped[str] = mapped_column(String(40), default=utcnow, onupdate=utcnow)
    completed_at: Mapped[str] = mapped_column(String(40), default="")

    tasks: Mapped[list["Task"]] = relationship(back_populates="mission", cascade="all, delete-orphan")


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    mission_id: Mapped[int] = mapped_column(ForeignKey("missions.id"), index=True)
    parent_task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"), nullable=True)
    agent_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    # QUEUED | RUNNING | WAITING | BLOCKED | COMPLETED | FAILED | CANCELLED
    depth: Mapped[int] = mapped_column(Integer, default=0)
    depends_on: Mapped[list] = mapped_column(JSON, default=list)  # task ids
    input_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    result: Mapped[str] = mapped_column(Text, default="")
    structured_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str] = mapped_column(Text, default="")
    steps: Mapped[int] = mapped_column(Integer, default=0)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[str] = mapped_column(String(40), default="")
    finished_at: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow)

    mission: Mapped[Mission] = relationship(back_populates="tasks")
    children: Mapped[list["Task"]] = relationship(remote_side=[id])
