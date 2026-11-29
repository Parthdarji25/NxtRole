"""The morning run's pipeline work (J4, J9): follow-up drafts, reminders and the coach.

Reminders are queued once each. A failing or exhausted AI leaves drafts pending for the
next run and never stops the reminders.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.gateway import Gateway
from app.applications import board, words
from app.applications import service as applications
from app.applications.values import OfferTerms, Round
from app.core.errors import AppError
from app.core.time import IST
from app.db.session import set_current_user
from app.followups import service as follow_ups
from app.notify import service as alerts
from app.notify.push import Message
from app.progress import coach
from app.user_settings import agents as agent_settings

# Drafts written in one run, so the free allowance lasts.
DRAFTS_PER_RUN = 10
OFFER_REMINDER = timedelta(days=2)

log = structlog.get_logger("nxtrole.worker")


@dataclass
class Reminded:
    queued: int = 0
    drafts: int = 0


async def queue_reminders(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> int:
    """Interviews today and tomorrow, offers about to close, and follow-ups that are due.
    The session must be the user's."""
    today = now.astimezone(IST).date()
    cards = await applications.shown(db, user_id)
    places = await board.places(db, [card.job_id for card in cards])
    follow = (await agent_settings.current_values(db, user_id)).follow_ups
    queued = 0
    for card in cards:
        place = places.get(card.job_id)
        if place is None or card.stage == "closed":
            continue
        for raw in card.rounds:
            each = Round.model_validate(raw)
            starts = words.starts_at(each)
            on = starts.astimezone(IST).date()
            if each.status in board.LIVE and starts > now and on - today <= timedelta(days=1):
                day = "today" if on == today else "tomorrow"
                queued += await alerts.queue(
                    db,
                    user_id,
                    "interview",
                    f"interview:{each.id}:{on.isoformat()}",
                    Message(
                        f"Interview {day}: {place.company}",
                        f"{words.ROUND_NAMES[each.kind]}, {words.round_when(each)}.",
                        "/pipeline",
                    ),
                    now,
                )
        if card.stage == "offer" and card.offer:
            offer = OfferTerms.model_validate(card.offer)
            left = offer.reply_by - today
            if timedelta() <= left <= OFFER_REMINDER:
                queued += await alerts.queue(
                    db,
                    user_id,
                    "offer",
                    f"offer:{card.id}:{offer.reply_by.isoformat()}",
                    Message(
                        f"Offer from {place.company}",
                        f"Reply by {words.day(offer.reply_by, today)}.",
                        f"/pipeline/offers/{card.id}",
                    ),
                    now,
                )
        where = follow_ups.state_of(card, today)
        if follow and where is not None and where.due:
            queued += await alerts.queue(
                db,
                user_id,
                "follow_up",
                f"follow:{card.id}:{where.step}",
                Message(
                    f"Follow up with {place.company}",
                    f"{where.day} days with no reply.",
                    "/follow-ups",
                ),
                now,
            )
    return queued


async def run(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway | None,
    user_id: uuid.UUID,
    now: datetime,
) -> Reminded:
    """`gateway` is None when no AI is set up."""
    result = Reminded()
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        result.queued = await queue_reminders(db, user_id, now)
        cards = await applications.shown(db, user_id)
        wanted = (await agent_settings.current_values(db, user_id)).follow_ups
        waiting = await follow_ups.waiting_for_drafts(db, user_id, cards, now) if wanted else []
    if gateway is None:
        return result
    for application_id in waiting[:DRAFTS_PER_RUN]:
        try:
            await follow_ups.write_draft(sessions, gateway, user_id, application_id, now)
        except AppError as error:
            if error.code in follow_ups.STOP_CODES:
                return result
            continue
        result.drafts += 1
    try:
        await coach.word(sessions, gateway, user_id, now)
    except AppError as error:
        # The coach shows code's own words until a later run.
        log.warning("coach_words_waiting", code=error.code)
    return result
