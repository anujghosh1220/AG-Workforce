from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner
from app.brain.service import BrainService
from app.core.database import get_db
from app.models.users import User

router = APIRouter(prefix="/api/founder", tags=["founder"])


class FounderNote(BaseModel):
    kind: str = "preference"   # goal | preference | decision | instruction
    subject_key: str
    title: str = ""
    content: str


@router.get("/context")
async def founder_context(user: User = Depends(owner),
                          db: AsyncSession = Depends(get_db)):
    """Everything the founder has explicitly recorded about themselves/org."""
    svc = BrainService(db)
    kinds = ["goal", "preference", "decision", "project", "client", "instruction"]
    out = {}
    for k in kinds:
        hits = await svc.search(user.id, kind=k, limit=50)
        out[k] = [
            {"id": r.id, "subject_key": r.subject_key, "title": r.title,
             "content": r.content, "created_at": r.created_at}
            for r, _s in hits
        ]
    return {"context": out, "username": user.username}


@router.post("/context")
async def add_founder_note(body: FounderNote,
                           user: User = Depends(owner),
                           db: AsyncSession = Depends(get_db)):
    rec = await BrainService(db).write(
        user_id=user.id, kind=body.kind, subject_key=body.subject_key,
        title=body.title, content=body.content,
        classification="CONFIRMED", source_agent="founder", confidence=1.0,
    )
    await db.commit()
    return {"id": rec.id}


@router.delete("/context/{record_id}")
async def delete_founder_note(record_id: int,
                              user: User = Depends(owner),
                              db: AsyncSession = Depends(get_db)):
    from app.models.brain import BrainRecord
    rec = await db.get(BrainRecord, record_id)
    if rec and rec.user_id == user.id:
        await db.delete(rec)
        await db.commit()
        return {"deleted": True}
    return {"deleted": False}
