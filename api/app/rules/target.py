"""How the history engine reads and writes one rule, so that confirming, adding, changing and
removing can be undone (FR-074)."""

import uuid
from datetime import datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.history.snapshot import Snapshot, not_found
from app.rules import kinds, repository
from app.rules.models import Rule
from app.users import repository as users


class RuleValues(BaseModel):
    """What history keeps about a rule. `exists` false: it is not there."""

    model_config = ConfigDict(extra="forbid")

    exists: bool
    kind: kinds.Kind
    value: dict[str, Any]
    origin: Literal["you", "learned"]
    status: Literal["active", "suggested", "dismissed"]
    dismissed_until: datetime | None = None
    evidence: dict[str, Any] | None = None

    @model_validator(mode="after")
    def value_of_its_kind(self) -> Self:
        self.value = kinds.checked_value(self.kind, self.value)
        return self


def values_of(rule: Rule) -> dict[str, Any]:
    return RuleValues(
        exists=not rule.removed,
        kind=rule.kind,
        value=rule.value,
        origin=rule.origin,
        status=rule.status,
        dismissed_until=rule.dismissed_until,
        evidence=rule.evidence,
    ).model_dump(mode="json")


class RuleTarget:
    """The target id is the rule's id."""

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        if await users.get(db, user_id, lock=True) is None:
            raise not_found()
        rule = await repository.one(db, user_id, target_id)
        if rule is None:
            # Nothing is known about a rule that is not there.
            return Snapshot(dict.fromkeys(RuleValues.model_fields) | {"exists": False}, 0)
        return Snapshot(values_of(rule), rule.version)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        rule = await repository.one(db, user_id, target_id)
        if values.get("kind") is None:
            # Undoing the creation: only that it is not there is known.
            if rule is not None:
                rule.removed = True
                rule.version += 1
                await db.flush()
            return
        wanted = RuleValues.model_validate(values)
        if rule is None:
            rule = Rule(id=target_id, user_id=user_id, version=0)
            db.add(rule)
        rule.removed = not wanted.exists
        rule.kind = wanted.kind
        rule.value = wanted.value
        rule.origin = wanted.origin
        rule.status = wanted.status
        rule.dismissed_until = wanted.dismissed_until
        rule.evidence = wanted.evidence
        rule.version = (rule.version or 0) + 1
        await db.flush()
