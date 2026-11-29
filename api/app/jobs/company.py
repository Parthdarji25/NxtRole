"""What the job page says about the company and who the owner knows there (FR-040,
FR-041). Contacts are read from the owner's own import and never sent to an AI."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.brief.build import STRONG
from app.companies import repository as companies
from app.companies.models import Company
from app.jobs import listing
from app.jobs.models import Job
from app.jobs.schemas import CompanyInfo, Known, Role, SignalNews
from app.network import service as network
from app.network.models import Contact
from app.rules import filter as rule_filter
from app.rules import repository as rules
from app.trust.models import TrustCheck
from app.user_settings import safety

ROLES_SHOWN = 5


async def _roles(
    db: AsyncSession, user_id: uuid.UUID, company_id: uuid.UUID, job_id: uuid.UUID
) -> list[Role]:
    hidden = await safety.hidden_rules(db, user_id)
    active = await rules.active(db, user_id)
    rule_hidden = rule_filter.hidden(user_id, active) if active else None
    statement = listing.scope(listing.base(user_id), listing.Filters(), hidden, rule_hidden)
    score = statement.selected_columns.score
    statement = (
        statement.where(
            Job.company_id == company_id,
            Job.id != job_id,
            Job.closed_at.is_(None),
            score >= STRONG,
            TrustCheck.level.in_(("high", "check")),
        )
        .order_by(score.desc(), Job.id)
        .limit(ROLES_SHOWN)
    )
    rows = [listing.Row(*found) for found in (await db.execute(statement)).all()]
    return [Role(id=row.job.id, title=row.job.title, score=row.score or 0) for row in rows]


async def info(
    db: AsyncSession, user_id: uuid.UUID, company: Company, job_id: uuid.UUID
) -> CompanyInfo:
    watch = await companies.watch_of(db, user_id, company.id)
    signal = None
    if company.signal_kind and company.signal_title and company.signal_on:
        signal = SignalNews(
            kind=company.signal_kind,
            title=company.signal_title,
            url=company.signal_url,
            on=company.signal_on,
        )
    return CompanyInfo(
        name=company.name,
        watch_id=watch.id if watch else None,
        feed_kind=company.feed_kind,
        open_jobs=company.open_jobs,
        careers_url=company.careers_url,
        watching_since=watch.created_at if watch else None,
        alerts_on=bool(watch and watch.alerts_on),
        signal=signal,
        roles=await _roles(db, user_id, company.id, job_id),
    )


async def people(db: AsyncSession, user_id: uuid.UUID, company: str) -> list[Known]:
    contacts = (
        await db.scalars(
            select(Contact)
            .where(Contact.user_id == user_id)
            .order_by(Contact.connected_on.desc().nulls_last(), Contact.full_name, Contact.id)
        )
    ).all()
    return [
        Known(
            id=contact.id,
            name=contact.full_name,
            title=contact.title,
            connected_on=contact.connected_on,
            asked_at=contact.asked_at,
        )
        for contact in network.at_company(contacts, company)[: network.PEOPLE_SHOWN]
    ]
