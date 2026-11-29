"""Reads an offer letter: identity is removed, the AI points out clauses, and code keeps
only the clauses whose quoted words really are in the letter (FR-117, FR-118, E-41).

The uploaded file is read in memory and not stored. Only the words with identity removed
are kept, so the letter can be read again after a wait.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import about, prompts
from app.ai.gateway import Gateway
from app.ai.models import OFFER_CLAUSES
from app.ai.privacy import GOVERNMENT_ID, Identity, Redaction, detect
from app.core.errors import AppError
from app.db.session import set_current_user
from app.matching.quotes import in_posting, posting_words
from app.offers.check import letter_of, letter_out, offer_card
from app.offers.models import OfferLetter
from app.offers.schemas import LETTER_CHARACTERS, Letter, LetterAnswer

PROMPT = ("offer_clauses", 1)
MOST_CLAUSES = 8
MOST_QUESTIONS = 6
WORDS_LIMIT = 400
# The AI cannot be asked now: the letter waits and can be read later.
WAIT_CODES = frozenset({"ai_limits_reached", "ai_unavailable"})


def hidden_identity(identity: Identity, text: str) -> Identity:
    """The owner's confirmed details, and any address lines the letter itself shows."""
    addresses = list(identity.addresses)
    for line in detect(text).addresses:
        if line not in addresses and len(addresses) < 10:
            addresses.append(line)
    return identity.model_copy(update={"addresses": addresses})


def redact(text: str, identity: Identity) -> str:
    redaction = Redaction(identity)
    hidden = redaction.hide(text[:LETTER_CHARACTERS])
    # PAN numbers written close to other text.
    return GOVERNMENT_ID.sub("[ID]", hidden)


@dataclass(frozen=True)
class _Found:
    clauses: list[dict[str, str]]
    questions: list[str]


def checked(answer: LetterAnswer, letter: str) -> _Found:
    """Only clauses whose quote is in the letter, word for word."""
    words = posting_words(letter)
    clauses: list[dict[str, str]] = []
    for each in answer.clauses:
        quote = each.quote.strip().strip('"“”')
        if not in_posting(quote, words) or not each.name.strip() or not each.plain.strip():
            continue
        clauses.append(
            {
                "name": " ".join(each.name.split())[:80],
                "quote": " ".join(quote.split())[:WORDS_LIMIT],
                "plain": " ".join(each.plain.split())[:WORDS_LIMIT],
                "tag": "ask_hr" if each.ask_hr else "good_to_know",
            }
        )
        if len(clauses) == MOST_CLAUSES:
            break
    questions = [" ".join(each.split())[:WORDS_LIMIT] for each in answer.questions if each.strip()]
    # Questions rest on clauses: with none left, there is nothing to ask about.
    return _Found(clauses, questions[:MOST_QUESTIONS] if clauses else [])


async def save_text(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID, text: str
) -> None:
    """Stores the words with identity removed, replacing an earlier letter."""
    card, _ = await offer_card(db, user_id, application_id)
    profile = await about.approved_profile(db, user_id)
    identity = hidden_identity(await about.identity_of(db, user_id, profile), text)
    found = await letter_of(db, user_id, card.id)
    if found is None:
        found = OfferLetter(user_id=user_id, application_id=card.id)
        db.add(found)
    found.redacted_text = redact(text, identity)
    found.status = "waiting"
    found.clauses = []
    found.questions = []
    found.prompt_version = ""
    found.model = ""
    await db.flush()


async def read(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
) -> Letter:
    """Asks the AI about the stored words. The database is not held meanwhile."""
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        found = await letter_of(db, user_id, application_id)
        if found is None:
            raise AppError("not_found", "Add the offer letter first.", 404)
        text = found.redacted_text
        profile = await about.approved_profile(db, user_id)
        identity = await about.identity_of(db, user_id, profile)

    try:
        answer = await gateway.run(
            OFFER_CLAUSES, prompts.load(*PROMPT), {"letter": text}, LetterAnswer, identity=identity
        )
    except AppError as error:
        if error.code not in WAIT_CODES:
            raise
        answer = None

    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        found = await letter_of(db, user_id, application_id)
        if found is None or found.redacted_text != text:
            raise AppError("conflict", "The letter changed meanwhile. Try again.", 409)
        if answer is not None:
            result = checked(answer.value, text)
            found.status = "done"
            found.clauses = result.clauses
            found.questions = result.questions
            found.prompt_version = answer.prompt
            found.model = answer.model
        letter = letter_out(found)
    assert letter is not None  # noqa: S101  (found is a letter)
    return letter
