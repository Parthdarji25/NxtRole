"""Suggests a rule after similar "Not for me" choices (FR-072, D-060).

A suggestion is only offered when the skipped jobs share something concrete, and it changes
nothing until the owner confirms it. A dismissed suggestion is not offered again for 30 days.
"""

import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.companies.models import Company
from app.jobs.models import Job, UserJobState
from app.preferences.values import normalise_place
from app.rules import kinds, repository
from app.rules.filter import IMMEDIATE_ONLY
from app.rules.models import Rule
from app.rules.target import RuleValues

# This many similar skips within the window suggest a rule.
SKIPS_NEEDED = 3
WINDOW = timedelta(days=30)
# Words in a title that say the level of a role.
LEVEL_WORDS = (
    "intern",
    "trainee",
    "junior",
    "associate",
    "senior",
    "lead",
    "principal",
    "staff",
    "manager",
    "head",
    "director",
)
# Pay suggestions are rounded up to a step the owner would type.
PAY_STEP = 50_000


@dataclass(frozen=True)
class Skip:
    job_id: uuid.UUID
    title: str
    company_id: uuid.UUID
    company: str
    city: str | None
    pay_max: int | None
    notice: str | None
    reason: str


@dataclass(frozen=True)
class Idea:
    kind: str
    value: dict[str, Any]
    jobs: Sequence[Skip]


def _location(skips: list[Skip]) -> list[Idea]:
    cities = Counter(normalise_place(s.city) for s in skips if s.city)
    return [
        Idea(
            kinds.EXCLUDE_CITY,
            {"city": city},
            [s for s in skips if s.city and normalise_place(s.city) == city],
        )
        for city, count in cities.most_common(1)
        if count >= SKIPS_NEEDED
    ]


def _pay(skips: list[Skip]) -> list[Idea]:
    stated = [s for s in skips if s.pay_max is not None]
    if len(stated) < SKIPS_NEEDED:
        return []
    most = max(s.pay_max for s in stated if s.pay_max is not None)
    wanted = (most // PAY_STEP + 1) * PAY_STEP
    return [Idea(kinds.MIN_FIXED_PAY, {"amount_inr": wanted}, stated)]


def _companies(skips: list[Skip]) -> list[Idea]:
    # Company types are not known, so the companies themselves are named (D-060).
    named = {s.company_id: s.company for s in skips}
    companies = [
        {"id": str(company_id), "name": name}
        for company_id, name in sorted(named.items(), key=lambda item: item[1].casefold())
    ]
    return [Idea(kinds.EXCLUDE_COMPANIES, {"companies": companies[:20]}, skips)]


def _level(skips: list[Skip]) -> list[Idea]:
    found = []
    for word in LEVEL_WORDS:
        matching = [s for s in skips if word in s.title.casefold().replace("-", " ").split()]
        if len(matching) >= SKIPS_NEEDED:
            found.append(Idea(kinds.EXCLUDE_TITLE_WORD, {"word": word}, matching))
    return found[:1]


def _notice(skips: list[Skip]) -> list[Idea]:
    matching = [s for s in skips if s.notice == IMMEDIATE_ONLY]
    if len(matching) < SKIPS_NEEDED:
        return []
    return [Idea(kinds.EXCLUDE_IMMEDIATE, {}, matching)]


MAKERS = {
    "location": _location,
    "pay": _pay,
    "company_type": _companies,
    "role_level": _level,
    "notice_period": _notice,
}


def ideas(skips: Sequence[Skip]) -> list[Idea]:
    found: list[Idea] = []
    for reason, make in MAKERS.items():
        matching = [s for s in skips if s.reason == reason]
        if len(matching) >= SKIPS_NEEDED:
            found.extend(make(matching))
    return found


def _covers(rule: Rule, idea: Idea, now: datetime) -> bool:
    """The rule already says this, or the owner said no to it recently."""
    if rule.kind != idea.kind:
        return False
    if rule.status == "dismissed":
        # Any rule of this kind that was turned down, while the quiet period lasts.
        return rule.dismissed_until is not None and rule.dismissed_until > now
    if idea.kind == kinds.MIN_FIXED_PAY:
        return int(rule.value["amount_inr"]) >= int(idea.value["amount_inr"])
    if idea.kind == kinds.EXCLUDE_COMPANIES:
        # One open question about companies at a time.
        wanted = {c["id"] for c in idea.value["companies"]}
        return rule.status == "suggested" or wanted <= {c["id"] for c in rule.value["companies"]}
    return rule.status == "suggested" or rule.value == idea.value


async def _recent_skips(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> list[Skip]:
    statement = (
        select(
            Job.id,
            Job.title,
            Job.company_id,
            Company.name,
            Job.city,
            Job.salary_max_inr,
            Job.notice_requirement,
            UserJobState.skip_reason,
        )
        .join(Job, Job.id == UserJobState.job_id)
        .join(Company, Company.id == Job.company_id)
        .where(
            UserJobState.user_id == user_id,
            UserJobState.skipped.is_(True),
            UserJobState.skip_reason.is_not(None),
            UserJobState.updated_at >= now - WINDOW,
        )
        .order_by(UserJobState.updated_at.desc(), Job.id)
    )
    return [
        Skip(
            job_id=row.id,
            title=row.title,
            company_id=row.company_id,
            company=row.name,
            city=row.city,
            pay_max=row.salary_max_inr,
            notice=row.notice_requirement,
            reason=str(row.skip_reason),
        )
        for row in (await db.execute(statement)).all()
    ]


async def suggest(db: AsyncSession, user_id: uuid.UUID, now: datetime | None = None) -> list[Rule]:
    """Adds the suggestions that are new. They hide nothing until confirmed."""
    now = now or datetime.now(UTC)
    found = ideas(await _recent_skips(db, user_id, now))
    if not found:
        return []
    known = await repository.all_rules(db, user_id)
    added = []
    for idea in found:
        if any(_covers(rule, idea, now) for rule in known):
            continue
        values = RuleValues(
            exists=True,
            kind=idea.kind,
            value=idea.value,
            origin="learned",
            status="suggested",
            evidence={
                "reason": idea.jobs[0].reason,
                "jobs": [
                    {"job_id": str(s.job_id), "title": s.title, "company": s.company}
                    for s in idea.jobs[:10]
                ],
            },
        )
        rule = Rule(
            user_id=user_id,
            kind=values.kind,
            value=values.value,
            origin=values.origin,
            status=values.status,
            evidence=values.evidence,
        )
        db.add(rule)
        added.append(rule)
    await db.flush()
    return added
