"""What AI calls about the owner need: their approved profile, and what to hide."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.privacy import Identity
from app.files.models import File
from app.profile.models import ProfileVersion
from app.users import repository as users


async def approved_profile(db: AsyncSession, user_id: uuid.UUID) -> ProfileVersion | None:
    statement = select(ProfileVersion).where(
        ProfileVersion.user_id == user_id, ProfileVersion.status == "approved"
    )
    return (await db.scalars(statement)).one_or_none()


async def identity_of(
    db: AsyncSession, user_id: uuid.UUID, profile: ProfileVersion | None = None
) -> Identity:
    """What the owner confirmed should be hidden, from the resume of this profile, or else
    the newest one; with only the account's name and email when there is none."""
    source = profile.source_file_id if profile is not None else None
    newest = File.created_at.desc()
    order = (File.id != source, newest) if source is not None else (newest,)
    found = (
        await db.scalars(
            select(File)
            .where(File.user_id == user_id, File.hidden_identity.is_not(None))
            .order_by(*order)
            .limit(1)
        )
    ).first()
    if found is not None and found.hidden_identity is not None:
        return Identity.model_validate(found.hidden_identity)
    user = await users.get(db, user_id)
    assert user is not None  # noqa: S101  (signed in as this user)
    name = (user.display_name or "").strip()
    if len(name) < 2:
        name = user.email.split("@")[0] if len(user.email.split("@")[0]) >= 2 else user.email
    return Identity(name=name[:80], emails=[user.email])
