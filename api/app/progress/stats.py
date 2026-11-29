"""Counting applications and replies. Code counts; the AI only words advice (FR-121,
FR-122). A group with fewer than five applications says "too few" and has no percentage."""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.models import Application
from app.companies.models import Company
from app.core.time import IST
from app.jobs.models import Job
from app.sources.models import Source

# Fewer applications than this say nothing about a rate.
ENOUGH = 5
# "Applied fast": within a day of the job first appearing.
FAST = timedelta(hours=24)


@dataclass(frozen=True)
class Sent:
    """One application that was sent, with what is needed to count it."""

    application: Application
    company: str
    source: str
    appeared_at: datetime

    @property
    def applied_at(self) -> datetime:
        assert self.application.applied_at is not None  # noqa: S101  (sent ones only)
        return self.application.applied_at

    @property
    def replied(self) -> bool:
        return self.application.replied_at is not None

    @property
    def interviewed(self) -> bool:
        return bool(self.application.rounds)

    @property
    def offered(self) -> bool:
        return self.application.offer is not None


async def sent_applications(db: AsyncSession, user_id: uuid.UUID) -> list[Sent]:
    """Every application the owner sent and did not delete."""
    statement = (
        select(Application, Company.name, Source.name, Job.posted_at, Job.first_seen_at)
        .join(Job, Job.id == Application.job_id)
        .join(Company, Company.id == Job.company_id)
        .join(Source, Source.id == Job.source_id)
        .where(
            Application.user_id == user_id,
            Application.removed.is_(False),
            Application.applied_at.is_not(None),
        )
        .order_by(Application.applied_at, Application.id)
    )
    return [
        Sent(application, company, source, posted or seen)
        for application, company, source, posted, seen in (await db.execute(statement)).all()
    ]


@dataclass(frozen=True)
class Group:
    label: str
    replied: int
    total: int

    @property
    def percent(self) -> int | None:
        """None while there are too few to say."""
        return round(self.replied * 100 / self.total) if self.total >= ENOUGH else None


def grouped(sent: Sequence[Sent], label: Callable[[Sent], str]) -> list[Group]:
    found: dict[str, list[Sent]] = {}
    for each in sent:
        found.setdefault(label(each), []).append(each)
    groups = [
        Group(name, sum(item.replied for item in items), len(items))
        for name, items in found.items()
    ]
    return sorted(groups, key=lambda group: (-group.total, group.label))


def speed(each: Sent) -> str:
    return "Within 24 hours" if each.applied_at - each.appeared_at <= FAST else "After 24 hours"


def by_speed(sent: Sequence[Sent]) -> list[Group]:
    groups = {group.label: group for group in grouped(sent, speed)}
    # Both rows are always shown, in this order.
    return [
        groups.get(label, Group(label, 0, 0)) for label in ("Within 24 hours", "After 24 hours")
    ]


def by_source(sent: Sequence[Sent]) -> list[Group]:
    return grouped(sent, lambda each: each.source)


def by_profile(sent: Sequence[Sent]) -> list[Group]:
    def label(each: Sent) -> str:
        number = each.application.profile_version
        return f"Profile version {number}" if number else "No approved profile"

    return grouped(sent, label)


def since(sent: Sequence[Sent], first: date) -> list[Sent]:
    return [each for each in sent if each.applied_at.astimezone(IST).date() >= first]


@dataclass(frozen=True)
class Funnel:
    applied: int
    replied: int
    interviews: int
    offers: int


def funnel(sent: Sequence[Sent]) -> Funnel:
    return Funnel(
        applied=len(sent),
        replied=sum(each.replied for each in sent),
        interviews=sum(each.interviewed for each in sent),
        offers=sum(each.offered for each in sent),
    )


def median_hours_to_apply(sent: Sequence[Sent]) -> float | None:
    waits = [max(0.0, (each.applied_at - each.appeared_at).total_seconds() / 3600) for each in sent]
    return median(waits) if waits else None


def best_and_worst(groups: Sequence[Group]) -> tuple[Group, Group] | None:
    """Two groups worth comparing: both with enough applications and different rates."""
    counted = [group for group in groups if group.percent is not None]
    if len(counted) < 2:
        return None
    best = max(counted, key=lambda group: (group.replied / group.total, group.total))
    worst = min(counted, key=lambda group: (group.replied / group.total, -group.total))
    if best.replied / best.total <= worst.replied / worst.total:
        return None
    return best, worst
