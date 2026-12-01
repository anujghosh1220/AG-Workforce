"""Generated outputs — documents, drafts and reports produced by agents.

Two backing stores, both inspectable by the founder:
- files under OUTPUT_DIR (markdown/text written by the save_output tool)
- Brain records with output kinds (email-draft, report, output, proposal…)

Nothing here sends, publishes or commits anything externally — every artifact
is a draft for founder review.
"""
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.brain import BrainRecord

OUTPUT_KINDS = {"output", "email-draft", "report", "proposal", "draft"}


def output_dir() -> Path:
    d = Path(get_settings().output_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _slug(text: str, maxlen: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s or "document")[:maxlen]


async def save_document(
    db: AsyncSession,
    *,
    user_id: int,
    title: str,
    content: str,
    kind: str = "output",
    source_agent: str = "",
    mission_id: int | None = None,
    fmt: str = "md",
) -> dict:
    """Persist a generated document: file on disk + Brain record for search."""
    from app.brain.service import BrainService

    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    fmt = (fmt or "md").lstrip(".").lower()
    if fmt not in ("md", "markdown", "txt"):
        fmt = "md"
    # Microsecond timestamp + short uuid: same-title saves in the same second
    # must never overwrite each other.
    filename = f"{_slug(title)}-{ts}-{uuid.uuid4().hex[:6]}.{fmt}"
    # All output writes go through the storage abstraction — filename
    # safety, containment and the 2 MB cap are enforced there.
    from app.services.storage import get_storage
    path = get_storage().write(filename, content)

    rec = await BrainService(db).write(
        user_id=user_id, kind=kind if kind in OUTPUT_KINDS else "output",
        subject_key=f"output-{filename}", title=title[:300],
        content=content[:12000], classification="REPORTED",
        source_agent=source_agent, source_ref=f"file:{filename}",
        mission_id=mission_id, confidence=0.8,
    )
    return {"filename": filename, "path": str(path), "record_id": rec.id,
            "bytes": len(content.encode("utf-8"))}


def list_files() -> list[dict]:
    d = output_dir()
    files = []
    for p in sorted(d.iterdir(), key=lambda x: x.stat().st_mtime,
                    reverse=True)[:500]:
        if p.is_file() and not p.is_symlink() and not p.name.startswith("."):
            st = p.stat()
            files.append({
                "name": p.name, "size": st.st_size,
                "modified": datetime.fromtimestamp(
                    st.st_mtime, tz=timezone.utc).isoformat(),
            })
    return files


def read_file(name: str, max_chars: int = 60000) -> str | None:
    """Read an output file. Returns None for missing/unsafe names."""
    from app.services.storage import StorageError, get_storage
    try:
        content = get_storage().read(name)
    except StorageError:
        return None
    return content[:max_chars] if content is not None else None


async def list_documents(db: AsyncSession, user_id: int) -> dict:
    """All generated artifacts: brain-tracked documents + loose files."""
    stmt = (select(BrainRecord)
            .where(BrainRecord.user_id == user_id,
                   BrainRecord.kind.in_(list(OUTPUT_KINDS)),
                   BrainRecord.archived.is_(False))
            .order_by(BrainRecord.created_at.desc()).limit(200))
    recs = (await db.execute(stmt)).scalars().all()
    return {
        "documents": [{
            "id": r.id, "kind": r.kind, "title": r.title or r.subject_key,
            "content": r.content[:2000], "source_agent": r.source_agent,
            "source_ref": r.source_ref, "classification": r.classification,
            "mission_id": r.mission_id, "created_at": r.created_at,
            "verified": r.verified,
        } for r in recs],
        "files": list_files(),
    }
