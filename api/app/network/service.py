"""Who the owner knows at the companies of their best matches (FR-173, FR-175, FR-176).

Matching names is code. Contacts are never sent to an AI (FR-177): a referral message is
written with "{name}" in it, and the name is put in here.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from rapidfuzz import fuzz
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import service as pipeline
from app.applications.models import Application
from app.brief.build import STRONG
from app.core.errors import AppError
from app.history.snapshot import not_found
from app.jobs import listing
from app.jobs.identity import company_key
from app.jobs.models import Job
from app.network.csv_import import Read
from app.network.models import Contact
from app.network.schemas import Imported, Match, Network, Person
from app.rules import filter as rule_filter
from app.rules import repository as rules
from app.trust.models import TrustCheck
from app.user_settings import safety

# An import this old no longer says where people work (FR-171).
STALE_AFTER = timedelta(days=90)
MOST_MATCHES = 20
PEOPLE_SHOWN = 6
# Two names this alike are the same company ("Acme Labs" and "AcmeLabs").
ALIKE = 92.0
NAME = "{name}"


async def read_import(db: AsyncSession, user_id: uuid.UUID, found: Read, replace: bool) -> Imported:
    existing = await db.scalar(
        select(func.count()).select_from(Contact).where(Contact.user_id == user_id)
    )
    if existing and not replace:
        raise AppError(
            "confirm_replace",
            f"This replaces the {existing} people imported before. Confirm to go on.",
            409,
            extra={"existing": existing},
        )
    # Who was asked is kept for people who are still in the new file.
    asked = {
        (row.full_name.casefold(), row.company_key): (row.asked_at, row.asked_note)
        for row in (
            await db.scalars(
                select(Contact).where(Contact.user_id == user_id, Contact.asked_at.is_not(None))
            )
        ).all()
    }
    await db.execute(delete(Contact).where(Contact.user_id == user_id))
    for person in found.people:
        key = company_key(person.company) if person.company else ""
        before = asked.get((person.full_name.casefold(), key), (None, ""))
        db.add(
            Contact(
                user_id=user_id,
                full_name=person.full_name,
                first_name=person.first_name,
                company_name=person.company,
                company_key=key,
                title=person.title,
                connected_on=person.connected_on,
                profile_url=person.profile_url,
                asked_at=before[0],
                asked_note=before[1],
            )
        )
    await db.flush()
    return Imported(imported=len(found.people), skipped=found.skipped, duplicates=found.duplicates)


async def remove_all(db: AsyncSession, user_id: uuid.UUID) -> int:
    result = await db.execute(
        delete(Contact).where(Contact.user_id == user_id).returning(Contact.id)
    )
    return len(result.all())


async def top_matches(
    db: AsyncSession, user_id: uuid.UUID, cards: Sequence[Application] | None = None
) -> list[listing.Row]:
    """The best open matches that are not hidden, risky or already applied to. `cards` are
    the owner's applications, when the caller has them already."""
    hidden = await safety.hidden_rules(db, user_id)
    active = await rules.active(db, user_id)
    rule_hidden = rule_filter.hidden(user_id, active) if active else None
    statement = listing.scope(listing.base(user_id), listing.Filters(), hidden, rule_hidden)
    score = statement.selected_columns.score
    if cards is None:
        cards = await pipeline.shown(db, user_id)
    applied = [card.job_id for card in cards if card.stage != "saved"]
    statement = (
        statement.where(
            score >= STRONG,
            Job.closed_at.is_(None),
            Job.id.not_in(applied),
            TrustCheck.level.in_(("high", "check")),
        )
        .order_by(score.desc(), listing.APPEARED.desc(), Job.id)
        .limit(MOST_MATCHES)
    )
    return [listing.Row(*found) for found in (await db.execute(statement)).all()]


def at_company(contacts: Sequence[Contact], company: str) -> list[Contact]:
    wanted = company_key(company)
    squashed = wanted.replace(" ", "")
    return [
        contact
        for contact in contacts
        if contact.company_key
        and (
            contact.company_key == wanted
            or fuzz.ratio(contact.company_key.replace(" ", ""), squashed) >= ALIKE
        )
    ]


def draft_for(contact: Contact) -> str:
    return contact.draft.replace(NAME, contact.first_name or contact.full_name)


def person(contact: Contact) -> Person:
    return Person(
        id=contact.id,
        name=contact.full_name,
        title=contact.title,
        company=contact.company_name,
        connected_on=contact.connected_on,
        profile_url=contact.profile_url,
        asked_at=contact.asked_at,
        version=contact.version,
        draft=draft_for(contact),
        draft_job_id=contact.draft_job_id,
    )


async def network(
    db: AsyncSession,
    user_id: uuid.UUID,
    now: datetime,
    cards: Sequence[Application] | None = None,
) -> Network:
    contacts = (
        await db.scalars(
            select(Contact)
            .where(Contact.user_id == user_id)
            .order_by(Contact.connected_on.desc().nulls_last(), Contact.full_name, Contact.id)
        )
    ).all()
    matches = []
    unknown: list[str] = []
    for row in await top_matches(db, user_id, cards):
        people = at_company(contacts, row.company)
        if not people:
            if row.company not in unknown:
                unknown.append(row.company)
            continue
        # People not yet asked come first.
        people.sort(key=lambda contact: contact.asked_at is not None)
        matches.append(
            Match(
                job_id=row.job.id,
                title=row.job.title,
                company=row.company,
                score=row.score,
                people=[person(contact) for contact in people[:PEOPLE_SHOWN]],
                more=max(0, len(people) - PEOPLE_SHOWN),
            )
        )
    imported_at = min((contact.created_at for contact in contacts), default=None)
    return Network(
        total=len(contacts),
        imported_at=imported_at,
        days_old=(now - imported_at).days if imported_at else None,
        stale=imported_at is not None and now - imported_at > STALE_AFTER,
        asked=sum(contact.asked_at is not None for contact in contacts),
        matches=matches,
        no_one_at=unknown[:MOST_MATCHES],
    )


async def one(db: AsyncSession, user_id: uuid.UUID, contact_id: uuid.UUID) -> Contact:
    statement = select(Contact).where(Contact.user_id == user_id, Contact.id == contact_id)
    found = (await db.scalars(statement.with_for_update())).one_or_none()
    if found is None:
        raise not_found()
    return found


def now_utc() -> datetime:
    return datetime.now(UTC)
