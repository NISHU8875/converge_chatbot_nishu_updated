import uuid as _uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.connection import get_db
from app.db.repositories.message_repo import get_session_messages
from app.db.repositories.session_repo import delete_session, get_session
from app.schemas.chat import MessageRecord
from app.schemas.citation import Citation

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.get("/{session_id}/history", response_model=list[MessageRecord])
async def get_history(session_id: str, db: AsyncSession = Depends(get_db)):
    try:
        sid = _uuid.UUID(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid session_id")

    messages = await get_session_messages(db, sid)
    return [
        MessageRecord(
            id=str(m.id),
            role=m.role,
            content=m.content,
            citations=[Citation(**c) for c in (m.citations or [])],
            artifact_paths=m.artifact_paths or [],
            created_at=m.created_at.isoformat(),
        )
        for m in messages
    ]


@router.delete("/{session_id}")
async def remove_session(session_id: str, db: AsyncSession = Depends(get_db)):
    try:
        sid = _uuid.UUID(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid session_id")

    deleted = await delete_session(db, sid)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"deleted": session_id}
