from sqlalchemy import JSON, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.missions import utcnow


class BrainRecord(Base):
    __tablename__ = "brain_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    # fact | entity | decision | report | research | opportunity | preference |
    # goal | project | client | prospect | competitor | financial | lesson
    subject_key: Mapped[str] = mapped_column(String(200), index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    content: Mapped[str] = mapped_column(Text)
    structured: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    classification: Mapped[str] = mapped_column(String(20), default="REPORTED", index=True)
    # OBSERVED | REPORTED | INFERRED | RECOMMENDED | CONFIRMED | EXTERNAL_SOURCE
    source_agent: Mapped[str] = mapped_column(String(64), default="")
    source_ref: Mapped[str] = mapped_column(String(500), default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    mission_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    pending_approval: Mapped[bool] = mapped_column(default=False, index=True)
    # Phase 9: semantic memory + lifecycle
    embedding: Mapped[str] = mapped_column(Text, default="")       # JSON float array
    embedding_model: Mapped[str] = mapped_column(String(80), default="")
    content_hash: Mapped[str] = mapped_column(String(32), default="", index=True)
    verified: Mapped[bool] = mapped_column(default=False, index=True)
    archived: Mapped[bool] = mapped_column(default=False, index=True)
    superseded_by: Mapped[int | None] = mapped_column(nullable=True)
    updated_at: Mapped[str] = mapped_column(String(40), default=utcnow, onupdate=utcnow)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow)


class BrainLink(Base):
    __tablename__ = "brain_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    from_record_id: Mapped[int] = mapped_column(ForeignKey("brain_records.id"), index=True)
    to_record_id: Mapped[int] = mapped_column(ForeignKey("brain_records.id"), index=True)
    relation: Mapped[str] = mapped_column(String(60), default="related")


class MemoryRecall(Base):
    """Audit of which memories were retrieved into an agent's context."""

    __tablename__ = "memory_recalls"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    task_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    mission_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    agent_id: Mapped[str] = mapped_column(String(64), index=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("brain_records.id"), index=True)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    mode: Mapped[str] = mapped_column(String(20), default="hybrid")
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow)
