"""Single-owner context. AG Workforce is a personal, localhost-only system:
there is exactly one founder. The dependency resolves that user (auto-provisioning
a founder row on a fresh database) — no passwords, no tokens, no sessions.

Network isolation is enforced separately by the local-only middleware in main.py,
so these endpoints are never reachable off-machine.
"""
from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.missions import utcnow
from app.models.users import User


async def owner(db: AsyncSession = Depends(get_db)) -> User:
    user = (await db.execute(
        select(User).order_by(User.id).limit(1)
    )).scalars().first()
    if not user:
        user = User(username="founder", password_hash="!",
                    created_at=utcnow())
        db.add(user)
        try:
            await db.commit()
        except IntegrityError:
            # Two concurrent first-requests both saw zero users — the unique
            # username constraint rejects the loser; re-select the winner.
            await db.rollback()
            user = (await db.execute(
                select(User).order_by(User.id).limit(1))).scalars().first()
        else:
            await db.refresh(user)
    return user
