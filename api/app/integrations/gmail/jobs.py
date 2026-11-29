"""Adds the jobs of an alert email, through the same cleaning, duplicate check and trust
check as any job (FR-191). They are private to the owner and never fetched."""

import uuid
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.companies import repository as companies
from app.integrations.gmail.alerts import Alert, AlertJob
from app.jobs.manual import draft_of
from app.jobs.models import Job, JobSighting
from app.jobs.normalize import JobDraft
from app.jobs.schemas import AddJob
from app.sources.models import Source
from app.trust.service import check_jobs

SOURCE = "email_alert"


async def _seen_again(
    db: AsyncSession, job: Job, source: uuid.UUID, link: str | None, now: datetime
) -> None:
    """The job NxtRole already has is also listed in an alert (FR-044). One line for each
    job and source, however many alerts repeat it."""
    seen = (
        await db.scalars(
            select(JobSighting)
            .where(JobSighting.job_id == job.id, JobSighting.source_id == source)
            .limit(1)
        )
    ).first()
    if seen is None:
        db.add(
            JobSighting(
                job_id=job.id,
                source_id=source,
                external_id=f"alert:{job.id}",
                url=link,
                seen_at=now,
            )
        )
        await db.flush()
    else:
        seen.seen_at = now


async def _add_one(
    db: AsyncSession, user_id: uuid.UUID, wanted: AlertJob, source: uuid.UUID, now: datetime
) -> bool:
    try:
        asked = AddJob(
            title=wanted.title[:200],
            company=wanted.company[:120],
            location=wanted.location[:200],
            link=wanted.link,
        )
    except ValidationError:
        return False
    draft = draft_of(asked, now)
    # Row-level security limits this to shared jobs and the owner's own.
    known = (
        await db.scalars(
            select(Job)
            .where(Job.fingerprint == draft.fingerprint)
            .order_by(Job.added_by_user_id.is_not(None), Job.first_seen_at)
            .limit(1)
        )
    ).first()
    if known is not None:
        await _seen_again(db, known, source, wanted.link, now)
        return False
    company = await companies.named(db, asked.company)
    values = {
        name: getattr(draft, name)
        for name in JobDraft.__dataclass_fields__
        if name != "salary_text"
    }
    job = Job(
        **values,
        company_id=company.id,
        source_id=source,
        added_by_user_id=user_id,
        salary_text=draft.salary_text,
    )
    db.add(job)
    await db.flush()
    db.add(
        JobSighting(
            job_id=job.id,
            source_id=source,
            external_id=job.external_id,
            url=wanted.link,
            seen_at=now,
        )
    )
    await db.refresh(job)
    await check_jobs(db, [job], from_board=False, now=now)
    return True


async def add(db: AsyncSession, user_id: uuid.UUID, alert: Alert) -> int:
    """How many were new."""
    now = datetime.now(UTC)
    source = (await db.scalars(select(Source.id).where(Source.kind == SOURCE))).one()
    added = 0
    for wanted in alert.jobs:
        added += await _add_one(db, user_id, wanted, source, now)
    return added
