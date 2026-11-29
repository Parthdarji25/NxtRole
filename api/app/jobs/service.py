"""Jobs as the screens see them, and what the owner does with them."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import target as applications
from app.companies import repository as companies
from app.core.errors import AppError
from app.evals import labels
from app.history import service as history
from app.history.models import Event
from app.history.snapshot import not_found
from app.jobs import listing, state
from app.jobs.models import Job, JobContactKey, JobSighting
from app.jobs.schemas import (
    ChangeState,
    CompanyInfo,
    Counts,
    Fit,
    HiddenCounts,
    HiddenSimilar,
    HidingRule,
    JobDetail,
    JobItem,
    JobList,
    Sighting,
    SignalOut,
    Trust,
    TrustReportIn,
)
from app.matching import scores
from app.profile import repository as profiles
from app.rules import filter as rule_filter
from app.rules import kinds, learn
from app.rules import repository as rules_repository
from app.rules.models import Rule
from app.sources.models import Source
from app.trust import rules
from app.trust.models import TrustCheck, TrustReport
from app.user_settings import safety

CHANGE = "job_state"
AI_RULE = "specific_description"
NOTHING_FOUND = "No warning signs found"
# A job a rule hides is still shown when it scores at least this much (D-060).
OUTSIDE_SCORE = 85
OUTSIDE_SHOWN = 3


def signals_of(check: TrustCheck) -> list[SignalOut]:
    found = [SignalOut.model_validate(signal) for signal in check.signals]
    if check.ai_signal:
        specific = bool(check.ai_signal["specific"])
        found.append(
            SignalOut(
                rule=AI_RULE,
                status="pass" if specific else "warn",
                label="Specific description" if specific else "Vague description",
                quote=None,
                fact=check.ai_signal["reason"],
                by="ai",
            )
        )
    return found


def trust_of(check: TrustCheck | None) -> Trust | None:
    if check is None:
        return None
    found = signals_of(check)
    reason = next(
        (s.label for status in ("fail", "warn") for s in found if s.status == status),
        NOTHING_FOUND,
    )
    return Trust.model_validate({"level": check.level, "reason": reason})


def item_of(row: listing.Row, sources: list[str], user_id: uuid.UUID) -> dict[str, Any]:
    job = row.job
    return {
        "id": job.id,
        "title": job.title,
        "company": row.company,
        "company_id": job.company_id,
        "city": job.city,
        "location": job.location_raw,
        "remote_type": job.remote_type,
        "salary_text": job.salary_text,
        "salary_min_inr": job.salary_min_inr,
        "salary_max_inr": job.salary_max_inr,
        "experience_min": job.experience_min,
        "experience_max": job.experience_max,
        "posted_at": job.posted_at,
        "first_seen_at": job.first_seen_at,
        "closed_at": job.closed_at,
        "sources": sources,
        "repost_count": job.repost_count,
        "added_by_you": job.added_by_user_id == user_id,
        "url": job.url,
        "trust": trust_of(row.check),
        "saved": bool(row.state and row.state.saved),
        "score": row.score,
        "unsure": bool(row.unsure),
        "score_pending": row.score_pending,
    }


async def jobs(
    db: AsyncSession,
    user_id: uuid.UUID,
    filters: listing.Filters,
    limit: int,
    cursor: str | None,
) -> JobList:
    now = datetime.now(UTC)
    hidden_rules = await safety.hidden_rules(db, user_id)
    active = await rules_repository.active(db, user_id)
    rule_hidden = rule_filter.hidden(user_id, active) if active else None
    rows, next_cursor = await listing.page(
        db, user_id, filters, hidden_rules, now, limit, cursor, rule_hidden
    )
    everything, saved, hidden = await listing.counts(
        db, user_id, filters, hidden_rules, now, rule_hidden
    )
    outside: list[listing.Row] = []
    if rule_hidden is not None and cursor is None and filters.segment == "all":
        outside = await listing.outside_rules(
            db, user_id, hidden_rules, rule_hidden, OUTSIDE_SCORE, OUTSIDE_SHOWN
        )
    sources = await listing.source_names(db, [row.job.id for row in [*rows, *outside]])
    watched = await companies.watched(db, user_id)

    def items(found: list[listing.Row]) -> list[JobItem]:
        return [JobItem(**item_of(row, sources.get(row.job.id, []), user_id)) for row in found]

    return JobList(
        items=items(rows),
        outside_rules=items(outside),
        next_cursor=next_cursor,
        counts=Counts(all=everything, saved=saved, companies=len(watched)),
        hidden=HiddenCounts(
            older=hidden.older,
            set_aside=hidden.set_aside,
            by_safety=hidden.by_safety,
            by_rules=hidden.by_rules,
        ),
    )


async def _fit(db: AsyncSession, user_id: uuid.UUID, row: listing.Row) -> Fit:
    if row.check is not None and row.check.level == "risky":
        return Fit(status="risky")
    profile = await profiles.approved(db, user_id)
    if profile is None:
        return Fit(status="no_profile")
    found = await scores.latest_row(db, user_id, row.job.id)
    if found is None:
        return Fit(status="not_scored")
    if found.score is None:
        return Fit(status="pending")
    return Fit.model_validate(
        {
            "status": "scored",
            "score": found.score,
            "score_a": found.score_a,
            "score_b": found.score_b,
            "unsure": found.unsure,
            "reasons": found.reasons,
            "missing_skills": found.missing_skills,
            "scored_at": found.scored_at,
            "older_profile": found.profile_version_id != profile.id,
        }
    )


async def _hiding_rules(
    db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID
) -> list[HidingRule]:
    active: Sequence[Rule] = await rules_repository.active(db, user_id)
    if not active:
        return []
    conditions = [rule_filter.hidden(user_id, [rule]) for rule in active]
    statement = (
        listing.base(user_id)
        .where(Job.id == job_id)
        .with_only_columns(*conditions, maintain_column_froms=True)
    )
    found = (await db.execute(statement)).first()
    if found is None:
        return []
    return [
        HidingRule(rule_id=rule.id, text=kinds.describe(rule.kind, rule.value))
        for rule, breaks in zip(active, found, strict=True)
        if breaks
    ]


async def _row(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> listing.Row:
    row = await listing.one(db, user_id, job_id)
    if row is None:
        raise not_found()
    return row


async def _similar(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> list[uuid.UUID]:
    """Other jobs the owner can see that share a personal contact with this one."""
    keys = (
        await db.execute(
            select(JobContactKey.kind, JobContactKey.value_hash).where(
                JobContactKey.job_id == job_id
            )
        )
    ).all()
    if not keys:
        return []
    shared = or_(
        *[
            and_(JobContactKey.value_hash == value, JobContactKey.kind == kind)
            for kind, value in keys
        ]
    )
    statement = (
        listing.base(user_id)
        .join(JobContactKey, JobContactKey.job_id == Job.id)
        .where(shared, Job.id != job_id)
    )
    return list(dict.fromkeys(row[0].id for row in (await db.execute(statement)).all()))


async def detail(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> JobDetail:
    row = await _row(db, user_id, job_id)
    job = row.job
    seen = (
        await db.execute(
            select(Source.name, JobSighting.url, JobSighting.seen_at)
            .join(Source, Source.id == JobSighting.source_id)
            .where(JobSighting.job_id == job.id)
            .order_by(JobSighting.seen_at.desc())
        )
    ).all()
    company = await companies.company(db, job.company_id)
    assert company is not None  # noqa: S101  (every job has a company)
    watch = await companies.watch_of(db, user_id, company.id)
    end = job.closed_at or datetime.now(UTC)
    done = await applications.of(db, user_id, job.id)
    return JobDetail(
        **item_of(row, list(dict.fromkeys(name for name, _, _ in seen)), user_id),
        description=job.description_text,
        apply_url=job.apply_url,
        notice_requirement=job.notice_requirement,
        days_open=max(0, (end - min(job.posted_at or job.first_seen_at, job.first_seen_at)).days),
        signals=signals_of(row.check) if row.check else [],
        checked_at=row.check.checked_at if row.check else None,
        sightings=[Sighting(source=name, url=url, seen_at=at) for name, url, at in seen],
        state=await state.of(db, user_id, job.id),
        company_info=CompanyInfo(
            name=company.name,
            watch_id=watch.id if watch else None,
            feed_kind=company.feed_kind,
            open_jobs=company.open_jobs,
            careers_url=company.careers_url,
        ),
        similar=len(await _similar(db, user_id, job.id)),
        fit=await _fit(db, user_id, row),
        label=(chosen.label if (chosen := await labels.of(db, user_id, job.id)) else None),
        hidden_by_rules=await _hiding_rules(db, user_id, job.id),
        applied_at=done.applied_at if done else None,
    )


async def _apply(
    db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, values: dict[str, Any]
) -> Event | None:
    wanted = (await state.of(db, user_id, job_id)).model_dump() | values
    return await history.apply_change(db, user_id, CHANGE, job_id, wanted, expected_version=None)


async def change_state(
    db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, wanted: ChangeState
) -> Event | None:
    await _row(db, user_id, job_id)
    values: dict[str, Any] = {}
    if wanted.saved is not None:
        values["saved"] = wanted.saved
    if wanted.skipped is not None:
        if wanted.skipped and wanted.skip_reason is None:
            raise AppError("validation_error", "Choose why it is not for you.", 422)
        values["skipped"] = wanted.skipped
        values["skip_reason"] = wanted.skip_reason if wanted.skipped else None
    if wanted.hidden is not None:
        values["hidden"] = wanted.hidden
        values["hidden_by"] = "you" if wanted.hidden else None
    event = await _apply(db, user_id, job_id, values)
    if event is not None and wanted.skipped:
        # Similar reasons may now suggest a rule; it hides nothing until confirmed.
        await learn.suggest(db, user_id)
    return event


async def applied(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> Event | None:
    """The owner says they applied, on the company's own page. NxtRole never applies."""
    await _row(db, user_id, job_id)
    done = await applications.of(db, user_id, job_id)
    if done is not None and done.stage != "saved":
        return None
    return await history.apply_change(
        db,
        user_id,
        "application",
        job_id,
        {"exists": True, "stage": "applied", "applied_at": datetime.now(UTC).isoformat()},
        expected_version=None,
    )


async def label(
    db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, wanted: str | None
) -> Event | None:
    await _row(db, user_id, job_id)
    return await history.apply_change(
        db, user_id, "job_label", job_id, {"label": wanted}, expected_version=None
    )


async def keep(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> Event | None:
    """ "I know this company, keep it" (FR-058)."""
    await _row(db, user_id, job_id)
    return await _apply(
        db,
        user_id,
        job_id,
        {"kept_despite_risky": True, "hidden": False, "hidden_by": None},
    )


async def hide_similar(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> HiddenSimilar:
    """Hides this job and those sharing a contact with it (FR-057)."""
    await _row(db, user_id, job_id)
    events = []
    count = 0
    for each in [job_id, *await _similar(db, user_id, job_id)]:
        event = await _apply(
            db,
            user_id,
            each,
            {"hidden": True, "hidden_by": "trust", "kept_despite_risky": False},
        )
        if event is not None:
            events.append(event.id)
            count += 1
    return HiddenSimilar(hidden_count=count, event_ids=events)


async def report(
    db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, wanted: TrustReportIn
) -> None:
    row = await _row(db, user_id, job_id)
    known = {signal.rule for signal in signals_of(row.check)} if row.check else set()
    if wanted.rule not in known | {AI_RULE}:
        raise AppError("validation_error", "That rule did not run on this job.", 422)
    db.add(TrustReport(user_id=user_id, job_id=job_id, rule=wanted.rule, note=wanted.note))
    await db.flush()


# ------------------------------------------------------------------ Settings > Safety rules

HIDDEN_SHOWN = 20


async def hidden_by_safety(db: AsyncSession, user_id: uuid.UUID) -> list[listing.Row]:
    """Open jobs a safety rule hides now, newest first."""
    hidden_rules = await safety.hidden_rules(db, user_id)
    statement = (
        listing.base(user_id)
        .where(
            Job.closed_at.is_(None),
            TrustCheck.rules_version == rules.RULES_VERSION,
            listing.hidden_by_safety(hidden_rules),
        )
        .order_by(listing.APPEARED.desc(), Job.id)
        .limit(HIDDEN_SHOWN)
    )
    return [listing.Row(*found) for found in (await db.execute(statement)).all()]
