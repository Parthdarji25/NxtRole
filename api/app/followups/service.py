"""The Follow-ups screen: what is due, the drafts, and what the owner did (FR-108 to FR-113).

NxtRole writes drafts only. "Mark sent" records that the owner copied and sent one.
"""

import uuid
from collections.abc import Sequence
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import about, prompts
from app.ai.gateway import Gateway
from app.ai.models import FOLLOW_UP
from app.applications import service as applications
from app.applications.models import Application
from app.applications.values import FollowUpState
from app.core.errors import AppError
from app.core.time import IST
from app.db.session import set_current_user
from app.followups import rules
from app.followups.models import FollowUpDraft
from app.followups.schemas import Draft, DraftAnswer
from app.history.models import Event

PROMPT = ("follow_up", 1)
SKILLS_SENT = 8
SUBJECT_LIMIT = 150
BODY_LIMIT = 1_500
# Problems with the provider, not with one draft.
STOP_CODES = frozenset(
    {"ai_limits_reached", "ai_unavailable", "ai_not_set_up", "privacy_not_confirmed"}
)


def state_of(card: Application, today: date) -> rules.Where | None:
    """Where a card is in the follow-up plan; none when it needs no following up."""
    if card.stage != "applied" or card.replied_at is not None or card.applied_at is None:
        return None
    return rules.where(
        card.applied_at.astimezone(IST).date(),
        FollowUpState.model_validate(card.followup or {}),
        today,
    )


def which(done: FollowUpState) -> str:
    """The nudge a draft would be for now."""
    return "nudge_1" if done.nudge_1_sent is None else "nudge_2"


async def draft_of(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID, kind: str
) -> FollowUpDraft | None:
    statement = select(FollowUpDraft).where(
        FollowUpDraft.user_id == user_id,
        FollowUpDraft.application_id == application_id,
        FollowUpDraft.kind == kind,
    )
    return (await db.scalars(statement)).one_or_none()


def _due(card: Application, now: datetime) -> rules.Where:
    where = state_of(card, now.astimezone(IST).date())
    if where is None or where.step not in (*rules.DUE, "snoozed"):
        raise applications.not_allowed("No follow-up is due for this application.")
    return where


async def mark_sent(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID, version: int, now: datetime
) -> Event | None:
    card = await applications.card(db, user_id, application_id)
    where = _due(card, now)
    done = FollowUpState.model_validate(card.followup or {})
    kind = where.step if where.due else which(done)
    today = now.astimezone(IST).date()
    sent = done.model_copy(update={f"{kind}_sent": today, "snoozed_until": None})
    return await applications.follow_up(db, user_id, application_id, sent, version)


async def snooze(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID, version: int, now: datetime
) -> Event | None:
    card = await applications.card(db, user_id, application_id)
    _due(card, now)
    done = FollowUpState.model_validate(card.followup or {})
    until = now.astimezone(IST).date() + rules.SNOOZE
    later = done.model_copy(update={"snoozed_until": until})
    return await applications.follow_up(db, user_id, application_id, later, version)


def application_lines(role: str, company: str, applied_on: date, today: date, kind: str) -> str:
    number = "first" if kind == "nudge_1" else "second"
    return "\n".join(
        (
            f"Role: {role}",
            f"Company: {company}",
            f"Applied on: {applied_on.day} {applied_on:%B %Y}",
            f"Days with no reply: {(today - applied_on).days}",
            f"This is the {number} follow-up.",
        )
    )


def check(answer: DraftAnswer) -> Draft:
    """Refuses a draft that holds a link or an address, which could only be invented."""
    subject = " ".join(answer.subject.split())[:SUBJECT_LIMIT]
    body = answer.body.strip()[:BODY_LIMIT]
    whole = f"{subject}\n{body}".casefold()
    if not subject or not body or "http" in whole or "www." in whole or "@" in whole:
        raise AppError("ai_bad_answer", "The AI did not give a usable draft.", 502)
    if "[your name]" not in whole:
        body = f"{body}\n\n[Your name]"
    return Draft(subject=subject, body=body)


async def write_draft(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    now: datetime,
) -> Draft:
    """Writes the draft for the nudge that is due, unless it is already written. The database
    is not held while the AI is asked."""
    from app.applications import board  # the board reads this module for its next lines

    today = now.astimezone(IST).date()
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        card = await applications.card(db, user_id, application_id)
        where = _due(card, now)
        done = FollowUpState.model_validate(card.followup or {})
        kind = where.step if where.due else which(done)
        known = await draft_of(db, user_id, application_id, kind)
        if known is not None:
            return Draft(subject=known.subject, body=known.body)
        place = (await board.places(db, [card.job_id]))[card.job_id]
        profile = await about.approved_profile(db, user_id)
        identity = await about.identity_of(db, user_id, profile)
        skills = [
            str(fact.get("value", ""))
            for fact in (profile.facts if profile else [])
            if fact.get("kind") == "skill"
        ][:SKILLS_SENT]
        assert card.applied_at is not None  # noqa: S101  (state_of needs it)
        applied_on = card.applied_at.astimezone(IST).date()

    prompt = prompts.load(*PROMPT)
    data = {
        "application": application_lines(place.title, place.company, applied_on, today, kind),
        "skills": ", ".join(skills) or "Not given",
    }
    answer = await gateway.run(FOLLOW_UP, prompt, data, DraftAnswer, identity=identity)
    value = answer.value
    if answer.redaction is not None:
        value = DraftAnswer.model_validate(answer.redaction.restore(value.model_dump()))
    checked = check(value)

    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        if await draft_of(db, user_id, application_id, kind) is None:
            db.add(
                FollowUpDraft(
                    user_id=user_id,
                    application_id=application_id,
                    kind=kind,
                    subject=checked.subject,
                    body=checked.body,
                    prompt_version=answer.prompt,
                    model=answer.model,
                )
            )
    return checked


async def waiting_for_drafts(
    db: AsyncSession, user_id: uuid.UUID, cards: Sequence[Application], now: datetime
) -> list[uuid.UUID]:
    """Cards whose nudge is due and not drafted yet."""
    today = now.astimezone(IST).date()
    found = []
    for card in cards:
        where = state_of(card, today)
        if (
            where is not None
            and where.due
            and await draft_of(db, user_id, card.id, where.step) is None
        ):
            found.append(card.id)
    return found
