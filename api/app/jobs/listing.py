"""The Jobs list: which jobs a person sees, in what order, and why others are not shown
(FR-036 to FR-038, FR-050)."""

import base64
import binascii
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, Select, and_, false, func, not_, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.companies.models import Company, CompanyWatch
from app.core.errors import AppError
from app.jobs.models import Job, JobSighting, UserJobState
from app.matching import scores
from app.sources.models import Source
from app.trust import rules
from app.trust.models import TrustCheck
from app.user_settings import safety

Segment = Literal["all", "saved"]
Sort = Literal["newest", "salary", "match"]
Posted = Literal[1, 3, 7, 30]

# A query for the list: each result is a job, its company's name, its trust check, what the
# person did with it, and its score (the job's id again says a score row exists).
Rows = Select[Job, str, TrustCheck, UserJobState, int, bool, uuid.UUID]

# When a job appeared: its source's date, or the day NxtRole first saw it.
APPEARED = func.coalesce(Job.posted_at, Job.first_seen_at)
PAY = func.coalesce(Job.salary_max_inr, Job.salary_min_inr, 0)


@dataclass(frozen=True)
class Filters:
    segment: Segment = "all"
    sort: Sort = "newest"
    posted_within: int | None = None
    remote_only: bool = False
    # Only this company's jobs.
    company_id: uuid.UUID | None = None
    # Only jobs scored at least this much.
    min_score: int | None = None


@dataclass(frozen=True)
class Row:
    job: Job
    company: str
    check: TrustCheck | None
    state: UserJobState | None
    score: int | None = None
    unsure: bool | None = None
    scored_job: uuid.UUID | None = None

    @property
    def score_pending(self) -> bool:
        return self.scored_job is not None and self.score is None


def visible_to(user_id: uuid.UUID) -> ColumnElement[bool]:
    """Jobs of the companies the person watches, jobs they added, and jobs they saved."""
    watched = select(CompanyWatch.company_id).where(CompanyWatch.user_id == user_id)
    return or_(
        Job.company_id.in_(watched),
        Job.added_by_user_id == user_id,
        UserJobState.saved.is_(True),
    )


def hidden_by_safety(hidden_rules: Sequence[str]) -> ColumnElement[bool]:
    """The job raised a warning the person chose to hide, and they have not kept it."""
    found = [
        TrustCheck.signals.contains([{"rule": rule, "status": status}])
        for rule in hidden_rules
        for status in safety.hiding_statuses(rule)
    ]
    return and_(
        func.coalesce(or_(false(), *found), False),
        func.coalesce(UserJobState.kept_despite_risky, False).is_(False),
    )


def _set_aside() -> ColumnElement[bool]:
    return or_(
        func.coalesce(UserJobState.hidden, False), func.coalesce(UserJobState.skipped, False)
    )


def base(user_id: uuid.UUID) -> Rows:
    score = scores.latest(user_id)
    return (
        select(
            Job,
            Company.name,
            TrustCheck,
            UserJobState,
            score.c.score,
            score.c.unsure,
            score.c.job_id,
        )
        .join(Company, Company.id == Job.company_id)
        .outerjoin(score, score.c.job_id == Job.id)
        .outerjoin(
            TrustCheck,
            and_(TrustCheck.job_id == Job.id, TrustCheck.rules_version == rules.RULES_VERSION),
        )
        .outerjoin(
            UserJobState,
            and_(UserJobState.job_id == Job.id, UserJobState.user_id == user_id),
        )
        .where(visible_to(user_id))
    )


def _score(statement: Rows) -> ColumnElement[int]:
    return statement.selected_columns.score


def scope(
    statement: Rows,
    filters: Filters,
    hidden_rules: Sequence[str],
    rule_hidden: ColumnElement[bool] | None = None,
) -> Rows:
    """What the segment holds, before the filters the person chose. `rule_hidden` is true for
    a job the owner's rules hide."""
    if filters.segment == "saved":
        # Saved jobs stay, closed or not.
        return statement.where(
            UserJobState.saved.is_(True), not_(func.coalesce(UserJobState.hidden, False))
        )
    statement = statement.where(
        Job.closed_at.is_(None), not_(_set_aside()), not_(hidden_by_safety(hidden_rules))
    )
    return statement if rule_hidden is None else statement.where(not_(rule_hidden))


def _narrow(statement: Rows, filters: Filters, now: datetime) -> Rows:
    if filters.company_id is not None:
        statement = statement.where(Job.company_id == filters.company_id)
    if filters.remote_only:
        statement = statement.where(Job.remote_type == "remote")
    if filters.posted_within is not None:
        statement = statement.where(now - timedelta(days=filters.posted_within) <= APPEARED)
    if filters.min_score is not None:
        statement = statement.where(_score(statement) >= filters.min_score)
    return statement


def _encode(values: list[Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(values).encode()).decode()


def _decode(cursor: str, sort: Sort) -> list[Any]:
    try:
        kind, pay, when, job_id = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        moment = datetime.fromisoformat(when)
        if kind != sort or not isinstance(pay, int) or moment.tzinfo is None:
            raise ValueError
        return [pay, moment, uuid.UUID(job_id)]
    except (ValueError, TypeError, binascii.Error):
        raise AppError(
            "validation_error", "That page link is not valid. Reload the list.", status_code=422
        ) from None


async def page(
    db: AsyncSession,
    user_id: uuid.UUID,
    filters: Filters,
    hidden_rules: Sequence[str],
    now: datetime,
    limit: int,
    cursor: str | None,
    rule_hidden: ColumnElement[bool] | None = None,
) -> tuple[list[Row], str | None]:
    statement = _narrow(scope(base(user_id), filters, hidden_rules, rule_hidden), filters, now)
    keys: list[Any] = [APPEARED, Job.id]
    if filters.sort == "salary":
        keys = [PAY, *keys]
    elif filters.sort == "match":
        # Jobs without a score come after every scored one.
        keys = [func.coalesce(_score(statement), -1), *keys]
    if cursor is not None:
        pay, when, job_id = _decode(cursor, filters.sort)
        after = [when, job_id] if filters.sort == "newest" else [pay, when, job_id]
        statement = statement.where(tuple_(*keys) < tuple_(*after))
    statement = statement.order_by(*[key.desc() for key in keys]).limit(limit + 1)
    rows = [Row(*found) for found in (await db.execute(statement)).all()]
    if len(rows) <= limit:
        return rows, None
    final = rows[limit - 1]
    last = final.job
    appeared = last.posted_at or last.first_seen_at
    if filters.sort == "match":
        amount = -1 if final.score is None else final.score
    else:
        amount = last.salary_max_inr or last.salary_min_inr or 0
    return rows[:limit], _encode([filters.sort, amount, appeared.isoformat(), str(last.id)])


@dataclass(frozen=True)
class Hidden:
    """How many open jobs are not in the list, and why."""

    older: int
    set_aside: int
    by_safety: int
    by_rules: int = 0


async def _count(db: AsyncSession, statement: Rows) -> int:
    inner = statement.with_only_columns(Job.id, maintain_column_froms=True).subquery()
    return int(await db.scalar(select(func.count()).select_from(inner)) or 0)


async def counts(
    db: AsyncSession,
    user_id: uuid.UUID,
    filters: Filters,
    hidden_rules: Sequence[str],
    now: datetime,
    rule_hidden: ColumnElement[bool] | None = None,
) -> tuple[int, int, Hidden]:
    """How many are in "all" and "saved", and what the list leaves out."""
    everything = await _count(db, scope(base(user_id), Filters(), hidden_rules, rule_hidden))
    saved = await _count(db, scope(base(user_id), Filters(segment="saved"), hidden_rules))
    open_jobs = base(user_id).where(Job.closed_at.is_(None))
    set_aside = await _count(db, open_jobs.where(_set_aside()))
    by_safety = await _count(
        db, open_jobs.where(not_(_set_aside()), hidden_by_safety(hidden_rules))
    )
    older = 0
    if filters.segment == "all" and filters.posted_within is not None:
        cut = now - timedelta(days=filters.posted_within)
        older = await _count(
            db, scope(base(user_id), filters, hidden_rules, rule_hidden).where(cut > APPEARED)
        )
    by_rules = 0
    if rule_hidden is not None:
        by_rules = await _count(
            db, scope(base(user_id), Filters(), hidden_rules).where(rule_hidden)
        )
    return everything, saved, Hidden(older, set_aside, by_safety, by_rules)


async def count_hidden_by(
    db: AsyncSession, user_id: uuid.UUID, condition: ColumnElement[bool], since: datetime
) -> int:
    """Open jobs that appeared since then, not set aside, for which the condition is true."""
    statement = base(user_id).where(
        Job.closed_at.is_(None), not_(_set_aside()), Job.first_seen_at >= since, condition
    )
    return await _count(db, statement)


async def count_new(db: AsyncSession, user_id: uuid.UUID, since: datetime) -> int:
    """Open jobs first seen since then."""
    return await _count(
        db, base(user_id).where(Job.closed_at.is_(None), Job.first_seen_at >= since)
    )


async def outside_rules(
    db: AsyncSession,
    user_id: uuid.UUID,
    hidden_rules: Sequence[str],
    rule_hidden: ColumnElement[bool],
    at_least: int,
    limit: int,
) -> list[Row]:
    """Jobs a rule hides that scored very high all the same (D-060)."""
    statement = scope(base(user_id), Filters(), hidden_rules).where(rule_hidden)
    score = _score(statement)
    statement = statement.where(score >= at_least).order_by(score.desc(), Job.id).limit(limit)
    return [Row(*found) for found in (await db.execute(statement)).all()]


async def one(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> Row | None:
    """Any job the person may see, including one they set aside."""
    statement = base(user_id).where(Job.id == job_id)
    found = (await db.execute(statement)).first()
    return Row(*found) if found else None


async def source_names(db: AsyncSession, jobs: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    """The sources each job has been seen on."""
    statement = (
        select(JobSighting.job_id, Source.name)
        .join(Source, Source.id == JobSighting.source_id)
        .where(JobSighting.job_id.in_(jobs))
        .order_by(JobSighting.seen_at, Source.name)
    )
    names: dict[uuid.UUID, list[str]] = {}
    for job_id, name in (await db.execute(statement)).all():
        found = names.setdefault(job_id, [])
        if name not in found:
            found.append(name)
    return names
