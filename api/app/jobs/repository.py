"""Database queries the fetch needs. The queries about a company's shared jobs never return
a job added by hand: saving a board's jobs must not touch it."""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.jobs.models import Job, JobSighting


async def shared_jobs(db: AsyncSession, company_id: uuid.UUID) -> Sequence[Job]:
    statement = select(Job).where(Job.company_id == company_id, Job.added_by_user_id.is_(None))
    return (await db.scalars(statement)).all()


async def open_added_jobs(db: AsyncSession, user_id: uuid.UUID) -> Sequence[Job]:
    """The jobs one person added by hand. The session must be signed in as that person."""
    statement = select(Job).where(Job.added_by_user_id == user_id, Job.closed_at.is_(None))
    return (await db.scalars(statement)).all()


async def shared_sightings(db: AsyncSession, company_id: uuid.UUID) -> Sequence[JobSighting]:
    statement = (
        select(JobSighting)
        .join(Job, Job.id == JobSighting.job_id)
        .where(Job.company_id == company_id, Job.added_by_user_id.is_(None))
    )
    return (await db.scalars(statement)).all()
