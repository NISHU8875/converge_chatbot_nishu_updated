import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message


async def save_message(
    db: AsyncSession,
    session_id: uuid.UUID,
    role: str,
    content: str,
    citations: list | None = None,
    artifact_paths: list | None = None,
    tool_calls: list | None = None,
) -> Message:
    msg = Message(
        session_id=session_id,
        role=role,
        content=content,
        citations=citations or [],
        artifact_paths=artifact_paths or [],
        tool_calls=tool_calls or [],
    )
    db.add(msg)
    await db.commit()
    await db.refresh(msg)
    return msg


async def get_session_messages(
    db: AsyncSession, session_id: uuid.UUID, limit: int = 50
) -> list[Message]:
    result = await db.execute(
        select(Message)
        .where(Message.session_id == session_id)
        .order_by(Message.created_at.asc())
        .limit(limit)
    )
    return list(result.scalars().all())
