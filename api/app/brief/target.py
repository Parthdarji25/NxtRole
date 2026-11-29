"""How history reads and writes what was set aside from a brief, so it can be undone."""

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.brief.models import Brief
from app.history.snapshot import Snapshot, not_found
from app.jobs.state import SkipReason


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(max_length=36)
    reason: SkipReason | None = None


class DismissalValues(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dismissed: list[Entry] = Field(max_length=100)


class DismissalTarget:
    """The target id is the brief's id."""

    async def _brief(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Brief:
        statement = (
            select(Brief).where(Brief.user_id == user_id, Brief.id == target_id).with_for_update()
        )
        found = (await db.scalars(statement)).one_or_none()
        if found is None:
            raise not_found()
        return found

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        found = await self._brief(db, user_id, target_id)
        return Snapshot({"dismissed": found.dismissed}, found.version)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        found = await self._brief(db, user_id, target_id)
        found.dismissed = DismissalValues.model_validate(values).model_dump()["dismissed"]
        found.version += 1
        await db.flush()
