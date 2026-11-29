"""Other messages in Studio: cover letter, referral ask, recruiter reply, a note to a
manager and a negotiation email (FR-128). One AI call each, checked by code."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents import checks
from app.ai import about, prompts
from app.ai.gateway import Gateway
from app.ai.models import DRAFT
from app.ai.privacy import Identity
from app.applications import board, words
from app.applications import service as applications
from app.applications.values import OfferTerms
from app.core.errors import AppError
from app.db.session import set_current_user
from app.documents.schemas import DraftAnswer, MessageText
from app.jobs.models import Job

PROMPT = ("draft", 1)
KINDS = {
    "cover_letter": "A cover note to go with an application.",
    "referral": "A short ask to someone who works there to refer the person.",
    "recruiter_reply": "A reply to the recruiter's message given as context.",
    "manager_note": "A note to the person's current manager about leaving or notice.",
    "negotiation": "A polite email asking for a better offer, using only the offer numbers.",
}
TITLES = {
    "cover_letter": "Cover letter",
    "referral": "Referral ask",
    "recruiter_reply": "Reply to a recruiter",
    "manager_note": "Note to your manager",
    "negotiation": "Negotiation email",
}
FACTS_SENT = 40
DESCRIPTION_SENT = 2_000


def _offer_words(offer: OfferTerms, company: str) -> str:
    return (
        f"Offer from {company}: fixed {words.lakh(offer.fixed)}, variable "
        f"{words.lakh(offer.variable)}, joining bonus {words.lakh(offer.joining_bonus)}, "
        f"reply by {offer.reply_by.isoformat()}."
    )


async def material(
    db: AsyncSession, user_id: uuid.UUID, kind: str, application_id: uuid.UUID
) -> tuple[dict[str, str], list[str], Identity, str]:
    """What is sent, what a claim may rest on, what to hide, and the company."""
    card = await applications.find(db, user_id, application_id)
    place = (await board.places(db, [card.job_id]))[card.job_id]
    job = await db.get(Job, card.job_id)
    assert job is not None  # noqa: S101  (a card has a job)
    profile = await about.approved_profile(db, user_id)
    identity = await about.identity_of(db, user_id, profile)
    facts = list(profile.facts if profile else [])[:FACTS_SENT]
    described = f"{place.title} at {place.company}\n\n{job.description_text[:DESCRIPTION_SENT]}"
    if kind == "negotiation":
        offers = [
            each
            for each in await applications.shown(db, user_id)
            if each.stage == "offer" and each.offer
        ]
        if card.offer is None:
            raise AppError("not_found", "Record the offer on its card first.", 404)
        places = await board.places(db, [each.job_id for each in offers])
        described = "\n".join(
            _offer_words(OfferTerms.model_validate(each.offer), places[each.job_id].company)
            for each in sorted(offers, key=lambda each: each.id != card.id)
        )
    known = [checks.fact_line(fact) for fact in facts] + [described]
    data = {
        "facts": checks.facts_text(facts) or "None given.",
        "job": described,
    }
    return data, known, identity, place.company


async def write(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway,
    user_id: uuid.UUID,
    kind: str,
    application_id: uuid.UUID,
    tone: str,
    context: str,
) -> tuple[MessageText, str]:
    """The message and the model that wrote it. The database is not held meanwhile."""
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        data, known, identity, _ = await material(db, user_id, kind, application_id)
    sent = data | {
        "kind": KINDS[kind],
        "tone": tone,
        "context": context or "None given.",
    }
    answer = await gateway.run(DRAFT, prompts.load(*PROMPT), sent, DraftAnswer, identity=identity)
    value = answer.value
    if answer.redaction is not None:
        value = DraftAnswer.model_validate(answer.redaction.restore(value.model_dump()))
    subject = " ".join(value.subject.split())[:300]
    body = value.body.strip()[:2_500]
    found = checks.problems(f"{subject}\n{body}", [*known, context])
    if not body or found:
        raise AppError(
            "claims_unchecked",
            "The draft said something your facts do not. Please try again.",
            502,
        )
    return MessageText(subject=subject, body=body), answer.model
