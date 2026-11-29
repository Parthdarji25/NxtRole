"""The pipeline as the screen shows it: cards, the line about what comes next, and history."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import service, words
from app.applications.models import Application
from app.applications.schemas import (
    Board,
    Card,
    CardDetail,
    CardRound,
    HistoryLine,
    StageCount,
)
from app.applications.values import OfferTerms, Round
from app.companies.models import Company
from app.core.time import IST
from app.followups import history as reply_history
from app.followups.service import state_of
from app.history.models import Event
from app.jobs.models import Job

HISTORY_LINES = 100
# An offer whose reply-by date is this close needs the owner.
OFFER_SOON = timedelta(days=2)
LIVE = ("scheduled", "rescheduled")
ACTORS = {"you": "You", "gmail": "Gmail", "agent:ask": "Ask, approved by you"}


@dataclass(frozen=True)
class Place:
    """The job behind a card."""

    title: str
    company: str
    company_id: uuid.UUID
    closed: bool


@dataclass(frozen=True)
class Next:
    text: str
    due: bool = False


async def places(db: AsyncSession, job_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Place]:
    statement = (
        select(Job.id, Job.title, Company.name, Company.id, Job.closed_at)
        .join(Company, Company.id == Job.company_id)
        .where(Job.id.in_(list(job_ids)))
    )
    return {
        job_id: Place(title, company, company_id, closed_at is not None)
        for job_id, title, company, company_id, closed_at in (await db.execute(statement)).all()
    }


def upcoming(rounds: Sequence[Round]) -> Round | None:
    live = [each for each in rounds if each.status in LIVE]
    return min(live, key=words.starts_at) if live else None


def _offer_line(offer: OfferTerms, today: date) -> Next:
    total = words.lakh(offer.fixed + offer.variable + offer.bonus + offer.joining_bonus)
    left = (offer.reply_by - today).days
    by = words.day(offer.reply_by, today)
    if left < 0:
        return Next(f"{total} year one · the reply-by date, {by}, has passed", due=True)
    days = "today" if left == 0 else f"{left} {'day' if left == 1 else 'days'}"
    return Next(
        f"{total} year one · reply by {by} ({days})", due=offer.reply_by - today <= OFFER_SOON
    )


def next_line(
    card: Application,
    place: Place,
    usual: reply_history.ReplyTimes | None,
    now: datetime,
) -> Next:
    today = now.astimezone(IST).date()
    stage_day = words.day(card.stage_at.astimezone(IST).date(), today)
    if card.stage == "closed":
        reason = words.REASON_NAMES.get(card.closed_reason or "", "Closed")
        return Next(f"{reason} · {stage_day}")
    if card.stage == "saved":
        if place.closed:
            return Next("The posting has closed")
        return Next(f"Saved {stage_day} · not applied yet")
    if card.stage == "offer" and card.offer:
        return _offer_line(OfferTerms.model_validate(card.offer), today)
    if card.stage == "interview":
        rounds = [Round.model_validate(each) for each in card.rounds]
        coming = upcoming(rounds)
        if coming is None:
            return Next("No round booked · add one")
        number = rounds.index(coming) + 1
        moved = " · moved" if coming.status == "rescheduled" else ""
        on = words.starts_at(coming).astimezone(IST).date()
        return Next(
            f"Round {number} · {words.round_when(coming)}{moved}",
            due=today <= on <= today + timedelta(days=1),
        )
    if card.replied_at is not None:
        return Next(f"They replied {words.day(card.replied_at.astimezone(IST).date(), today)}")
    where = state_of(card, today)
    if where is None:
        return Next(f"Applied {stage_day}")
    quiet = f"{where.day} {'day' if where.day == 1 else 'days'} quiet"
    if where.due:
        return Next(f"Follow up today · {quiet}", due=True)
    if where.step == "ghosted":
        usually = f" · usually replies in {usual.days}" if usual else ""
        return Next(f"{quiet}{usually} · likely ghosted")
    assert where.next_on is not None  # noqa: S101  (every other step has a next day)
    until = words.day(where.next_on, today)
    if where.step == "snoozed":
        return Next(f"Follow-up snoozed to {until}")
    if where.step == "sent":
        return Next(f"Followed up · next check {until}")
    left = (where.next_on - today).days
    return Next(f"Applied {stage_day} · follow up in {left} {'day' if left == 1 else 'days'}")


def _round_out(each: Round, number: int, today: date) -> CardRound:
    return CardRound(
        **each.model_dump(),
        number=number,
        name=words.ROUND_NAMES[each.kind],
        when=words.round_when(each),
        for_them=words.round_for_them(each),
        starts_at=words.starts_at(each),
    )


def card_out(
    card: Application,
    place: Place,
    usual: reply_history.ReplyTimes | None,
    now: datetime,
) -> Card:
    today = now.astimezone(IST).date()
    line = next_line(card, place, usual, now)
    rounds = [Round.model_validate(each) for each in card.rounds]
    return Card(
        id=card.id,
        job_id=card.job_id,
        company=place.company,
        role=place.title,
        stage=card.stage,
        closed_reason=card.closed_reason,
        version=card.version,
        next=line.text,
        due=line.due,
        reapplied=card.reapply_of_id is not None,
        applied_at=card.applied_at,
        replied_at=card.replied_at,
        notes=card.notes,
        rounds=[_round_out(each, n, today) for n, each in enumerate(rounds, 1)],
        offer=OfferTerms.model_validate(card.offer) if card.offer else None,
        closings=list(service.CLOSINGS[card.stage]),
    )


async def _context(
    db: AsyncSession, cards: Sequence[Application]
) -> tuple[dict[uuid.UUID, Place], dict[uuid.UUID, reply_history.ReplyTimes]]:
    found = await places(db, [card.job_id for card in cards])
    companies = {job_id: place.company_id for job_id, place in found.items()}
    return found, reply_history.by_company(cards, companies)


def _summary(cards: Sequence[Card]) -> str:
    waiting = sum(card.stage == "applied" and card.replied_at is None for card in cards)
    interviewing = sum(card.stage == "interview" for card in cards)
    offers = sum(card.stage == "offer" for card in cards)
    due = sum(card.due for card in cards)
    return (
        f"{waiting} waiting to hear back · {interviewing} interviewing · "
        f"{offers} {'offer' if offers == 1 else 'offers'} · {due} "
        f"{'needs' if due == 1 else 'need'} you this week"
    )


async def board(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> Board:
    cards = await service.shown(db, user_id)
    found, times = await _context(db, cards)
    out = [
        card_out(card, found[card.job_id], times.get(found[card.job_id].company_id), now)
        for card in cards
        if card.job_id in found
    ]
    return Board(
        cards=out,
        counts=[
            StageCount(stage=stage, count=sum(card.stage == stage for card in out))
            for stage in words.STAGE_NAMES
        ],
        summary=_summary(out) if out else "",
        offers=sum(card.stage == "offer" and card.offer is not None for card in out),
    )


async def _history(db: AsyncSession, user_id: uuid.UUID, card: Application) -> list[HistoryLine]:
    events = (
        await db.scalars(
            select(Event)
            .where(
                Event.user_id == user_id,
                Event.target_type == "application",
                Event.target_id == card.id,
            )
            .order_by(Event.occurred_at.desc(), Event.id)
            .limit(HISTORY_LINES)
        )
    ).all()
    by_id = {event.id: event for event in events}
    lines = []
    for event in events:
        undone = by_id.get(event.undo_of) if event.undo_of else None
        if undone is not None:
            text = f"Undone: {words.describe(undone.before or {}, undone.after or {})}"
        else:
            text = words.describe(event.before or {}, event.after or {})
        lines.append(
            HistoryLine(
                event_id=event.id,
                at=event.occurred_at,
                text=text,
                by=ACTORS.get(event.actor, "Agent"),
                can_undo=event.undone_by is None and event.undo_of is None,
            )
        )
    # A saved job's card is made by saving it, which is the job's history, not the card's.
    if not events or events[-1].after is None or "job_id" not in events[-1].after:
        lines.append(
            HistoryLine(
                event_id=None, at=card.created_at, text="Saved the job", by="You", can_undo=False
            )
        )
    return lines


async def detail(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID, now: datetime
) -> CardDetail:
    card = await service.find(db, user_id, application_id)
    cards = await service.shown(db, user_id)
    found, times = await _context(db, cards)
    place = found[card.job_id]
    linked = ""
    if card.reapply_of_id is not None:
        linked = "Linked to your earlier rejected application"
    return CardDetail(
        card=card_out(card, place, times.get(place.company_id), now),
        linked=linked,
        reply_times=reply_history.words(times.get(place.company_id)),
        history=await _history(db, user_id, card),
    )
