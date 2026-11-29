"""How history reads and writes a task, so that "Add to next week" can be undone."""

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.history.snapshot import Snapshot, not_found
from app.tasks.models import Task
from app.users import repository as users

Kind = Literal["coach", "learn"]


class TaskValues(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exists: bool = False
    kind: Kind = "coach"
    key: Annotated[str, Field(max_length=200)] = ""
    title: Annotated[str, Field(max_length=300)] = ""
    due_on: date | None = None
    done: bool = False


async def row(db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID) -> Task | None:
    statement = select(Task).where(Task.user_id == user_id, Task.id == task_id)
    return (await db.scalars(statement.with_for_update())).one_or_none()


class TaskTarget:
    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        if await users.get(db, user_id, lock=True) is None:
            raise not_found()
        found = await row(db, user_id, target_id)
        if found is None:
            return Snapshot(TaskValues().model_dump(mode="json"), 0)
        values = {
            name: getattr(found, name) for name in TaskValues.model_fields if name != "exists"
        }
        return Snapshot(
            TaskValues(exists=not found.removed, **values).model_dump(mode="json"), found.version
        )

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        wanted = TaskValues.model_validate(values)
        given = wanted.model_fields_set
        found = await row(db, user_id, target_id)
        if found is None:
            if not wanted.exists:
                return
            found = Task(id=target_id, user_id=user_id, kind=wanted.kind, key=wanted.key, version=0)
            db.add(found)
        for name in given - {"exists", "key"}:
            setattr(found, name, getattr(wanted, name))
        if "exists" in given:
            found.removed = not wanted.exists
        found.version = (found.version or 0) + 1
        await db.flush()
