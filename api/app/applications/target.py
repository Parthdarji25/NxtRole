"""How history reads and writes an application, so that "I applied" can be undone."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.models import Application
from app.history.snapshot import Snapshot, not_found
from app.jobs.models import Job
from app.users import repository as users

Stage = Literal["saved", "applied", "interview", "offer", "closed"]


class ApplicationValues(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exists: bool
    stage: Stage = "applied"
    applied_at: datetime | None = None


async def of(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> Application | None:
    statement = select(Application).where(
        Application.user_id == user_id, Application.job_id == job_id
    )
    return (await db.scalars(statement)).one_or_none()


class ApplicationTarget:
    """The target id is the job's id: one application per job."""

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        if await users.get(db, user_id, lock=True) is None or await db.get(Job, target_id) is None:
            raise not_found()
        found = await of(db, user_id, target_id)
        values = ApplicationValues(
            exists=found is not None,
            stage=found.stage if found else "applied",
            applied_at=found.applied_at if found else None,
        )
        return Snapshot(values.model_dump(mode="json"), found.version if found else 0)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        wanted = ApplicationValues.model_validate(values)
        found = await of(db, user_id, target_id)
        if not wanted.exists:
            if found is not None:
                await db.delete(found)
        else:
            if found is None:
                found = Application(user_id=user_id, job_id=target_id, version=0)
                db.add(found)
            found.stage = wanted.stage
            found.applied_at = wanted.applied_at
            found.version = (found.version or 0) + 1
        await db.flush()
