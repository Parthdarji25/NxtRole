"""How history reads and writes that a contact was asked, so that it can be undone."""

import uuid
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.values import Moment
from app.history.snapshot import Snapshot
from app.network import service
from app.users import repository as users


class ContactValues(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asked_at: Moment | None = None
    asked_note: Annotated[str, Field(max_length=500)] = ""


class ContactTarget:
    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        await users.get(db, user_id, lock=True)
        found = await service.one(db, user_id, target_id)
        values = ContactValues(asked_at=found.asked_at, asked_note=found.asked_note)
        return Snapshot(values.model_dump(mode="json"), found.version)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        wanted = ContactValues.model_validate(values)
        found = await service.one(db, user_id, target_id)
        for name in wanted.model_fields_set:
            setattr(found, name, getattr(wanted, name))
        found.version += 1
        await db.flush()
