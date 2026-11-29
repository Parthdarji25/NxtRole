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
from app.documents.models import Document
from app.jobs.models import Job
from app.network import service as network
from app.network.models import Contact
from app.sources.models import Source

# Fewer applications than this say nothing about a rate.
ENOUGH = 5
# "Applied fast": within a day of the job first appearing.
FAST = timedelta(hours=24)
# A referral asked up to this long after applying still counts as asked for it.
REFERRAL_AFTER = timedelta(days=2)


@dataclass(frozen=True)
class Sent:
    """One application that was sent, with what is needed to count it."""

    application: Application
    company: str
    source: str
    appeared_at: datetime
    # Someone at the company was asked before applying; a pack was approved for the job.
    referred: bool = False
    packed: bool = False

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
    rows = (await db.execute(statement)).all()
    asked = (
        await db.scalars(
            select(Contact).where(Contact.user_id == user_id, Contact.asked_at.is_not(None))
        )
    ).all()
    packed = set(
        (
            await db.scalars(
                select(Document.job_id).where(
                    Document.user_id == user_id,
                    Document.kind == "pack",
                    Document.status.in_(("approved", "sent")),
                    Document.removed.is_(False),
                )
            )
        ).all()
    )
    return [
        Sent(
            application,
            company,
            source,
            posted or seen,
            referred=any(
                contact.asked_at is not None
                and contact.asked_at <= application.applied_at + REFERRAL_AFTER
                for contact in network.at_company(asked, company)
            ),
            packed=application.job_id in packed,
        )
        for application, company, source, posted, seen in rows
        if application.applied_at is not None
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
    return _two(sent, speed, ("Within 24 hours", "After 24 hours"))


def by_source(sent: Sequence[Sent]) -> list[Group]:
    return grouped(sent, lambda each: each.source)


def by_profile(sent: Sequence[Sent]) -> list[Group]:
    def label(each: Sent) -> str:
        number = each.application.profile_version
        return f"Profile version {number}" if number else "No approved profile"

    return grouped(sent, label)


def _two(sent: Sequence[Sent], label: Callable[[Sent], str], order: tuple[str, str]) -> list[Group]:
    """Both rows are always shown, in this order."""
    groups = {group.label: group for group in grouped(sent, label)}
    return [groups.get(name, Group(name, 0, 0)) for name in order]


def by_referral(sent: Sequence[Sent]) -> list[Group]:
    order = ("Asked someone there", "No referral ask")
    return _two(sent, lambda each: order[0] if each.referred else order[1], order)


def by_pack(sent: Sequence[Sent]) -> list[Group]:
    order = ("With a tailored pack", "Without a pack")
    return _two(sent, lambda each: order[0] if each.packed else order[1], order)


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
