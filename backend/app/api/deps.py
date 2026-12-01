"""Single-owner context. AG Workforce is a personal, localhost-only system:
there is exactly one founder. The dependency resolves that user (auto-provisioning
a founder row on a fresh database) — no passwords, no tokens, no sessions.

Network isolation is enforced separately by the local-only middleware in main.py,
so these endpoints are never reachable off-machine.
"""
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.models.missions import utcnow
from app.models.users import User


async def _single_owner(db: AsyncSession) -> User:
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


async def owner(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """Resolve the acting founder.

    - AUTH_ENABLED=false (default, local mode): single-owner auto-provision —
      unchanged local behaviour, loopback middleware is the guard.
    - AUTH_ENABLED=true (hosted mode): requires `Authorization: Bearer
      <session token>` from POST /api/auth/login. No token → 401.
    """
    if get_settings().auth_enabled:
        from app.core.auth import verify_session_token
        auth = request.headers.get("authorization", "")
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        uid = verify_session_token(token) if token else None
        if uid is None:
            raise HTTPException(status_code=401, detail="authentication required")
        user = await db.get(User, uid)
        if user is None:
            raise HTTPException(status_code=401, detail="unknown principal")
        return user
    return await _single_owner(db)
