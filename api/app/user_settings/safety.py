"""Settings > Safety rules: which trust warnings hide a job and which only warn (FR-060)."""

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.history.snapshot import Snapshot, not_found
from app.user_settings.models import UserSettings
from app.users import repository as users

Action = Literal["hide", "warn"]
RuleName = Literal["asks_for_money", "messaging_only", "pay_far_above", "free_email"]

# Rule -> (its words in Settings, what happens unless the owner chooses otherwise).
SAFETY_RULES: dict[RuleName, tuple[str, Action]] = {
    "asks_for_money": ("Asks for any fee or deposit", "hide"),
    "messaging_only": ("Contact only on personal WhatsApp", "hide"),
    "pay_far_above": ("Pay far above normal for the role", "warn"),
    "free_email": ("Recruiter uses a free email address", "warn"),
}


def hiding_statuses(rule: str) -> tuple[str, ...]:
    """Which results of a rule "hide" applies to. A company post that also mentions
    WhatsApp is only warned about: the choice is about posts whose *only* contact it is."""
    return ("fail",) if rule == "messaging_only" else ("warn", "fail")


class SafetyValues(BaseModel):
    """All four choices, as history keeps them."""

    model_config = ConfigDict(extra="forbid")

    asks_for_money: Action
    messaging_only: Action
    pay_far_above: Action
    free_email: Action


class SaveSafety(SafetyValues):
    version: int = Field(ge=0)


async def row(db: AsyncSession, user_id: uuid.UUID) -> UserSettings | None:
    return await db.get(UserSettings, user_id)


def values_of(stored: UserSettings | None) -> SafetyValues:
    chosen = stored.safety_rules if stored else {}
    return SafetyValues.model_validate(
        {rule: chosen.get(rule, default) for rule, (_, default) in SAFETY_RULES.items()}
    )


async def hidden_rules(db: AsyncSession, user_id: uuid.UUID) -> list[str]:
    values = values_of(await row(db, user_id)).model_dump()
    return [rule for rule, action in values.items() if action == "hide"]


class SafetyTarget:
    """The target id is the user's own id."""

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        if target_id != user_id or await users.get(db, user_id, lock=True) is None:
            raise not_found()
        stored = await row(db, user_id)
        return Snapshot(values_of(stored).model_dump(), stored.version if stored else 0)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        if target_id != user_id:
            raise not_found()
        stored = await row(db, user_id)
        if stored is None:
            stored = UserSettings(user_id=user_id, safety_rules={}, version=0)
            db.add(stored)
        stored.safety_rules = {**stored.safety_rules, **values}
        stored.version += 1
        await db.flush()
