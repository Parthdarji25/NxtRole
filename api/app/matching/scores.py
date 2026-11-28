"""The stored scores, as lists and a job's page read them."""

import uuid

from sqlalchemy import Subquery, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.matching.models import JobScore


def latest(user_id: uuid.UUID) -> Subquery:
    """For each job, the newest finished score; a pending one only when there is none."""
    return (
        select(
            JobScore.job_id,
            JobScore.score,
            JobScore.unsure,
        )
        .where(JobScore.user_id == user_id)
        .ext(distinct_on(JobScore.job_id))
        .order_by(
            JobScore.job_id,
            JobScore.score.is_(None),
            JobScore.scored_at.desc().nulls_last(),
            JobScore.created_at.desc(),
        )
        .subquery()
    )


async def latest_row(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> JobScore | None:
    statement = (
        select(JobScore)
        .where(JobScore.user_id == user_id, JobScore.job_id == job_id)
        .order_by(
            JobScore.score.is_(None),
            JobScore.scored_at.desc().nulls_last(),
            JobScore.created_at.desc(),
        )
        .limit(1)
    )
    return (await db.scalars(statement)).first()
