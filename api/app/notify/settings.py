"""Which alerts the owner wants, and when (FR-091, D-013). Changes can be undone."""

import uuid
from datetime import datetime, time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import IST
from app.history.snapshot import Snapshot, not_found
from app.user_settings.models import UserSettings
from app.users import repository as users

CLOCK = r"^([01]\d|2[0-3]):[0-5]\d$"


class AlertValues(BaseModel):
    """The defaults of D-013."""

    model_config = ConfigDict(extra="forbid")

    new_job: bool = True
    brief: bool = True
    quiet: bool = True
    quiet_start: str = Field(default="22:00", pattern=CLOCK)
    quiet_end: str = Field(default="07:00", pattern=CLOCK)
    max_per_day: int = Field(default=5, ge=1, le=20)


def values_of(stored: UserSettings | None) -> AlertValues:
    return AlertValues.model_validate((stored.alerts if stored else None) or {})


async def current(db: AsyncSession, user_id: uuid.UUID) -> AlertValues:
    return values_of(await db.get(UserSettings, user_id))


def _clock(text: str) -> time:
    hour, minute = text.split(":")
    return time(int(hour), int(minute))


def is_quiet(values: AlertValues, now: datetime) -> bool:
    """Whether `now` falls in the quiet hours, in India time. Hours may pass midnight."""
    if not values.quiet:
        return False
    start, end = _clock(values.quiet_start), _clock(values.quiet_end)
    moment = now.astimezone(IST).time()
    if start == end:
        return False
    if start < end:
        return start <= moment < end
    return moment >= start or moment < end


class AlertsTarget:
    """The target id is the owner's own id."""

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        if target_id != user_id or await users.get(db, user_id, lock=True) is None:
            raise not_found()
        stored = await db.get(UserSettings, user_id)
        return Snapshot(values_of(stored).model_dump(), stored.version if stored else 0)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        if target_id != user_id:
            raise not_found()
        wanted = AlertValues.model_validate(values)
        stored = await db.get(UserSettings, user_id)
        if stored is None:
            stored = UserSettings(user_id=user_id, safety_rules={}, version=0)
            db.add(stored)
        stored.alerts = wanted.model_dump()
        stored.version += 1
        await db.flush()
