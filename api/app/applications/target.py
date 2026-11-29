"""How history reads and writes a pipeline card, so that every change can be undone.

A card is never really deleted: "does not exist" is a flag, so that undo brings back its
rounds, notes and offer, and history stays true.
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.models import Application
from app.applications.values import ApplicationValues
from app.core.errors import AppError
from app.history.snapshot import Snapshot, not_found
from app.jobs.models import Job
from app.users import repository as users

# The columns history may set. "exists" is the opposite of `removed`.
COLUMNS = tuple(name for name in ApplicationValues.model_fields if name != "exists")
JSON_COLUMNS = ("rounds", "offer", "followup")


async def row(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID
) -> Application | None:
    statement = select(Application).where(
        Application.user_id == user_id, Application.id == application_id
    )
    return (await db.scalars(statement.with_for_update())).one_or_none()


async def of_job(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> Application | None:
    """The card to show for a job: the open one, or else the newest closed one."""
    statement = (
        select(Application)
        .where(
            Application.user_id == user_id,
            Application.job_id == job_id,
            Application.removed.is_(False),
        )
        .order_by(Application.stage == "closed", Application.created_at.desc(), Application.id)
        .limit(1)
    )
    return (await db.scalars(statement)).first()


def values_of(found: Application) -> dict[str, Any]:
    values = {name: getattr(found, name) for name in COLUMNS}
    return ApplicationValues(exists=not found.removed, **values).model_dump(mode="json")


async def sync_saved(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, saved: bool) -> None:
    """A saved job has a card in the Saved column. Unsaving takes the card away only while
    nothing has been written on it."""
    cards = (
        await db.scalars(
            select(Application)
            .where(Application.user_id == user_id, Application.job_id == job_id)
            .order_by(Application.created_at.desc())
        )
    ).all()
    shown = [card for card in cards if not card.removed]
    if saved and not shown:
        untouched = next((card for card in cards if card.stage == "saved"), None)
        if untouched is None:
            db.add(Application(user_id=user_id, job_id=job_id, stage="saved"))
        else:
            untouched.removed = False
            untouched.version += 1
    elif not saved:
        for card in shown:
            if card.stage == "saved" and not card.notes and not card.rounds:
                card.removed = True
                card.version += 1
    await db.flush()


class ApplicationTarget:
    """The target id is the card's id."""

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        if await users.get(db, user_id, lock=True) is None:
            raise not_found()
        found = await row(db, user_id, target_id)
        if found is None:
            return Snapshot(ApplicationValues().model_dump(mode="json"), 0)
        return Snapshot(values_of(found), found.version)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        wanted = ApplicationValues.model_validate(values)
        given = wanted.model_fields_set
        found = await row(db, user_id, target_id)
        if found is None:
            if not wanted.exists:
                return
            if wanted.job_id is None or await db.get(Job, wanted.job_id) is None:
                raise not_found()
            found = Application(id=target_id, user_id=user_id, job_id=wanted.job_id, version=0)
            db.add(found)
        for name in COLUMNS:
            if name not in given:
                continue
            value = getattr(wanted, name)
            if name in JSON_COLUMNS and value is not None:
                dumped = wanted.model_dump(mode="json", include={name})
                value = dumped[name]
            if name in ("stage_at", "job_id") and value is None:
                continue
            setattr(found, name, value)
        if "exists" in given:
            found.removed = not wanted.exists
        found.version = (found.version or 0) + 1
        if not found.removed and found.stage != "closed":
            await _only_open(db, found)
        await db.flush()


async def _only_open(db: AsyncSession, card: Application) -> None:
    """One open card a job: bringing an old one back must not make a second."""
    with db.no_autoflush:
        other = await db.scalar(
            select(Application.id).where(
                Application.user_id == card.user_id,
                Application.job_id == card.job_id,
                Application.id != card.id,
                Application.removed.is_(False),
                Application.stage != "closed",
            )
        )
    if other is not None:
        raise AppError(
            "second_application",
            "There is already an open application for this job. Close or delete it first.",
            status_code=409,
        )
