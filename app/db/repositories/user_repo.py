import hashlib
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User


def _display_id_to_uuid(display_id: str) -> uuid.UUID:
    """Deterministic UUID from display_id via SHA-256."""
    digest = hashlib.sha256(display_id.strip().lower().encode()).hexdigest()
    return uuid.UUID(digest[:32])


async def get_or_create_user(
    db: AsyncSession, display_id: str
) -> tuple[User, bool]:
    """Return (user, is_new). is_new=True if the user was just created."""
    user_id = _display_id_to_uuid(display_id)
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user:
        return user, False

    user = User(id=user_id, display_id=display_id.strip())
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user, True
