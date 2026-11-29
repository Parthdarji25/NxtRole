"""What one person did with one job: saved, skipped with a reason, hidden or kept. Every
change goes through history, so it can be undone (FR-048, FR-057, FR-058)."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import target as applications
from app.history.snapshot import Snapshot, not_found
from app.jobs.models import Job, UserJobState
from app.users import repository as users

SkipReason = Literal["location", "pay", "company_type", "role_level", "notice_period", "other"]


class JobStateValues(BaseModel):
    model_config = ConfigDict(extra="forbid")

    saved: bool = False
    skipped: bool = False
    skip_reason: SkipReason | None = None
    hidden: bool = False
    # "you" or "trust"; learned rules arrive in Phase 7.
    hidden_by: Literal["you", "trust"] | None = None
    kept_despite_risky: bool = False


FIELDS = tuple(JobStateValues.model_fields)


async def of(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> JobStateValues:
    stored = await db.get(UserJobState, (user_id, job_id))
    if stored is None:
        return JobStateValues()
    return JobStateValues.model_validate({name: getattr(stored, name) for name in FIELDS})


class JobStateTarget:
    """The target id is the job's id."""

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        # Row-level security hides other people's jobs, so theirs "do not exist".
        if await users.get(db, user_id, lock=True) is None or await db.get(Job, target_id) is None:
            raise not_found()
        return Snapshot((await of(db, user_id, target_id)).model_dump(), 0)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        stored = await db.get(UserJobState, (user_id, target_id))
        if stored is None:
            stored = UserJobState(user_id=user_id, job_id=target_id, version=0)
            db.add(stored)
        was_saved = bool(stored.saved)
        for name in FIELDS:
            if name in values:
                setattr(stored, name, values[name])
        stored.version = (stored.version or 0) + 1
        await db.flush()
        if bool(stored.saved) != was_saved:
            # The pipeline's Saved column follows the choice, including when it is undone.
            await applications.sync_saved(db, user_id, target_id, stored.saved)
