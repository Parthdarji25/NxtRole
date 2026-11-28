"""Database queries about rules. Every query is limited to one user."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.rules.kinds import (
    EXCLUDE_COMPANY_TYPE,
    EXPERIENCE,
    MIN_FIXED_PAY,
    NOTICE_PERIOD,
    PLACES,
    WORK_MODES,
)
from app.rules.models import Rule

__all__ = [
    "EXCLUDE_COMPANY_TYPE",
    "EXPERIENCE",
    "MIN_FIXED_PAY",
    "NOTICE_PERIOD",
    "PLACES",
    "WORK_MODES",
    "active",
    "all_rules",
    "one",
    "set_yours",
    "yours",
]


async def all_rules(db: AsyncSession, user_id: uuid.UUID) -> Sequence[Rule]:
    statement = (
        select(Rule)
        .where(Rule.user_id == user_id, Rule.removed.is_(False))
        .order_by(Rule.kind, Rule.id)
    )
    return (await db.scalars(statement)).all()


async def active(db: AsyncSession, user_id: uuid.UUID) -> Sequence[Rule]:
    """The rules that hide jobs now: only ones the owner set or confirmed."""
    statement = (
        select(Rule)
        .where(Rule.user_id == user_id, Rule.status == "active", Rule.removed.is_(False))
        .order_by(Rule.kind, Rule.id)
    )
    return (await db.scalars(statement)).all()


async def one(db: AsyncSession, user_id: uuid.UUID, rule_id: uuid.UUID) -> Rule | None:
    """Also finds a removed rule: history reads it to undo the removal."""
    statement = select(Rule).where(Rule.user_id == user_id, Rule.id == rule_id)
    return (await db.scalars(statement)).one_or_none()


async def yours(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Rule]:
    """The rules made from the search settings, by kind."""
    statement = select(Rule).where(
        Rule.user_id == user_id,
        Rule.origin == "you",
        Rule.status == "active",
        Rule.removed.is_(False),
    )
    return {rule.kind: rule for rule in (await db.scalars(statement)).all()}


async def set_yours(
    db: AsyncSession, user_id: uuid.UUID, kind: str, value: dict[str, Any] | None
) -> None:
    """Creates, changes or removes (value None) the owner's rule of this kind."""
    existing = (await yours(db, user_id)).get(kind)
    if value is None:
        if existing is not None:
            await db.execute(delete(Rule).where(Rule.user_id == user_id, Rule.id == existing.id))
    elif existing is None:
        db.add(Rule(user_id=user_id, kind=kind, value=value, origin="you"))
    elif existing.value != value:
        existing.value = value
        existing.version += 1
    await db.flush()
