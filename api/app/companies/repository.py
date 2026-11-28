"""Database queries about companies and watches."""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.companies.models import Company, CompanyWatch
from app.jobs.identity import company_key
from app.jobs.models import Job


async def company(db: AsyncSession, company_id: uuid.UUID) -> Company | None:
    return await db.get(Company, company_id)


async def by_feed(db: AsyncSession, kind: str, token: str) -> Company | None:
    statement = select(Company).where(Company.feed_kind == kind, Company.feed_token == token)
    return (await db.scalars(statement)).one_or_none()


async def named(db: AsyncSession, name: str) -> Company:
    """The company of this name, added if it is new. Safe when two ask at once."""
    key = company_key(name)
    await db.execute(
        insert(Company)
        .values(name=name, normalized_name=key)
        .on_conflict_do_nothing(index_elements=["normalized_name"])
    )
    return (await db.scalars(select(Company).where(Company.normalized_name == key))).one()


async def watch_of(
    db: AsyncSession, user_id: uuid.UUID, company_id: uuid.UUID
) -> CompanyWatch | None:
    statement = select(CompanyWatch).where(
        CompanyWatch.user_id == user_id, CompanyWatch.company_id == company_id
    )
    return (await db.scalars(statement)).one_or_none()


async def watch(db: AsyncSession, user_id: uuid.UUID, watch_id: uuid.UUID) -> CompanyWatch | None:
    statement = select(CompanyWatch).where(
        CompanyWatch.user_id == user_id, CompanyWatch.id == watch_id
    )
    return (await db.scalars(statement)).one_or_none()


async def watched(
    db: AsyncSession, user_id: uuid.UUID, company_id: uuid.UUID | None = None
) -> Sequence[tuple[CompanyWatch, Company]]:
    statement = (
        select(CompanyWatch, Company)
        .join(Company, Company.id == CompanyWatch.company_id)
        .where(CompanyWatch.user_id == user_id)
        .order_by(Company.name, Company.id)
    )
    if company_id is not None:
        statement = statement.where(Company.id == company_id)
    return [(w, c) for w, c in (await db.execute(statement)).all()]


async def new_since(
    db: AsyncSession, company_ids: list[uuid.UUID], since: datetime
) -> dict[uuid.UUID, int]:
    statement = (
        select(Job.company_id, func.count())
        .where(
            Job.company_id.in_(company_ids),
            Job.added_by_user_id.is_(None),
            Job.first_seen_at >= since,
        )
        .group_by(Job.company_id)
    )
    return {company_id: count for company_id, count in (await db.execute(statement)).all()}
