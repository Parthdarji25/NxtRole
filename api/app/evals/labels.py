"""The owner's "Good fit" and "Not a fit" labels, with undo (FR-069)."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.history.snapshot import Snapshot, not_found
from app.jobs.models import Job
from app.matching.models import EvalLabel
from app.users import repository as users

Label = Literal["good", "not_for_me"]


class LabelValues(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # None: not labelled.
    label: Label | None = None


async def of(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> EvalLabel | None:
    statement = select(EvalLabel).where(EvalLabel.user_id == user_id, EvalLabel.job_id == job_id)
    return (await db.scalars(statement)).one_or_none()


class LabelTarget:
    """The target id is the job's id."""

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        if await users.get(db, user_id, lock=True) is None or await db.get(Job, target_id) is None:
            raise not_found()
        stored = await of(db, user_id, target_id)
        return Snapshot({"label": stored.label if stored else None}, 0)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        wanted = LabelValues.model_validate(values).label
        stored = await of(db, user_id, target_id)
        if wanted is None:
            if stored is not None:
                await db.delete(stored)
        elif stored is None:
            db.add(EvalLabel(user_id=user_id, job_id=target_id, label=wanted))
        else:
            stored.label = wanted
        await db.flush()
