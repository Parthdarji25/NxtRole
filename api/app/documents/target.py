"""How history reads and writes a draft, so that approving, editing and deleting can be
undone. Versions are only added; history changes which one is shown."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.models import Document
from app.history.snapshot import Snapshot, not_found
from app.users import repository as users

Status = Literal["making", "draft", "approved", "sent", "failed"]
Tone = Literal["warm", "formal", "brief"]


class DocumentValues(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exists: bool = False
    status: Status = "draft"
    current: int = 1
    tone: Tone = "warm"


async def row(db: AsyncSession, user_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
    statement = select(Document).where(Document.user_id == user_id, Document.id == document_id)
    return (await db.scalars(statement.with_for_update())).one_or_none()


class DocumentTarget:
    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        if await users.get(db, user_id, lock=True) is None:
            raise not_found()
        found = await row(db, user_id, target_id)
        if found is None:
            raise not_found()
        values = DocumentValues(
            exists=not found.removed,
            status=found.status,
            current=found.current,
            tone=found.tone,
        )
        return Snapshot(values.model_dump(mode="json"), found.version)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        wanted = DocumentValues.model_validate(values)
        found = await row(db, user_id, target_id)
        if found is None:
            raise not_found()
        for name in wanted.model_fields_set - {"exists"}:
            setattr(found, name, getattr(wanted, name))
        if "exists" in wanted.model_fields_set:
            found.removed = not wanted.exists
        found.version += 1
        await db.flush()
