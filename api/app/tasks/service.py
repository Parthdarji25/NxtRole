"""The owner's own list: what the coach suggested and what they plan to learn."""

import uuid
from collections.abc import Sequence
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.history import service as history
from app.history.models import Event
from app.history.snapshot import not_found
from app.tasks.models import Task


async def with_key(db: AsyncSession, user_id: uuid.UUID, key: str) -> Task | None:
    statement = select(Task).where(Task.user_id == user_id, Task.key == key)
    return (await db.scalars(statement)).one_or_none()


async def planned(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Task]:
    """The tasks on the list, by key."""
    statement = select(Task).where(Task.user_id == user_id, Task.removed.is_(False))
    return {task.key: task for task in (await db.scalars(statement)).all()}


async def plan(
    db: AsyncSession,
    user_id: uuid.UUID,
    kind: str,
    key: str,
    title: str,
    due_on: date | None,
    wanted: bool,
) -> tuple[Event | None, uuid.UUID]:
    """Puts something on the list, or takes it off. Asking twice changes nothing."""
    found = await with_key(db, user_id, key)
    task_id = found.id if found else uuid.uuid4()
    values: dict[str, object] = {"exists": wanted}
    if wanted:
        values |= {"title": title, "due_on": due_on, "done": False}
        if found is None:
            values |= {"kind": kind, "key": key}
    elif found is None:
        return None, task_id
    event = await history.apply_change(db, user_id, "task", task_id, values, expected_version=None)
    return event, task_id


async def set_done(
    db: AsyncSession, user_id: uuid.UUID, task_id: uuid.UUID, done: bool, version: int
) -> Event | None:
    found = await db.get(Task, task_id)
    if found is None or found.user_id != user_id or found.removed:
        raise not_found()
    return await history.apply_change(
        db, user_id, "task", task_id, {"done": done}, expected_version=version
    )


async def between(db: AsyncSession, user_id: uuid.UUID, first: date, last: date) -> Sequence[Task]:
    statement = (
        select(Task)
        .where(
            Task.user_id == user_id,
            Task.removed.is_(False),
            Task.due_on.between(first, last),
        )
        .order_by(Task.due_on, Task.created_at, Task.id)
    )
    return (await db.scalars(statement)).all()
