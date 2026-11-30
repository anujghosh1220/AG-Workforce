"""Outputs — central document/draft/report area (Phase 9 deliverables)."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owner
from app.core.database import get_db
from app.models.users import User
from app.services.outputs import list_documents, read_file

router = APIRouter(prefix="/api/outputs", tags=["outputs"])


@router.get("")
async def list_outputs(user: User = Depends(owner),
                       db: AsyncSession = Depends(get_db)):
    return await list_documents(db, user.id)


@router.get("/file/{filename}")
async def get_output_file(filename: str, user: User = Depends(owner)):
    content = read_file(filename)
    if content is None:
        raise HTTPException(404, "file not found")
    return PlainTextResponse(content, media_type="text/plain; charset=utf-8")
