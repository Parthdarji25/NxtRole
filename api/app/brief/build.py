"""Makes the day's brief from what is stored (FR-076, FR-085, FR-087).

Strong matches are open jobs scored 70 or more that appeared in the last week, not set
aside, not hidden, not risky and not applied for. Building again on the same day replaces
the list and keeps what was set aside with "Not today".
"""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.models import Application
from app.brief.models import Brief
from app.core.time import IST
from app.jobs import listing
from app.jobs.models import Job
from app.matching.models import JobScore
from app.rules import filter as rule_filter
from app.rules import repository as rules
from app.trust.models import TrustCheck
from app.user_settings import safety

STRONG = 70
RECENT = timedelta(days=7)
MOST_ITEMS = 20


def today(now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(IST).date()


async def of_day(db: AsyncSession, user_id: uuid.UUID, day: date) -> Brief | None:
    statement = select(Brief).where(Brief.user_id == user_id, Brief.day == day)
    return (await db.scalars(statement)).one_or_none()


async def latest(db: AsyncSession, user_id: uuid.UUID) -> Brief | None:
    statement = select(Brief).where(Brief.user_id == user_id).order_by(Brief.day.desc()).limit(1)
    return (await db.scalars(statement)).first()


def sent_to(user_id: uuid.UUID) -> Select[uuid.UUID]:
    """The jobs the owner has applied to. A job only saved is still worth showing."""
    return select(Application.job_id).where(
        Application.user_id == user_id,
        Application.removed.is_(False),
        Application.stage != "saved",
    )


async def matches(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> list[listing.Row]:
    hidden = await safety.hidden_rules(db, user_id)
    active = await rules.active(db, user_id)
    rule_hidden = rule_filter.hidden(user_id, active) if active else None
    statement = listing.scope(listing.base(user_id), listing.Filters(), hidden, rule_hidden)
    score = statement.selected_columns.score
    statement = (
        statement.where(
            score >= STRONG,
            Job.first_seen_at >= now - RECENT,
            TrustCheck.level.in_(("high", "check")),
            Job.id.not_in(sent_to(user_id)),
        )
        .order_by(score.desc(), listing.APPEARED.desc(), Job.id)
        .limit(MOST_ITEMS)
    )
    return [listing.Row(*found) for found in (await db.execute(statement)).all()]


async def build(db: AsyncSession, user_id: uuid.UUID, now: datetime | None = None) -> Brief:
    """The session must be signed in as the user."""
    now = now or datetime.now(UTC)
    day = today(now)
    rows = await matches(db, user_id, now)
    hidden = await safety.hidden_rules(db, user_id)
    active = await rules.active(db, user_id)
    rule_hidden = rule_filter.hidden(user_id, active) if active else None
    _, _, left_out = await listing.counts(db, user_id, listing.Filters(), hidden, now, rule_hidden)
    new_jobs = await listing.count_new(db, user_id, now - timedelta(days=1))
    waiting = await db.scalar(
        select(func.count()).where(JobScore.user_id == user_id, JobScore.score.is_(None))
    )
    stats = {
        "new_jobs": new_jobs,
        "strong": len(rows),
        "hidden_by_safety": left_out.by_safety,
        "hidden_by_rules": left_out.by_rules,
        "scores_waiting": int(waiting or 0),
    }
    items = [{"job_id": str(row.job.id), "score": row.score} for row in rows]
    found = await of_day(db, user_id, day)
    if found is None:
        found = Brief(user_id=user_id, day=day, items=items, stats=stats, made_at=now)
        db.add(found)
    else:
        found.items = items
        found.stats = stats
        found.made_at = now
        found.version += 1
    await db.flush()
    return found
