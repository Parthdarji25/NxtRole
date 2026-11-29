"""How history reads and writes the interview log. "Does not exist" is a flag, so that
undo brings back the questions with it."""

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.history.snapshot import Snapshot, not_found
from app.progress.models import InterviewLog, InterviewQuestion
from app.users import repository as users

Outcome = Literal["waiting", "upcoming", "cleared", "rejected"]
Short = Annotated[str, Field(max_length=200)]
Long = Annotated[str, Field(max_length=4_000)]


class LogValues(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exists: bool = False
    company: Short = ""
    role: Short = ""
    held_on: date | None = None
    round: Short = ""
    outcome: Outcome = "waiting"
    feedback: Long = ""


class QuestionValues(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Long = ""
    better: Long = ""
    improve: Long = ""
    topic: Short = ""
    improved: bool = False


class AnswerKept(BaseModel):
    """What keeping an AI suggestion sets."""

    model_config = ConfigDict(extra="forbid")

    better: Long
    improve: Long
    topic: Short


async def log_row(db: AsyncSession, user_id: uuid.UUID, log_id: uuid.UUID) -> InterviewLog | None:
    statement = select(InterviewLog).where(
        InterviewLog.user_id == user_id, InterviewLog.id == log_id
    )
    return (await db.scalars(statement.with_for_update())).one_or_none()


class InterviewLogTarget:
    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        if await users.get(db, user_id, lock=True) is None:
            raise not_found()
        found = await log_row(db, user_id, target_id)
        if found is None:
            return Snapshot(LogValues().model_dump(mode="json"), 0)
        values = {name: getattr(found, name) for name in LogValues.model_fields if name != "exists"}
        return Snapshot(
            LogValues(exists=not found.removed, **values).model_dump(mode="json"), found.version
        )

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        wanted = LogValues.model_validate(values)
        given = wanted.model_fields_set
        found = await log_row(db, user_id, target_id)
        if found is None:
            if not wanted.exists or wanted.held_on is None:
                return
            # The outcome is set here too: a change leaves out what is already the default.
            found = InterviewLog(
                id=target_id,
                user_id=user_id,
                held_on=wanted.held_on,
                outcome=wanted.outcome,
                version=0,
            )
            db.add(found)
        for name in given - {"exists"}:
            value = getattr(wanted, name)
            if value is not None:
                setattr(found, name, value)
        if "exists" in given:
            found.removed = not wanted.exists
        found.version = (found.version or 0) + 1
        await db.flush()


class InterviewQuestionTarget:
    async def _row(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID
    ) -> InterviewQuestion:
        statement = select(InterviewQuestion).where(
            InterviewQuestion.user_id == user_id, InterviewQuestion.id == target_id
        )
        found = (await db.scalars(statement.with_for_update())).one_or_none()
        if found is None:
            raise not_found()
        return found

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        found = await self._row(db, user_id, target_id)
        values = {name: getattr(found, name) for name in QuestionValues.model_fields}
        return Snapshot(QuestionValues(**values).model_dump(mode="json"), found.version)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        wanted = QuestionValues.model_validate(values)
        found = await self._row(db, user_id, target_id)
        for name in wanted.model_fields_set:
            setattr(found, name, getattr(wanted, name))
        found.version += 1
        await db.flush()
