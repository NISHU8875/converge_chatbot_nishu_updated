from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.connection import get_db
from app.db.repositories.session_repo import get_user_sessions
from app.db.repositories.user_repo import get_or_create_user
from app.schemas.chat import SessionSummary
from app.schemas.user import UserLoginRequest, UserLoginResponse

router = APIRouter(prefix="/users", tags=["users"])


@router.post("/login", response_model=UserLoginResponse)
async def login(body: UserLoginRequest, db: AsyncSession = Depends(get_db)):
    user, is_new = await get_or_create_user(db, body.display_id)
    return UserLoginResponse(
        user_uuid=str(user.id),
        display_id=user.display_id,
        is_new=is_new,
    )


@router.get("/{user_uuid}/sessions", response_model=list[SessionSummary])
async def list_sessions(user_uuid: str, db: AsyncSession = Depends(get_db)):
    import uuid as _uuid
    try:
        uid = _uuid.UUID(user_uuid)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user_uuid")

    sessions = await get_user_sessions(db, uid)
    return [
        SessionSummary(
            session_id=str(s.id),
            title=s.title,
            created_at=s.created_at.isoformat(),
            last_active=s.last_active.isoformat(),
        )
        for s in sessions
    ]
