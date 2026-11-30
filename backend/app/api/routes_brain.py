from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner
from app.brain.service import BrainService
from app.core.database import get_db
from app.models.brain import BrainRecord
from app.models.users import User

router = APIRouter(prefix="/api/brain", tags=["brain"])


class RecordIn(BaseModel):
    kind: str = "fact"
    subject_key: str
    title: str = ""
    content: str
    classification: str = "CONFIRMED"  # founder writes default to CONFIRMED
    confidence: float = 1.0
    structured: dict | None = None
    link_to: int | None = None
    relation: str = "related"


class RecordPatch(BaseModel):
    content: str | None = None
    title: str | None = None
    classification: str | None = None
    confidence: float | None = None
    structured: dict | None = None


def _rec_out(r: BrainRecord) -> dict:
    return {
        "id": r.id, "kind": r.kind, "subject_key": r.subject_key,
        "title": r.title, "content": r.content, "structured": r.structured,
        "classification": r.classification, "source_agent": r.source_agent,
        "source_ref": r.source_ref, "confidence": r.confidence,
        "mission_id": r.mission_id, "pending_approval": r.pending_approval,
        "verified": r.verified, "archived": r.archived,
        "superseded_by": r.superseded_by,
        "has_embedding": bool(r.embedding),
        "created_at": r.created_at, "updated_at": r.updated_at,
    }


@router.get("/records")
async def list_records(kind: str = "", q: str = "", mode: str = "hybrid",
                       include_archived: bool = False, limit: int = 50,
                       user: User = Depends(owner),
                       db: AsyncSession = Depends(get_db)):
    svc = BrainService(db)
    hits = await svc.search(
        user.id, query=q, kind=kind, mode=mode, limit=min(max(limit, 1), 200),
        include_archived=include_archived,
    )
    return {"records": [{**_rec_out(r), "score": round(s, 3)} for r, s in hits]}


@router.get("/records/{record_id}")
async def get_record(record_id: int, user: User = Depends(owner),
                     db: AsyncSession = Depends(get_db)):
    svc = BrainService(db)
    r = await svc.get(user.id, record_id)
    if not r:
        raise HTTPException(404, "Record not found")
    links = await svc.links_for(user.id, record_id)
    return {"record": _rec_out(r), "links": [
        {"id": l.id, "from": l.from_record_id, "to": l.to_record_id,
         "relation": l.relation} for l in links]}


@router.post("/records")
async def create_record(body: RecordIn, user: User = Depends(owner),
                        db: AsyncSession = Depends(get_db)):
    svc = BrainService(db)
    rec = await svc.write(
        user_id=user.id, kind=body.kind, subject_key=body.subject_key,
        title=body.title, content=body.content,
        classification=body.classification, source_agent="founder",
        confidence=body.confidence, structured=body.structured,
    )
    if body.link_to and rec:
        await svc.link(user.id, rec.id, body.link_to, body.relation)
    await db.commit()
    return {"record": _rec_out(rec)}


@router.patch("/records/{record_id}")
async def update_record(record_id: int, body: RecordPatch,
                        user: User = Depends(owner),
                        db: AsyncSession = Depends(get_db)):
    svc = BrainService(db)
    rec = await svc.update(
        user.id, record_id, content=body.content, title=body.title,
        classification=body.classification, confidence=body.confidence,
        structured=body.structured, source_agent="founder",
    )
    if not rec:
        raise HTTPException(404, "Record not found")
    await db.commit()
    return {"record": _rec_out(rec)}


@router.delete("/records/{record_id}")
async def delete_record(record_id: int, user: User = Depends(owner),
                        db: AsyncSession = Depends(get_db)):
    ok = await BrainService(db).delete(user.id, record_id)
    if not ok:
        raise HTTPException(404, "Record not found")
    await db.commit()
    return {"deleted": True}


@router.post("/records/{record_id}/archive")
async def archive_record(record_id: int, archived: bool = True,
                         user: User = Depends(owner),
                         db: AsyncSession = Depends(get_db)):
    rec = await BrainService(db).archive(user.id, record_id, archived)
    if not rec:
        raise HTTPException(404, "Record not found")
    await db.commit()
    return {"record": _rec_out(rec)}


@router.post("/records/{record_id}/verify")
async def verify_record(record_id: int, user: User = Depends(owner),
                        db: AsyncSession = Depends(get_db)):
    rec = await BrainService(db).verify(user.id, record_id)
    if not rec:
        raise HTTPException(404, "Record not found")
    await db.commit()
    return {"record": _rec_out(rec)}


@router.post("/records/{record_id}/supersede")
async def supersede_record(record_id: int, body: dict,
                           user: User = Depends(owner),
                           db: AsyncSession = Depends(get_db)):
    new_id = body.get("new_id")
    try:
        new_id = int(new_id)
    except (TypeError, ValueError):
        raise HTTPException(400, "new_id must be an integer")
    ok = await BrainService(db).supersede(user.id, record_id, new_id)
    if not ok:
        raise HTTPException(404, "Record(s) not found")
    await db.commit()
    return {"superseded": True}


@router.get("/records/{record_id}/related")
async def related_records(record_id: int, user: User = Depends(owner),
                          db: AsyncSession = Depends(get_db)):
    return {"related": await BrainService(db).related(user.id, record_id)}


@router.get("/graph")
async def brain_graph(limit: int = 300, user: User = Depends(owner),
                      db: AsyncSession = Depends(get_db)):
    return await BrainService(db).graph(user.id, limit=min(max(limit, 1), 500))


@router.get("/search")
async def search(q: str = "", kind: str = "", mode: str = "hybrid",
                 limit: int = 20, user: User = Depends(owner),
                 db: AsyncSession = Depends(get_db)):
    hits = await BrainService(db).search(
        user.id, query=q, kind=kind, mode=mode, limit=min(max(limit, 1), 50))
    return {"records": [{**_rec_out(r), "score": round(s, 3)} for r, s in hits]}


@router.get("/pending")
async def pending(user: User = Depends(owner),
                  db: AsyncSession = Depends(get_db)):
    rows = await BrainService(db).pending_approvals(user.id)
    return {"records": [_rec_out(r) for r in rows]}


@router.post("/records/{record_id}/confirm")
async def confirm_record(record_id: int, user: User = Depends(owner),
                         db: AsyncSession = Depends(get_db)):
    rec = await BrainService(db).verify(user.id, record_id)
    if not rec:
        raise HTTPException(404, "Record not found")
    await db.commit()
    return {"record": _rec_out(rec)}


@router.get("/recalls")
async def recalls(task_id: int | None = None, agent_id: str = "",
                  limit: int = 100, user: User = Depends(owner),
                  db: AsyncSession = Depends(get_db)):
    svc = BrainService(db)
    rows = await svc.recalls(user.id, task_id=task_id, agent_id=agent_id,
                             limit=min(max(limit, 1), 300))
    # hydrate record titles
    out = []
    for rc in rows:
        rec = await svc.get(user.id, rc.record_id)
        out.append({
            "id": rc.id, "task_id": rc.task_id, "mission_id": rc.mission_id,
            "agent_id": rc.agent_id, "record_id": rc.record_id,
            "score": rc.score, "mode": rc.mode, "created_at": rc.created_at,
            "record": _rec_out(rec) if rec else None,
        })
    return {"recalls": out}


@router.get("/embeddings/status")
async def embedding_status(user: User = Depends(owner),
                           db: AsyncSession = Depends(get_db)):
    return await BrainService(db).embedding_status(user.id)


@router.post("/embeddings/rebuild")
async def rebuild_embeddings(limit: int = 200,
                             user: User = Depends(owner),
                             db: AsyncSession = Depends(get_db)):
    result = await BrainService(db).rebuild_embeddings(user.id, limit=min(max(limit, 1), 500))
    await db.commit()
    return result


@router.get("/stats")
async def brain_stats(user: User = Depends(owner),
                      db: AsyncSession = Depends(get_db)):
    from sqlalchemy import func, select as sel
    from app.models.brain import BrainLink, MemoryRecall
    base = sel(func.count(BrainRecord.id)).where(BrainRecord.user_id == user.id)
    total = (await db.execute(base)).scalar_one()
    by_kind = dict((await db.execute(
        sel(BrainRecord.kind, func.count()).where(BrainRecord.user_id == user.id)
        .group_by(BrainRecord.kind))).all())
    by_class = dict((await db.execute(
        sel(BrainRecord.classification, func.count()).where(BrainRecord.user_id == user.id)
        .group_by(BrainRecord.classification))).all())
    links = (await db.execute(
        sel(func.count(BrainLink.id)).where(BrainLink.user_id == user.id)
    )).scalar_one()
    recalls = (await db.execute(
        sel(func.count(MemoryRecall.id)).where(MemoryRecall.user_id == user.id)
    )).scalar_one()
    return {"total": total, "by_kind": by_kind, "by_classification": by_class,
            "links": links, "recalls": recalls,
            "embeddings": await BrainService(db).embedding_status(user.id)}
