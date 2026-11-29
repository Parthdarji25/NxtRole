"""Finding words in the notes on pipeline cards (FR-170)."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.models import Application
from app.companies.models import Company
from app.jobs.models import Job

MOST = 10
BEFORE = 40
LENGTH = 120


@dataclass(frozen=True)
class FoundNote:
    application_id: uuid.UUID
    company: str
    role: str
    snippet: str


def snippet(notes: str, word: str) -> str:
    """The words around the first match, on one line."""
    flat = " ".join(notes.split())
    at = max(0, flat.casefold().find(word.casefold()) - BEFORE)
    cut = flat[at : at + LENGTH]
    return ("… " if at else "") + cut + (" …" if at + LENGTH < len(flat) else "")


async def search(db: AsyncSession, user_id: uuid.UUID, words: str) -> list[FoundNote]:
    """Cards whose notes hold every word, newest first."""
    terms = words.split()
    statement = (
        select(Application.id, Company.name, Job.title, Application.notes)
        .join(Job, Job.id == Application.job_id)
        .join(Company, Company.id == Job.company_id)
        .where(
            Application.user_id == user_id,
            Application.removed.is_(False),
            *(Application.notes.icontains(term, autoescape=True) for term in terms),
        )
        .order_by(Application.created_at.desc(), Application.id)
        .limit(MOST)
    )
    return [
        FoundNote(application_id, company, role, snippet(notes, terms[0]))
        for application_id, company, role, notes in (await db.execute(statement)).all()
    ]
