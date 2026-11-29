"""Today's "This week", "Needs you" and the next interview, from the pipeline and tasks
(FR-083, FR-084, FR-120)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import board, words
from app.applications import service as applications
from app.applications.models import Application
from app.applications.values import OfferTerms, Round
from app.core.time import IST
from app.documents.models import Document
from app.followups.service import state_of
from app.history.models import Proposal
from app.integrations.models import InboundEmail, OauthConnection
from app.network import service as network
from app.network.schemas import Network
from app.tasks import service as tasks

# An offer this close to its reply-by date needs the owner.
OFFER_NEEDS = timedelta(days=3)
NEXT_WEEK_SHOWN = 3

ItemKind = Literal["interview", "deadline", "todo", "done"]


class WeekItem(BaseModel):
    kind: ItemKind
    text: str
    href: str
    # Set for a task, so that it can be ticked off.
    task_id: uuid.UUID | None = None
    version: int | None = None


class Day(BaseModel):
    on: date
    items: list[WeekItem]


class Need(BaseModel):
    kind: Literal[
        "follow_up", "offer", "suggestion", "pack", "referral", "network", "email", "calendar"
    ]
    text: str
    action: str
    href: str


class NextInterview(BaseModel):
    application_id: uuid.UUID
    company: str
    role: str
    round: str
    number: int
    starts_at: datetime
    when: str


@dataclass(frozen=True)
class Week:
    days: list[Day]
    next_week: str
    needs: list[Need]
    next_interview: NextInterview | None
    # What was read to make it, so that the menu counts do not read it again.
    network: Network
    cards: Sequence[Application]


@dataclass(frozen=True)
class _Event:
    on: date
    at: str
    item: WeekItem


def _events(cards: Sequence[Application], places: dict[uuid.UUID, board.Place]) -> list[_Event]:
    found = []
    for card in cards:
        place = places.get(card.job_id)
        if place is None or card.stage == "closed":
            continue
        for number, raw in enumerate(card.rounds, 1):
            each = Round.model_validate(raw)
            if each.status == "cancelled":
                continue
            ist = words.starts_at(each).astimezone(IST)
            text = f"{place.company}: round {number}, {words.clock(ist)}"
            kind: ItemKind = "done" if each.status == "done" else "interview"
            item = WeekItem(kind=kind, text=text, href="/pipeline")
            found.append(_Event(ist.date(), words.clock(ist), item))
        if card.stage == "offer" and card.offer:
            offer = OfferTerms.model_validate(card.offer)
            item = WeekItem(
                kind="deadline",
                text=f"Reply to {place.company}’s offer",
                href=f"/pipeline/offers/{card.id}",
            )
            found.append(_Event(offer.reply_by, "", item))
    return found


def _next_interview(
    cards: Sequence[Application], places: dict[uuid.UUID, board.Place], now: datetime
) -> NextInterview | None:
    coming = []
    for card in cards:
        if card.stage != "interview" or card.job_id not in places:
            continue
        for number, raw in enumerate(card.rounds, 1):
            each = Round.model_validate(raw)
            starts = words.starts_at(each)
            if each.status in board.LIVE and now <= starts <= now + timedelta(days=2):
                coming.append((starts, str(card.id), card, number, each))
    if not coming:
        return None
    starts, _, card, number, each = min(coming, key=lambda entry: (entry[0], entry[1]))
    place = places[card.job_id]
    return NextInterview(
        application_id=card.id,
        company=place.company,
        role=place.title,
        round=words.ROUND_NAMES[each.kind],
        number=number,
        starts_at=starts,
        when=words.round_when(each),
    )


def _needs(
    cards: Sequence[Application],
    places: dict[uuid.UUID, board.Place],
    suggestions: int,
    packs: int,
    today: date,
    known: Sequence[Need] = (),
) -> list[Need]:
    found = []
    for card in cards:
        place = places.get(card.job_id)
        if place is None:
            continue
        if card.stage == "offer" and card.offer:
            offer = OfferTerms.model_validate(card.offer)
            if offer.reply_by - today <= OFFER_NEEDS:
                passed = offer.reply_by < today
                when = words.day(offer.reply_by, today)
                found.append(
                    Need(
                        kind="offer",
                        text=(
                            f"{place.company}’s reply-by date, {when}, has passed."
                            if passed
                            else f"{place.company} needs your answer by {when}."
                        ),
                        action="Open the offer",
                        href=f"/pipeline/offers/{card.id}",
                    )
                )
        where = state_of(card, today)
        if where is not None and where.due:
            found.append(
                Need(
                    kind="follow_up",
                    text=f"Follow up with {place.company}: {where.day} days quiet.",
                    action="See the draft",
                    href="/follow-ups",
                )
            )
    if suggestions:
        many = "answers" if suggestions != 1 else "answer"
        found.append(
            Need(
                kind="suggestion",
                text=f"{suggestions} drafted interview {many} to look at.",
                action="Review",
                href="/progress?tab=log",
            )
        )
    if packs:
        one = packs == 1
        waiting = "pack waits" if one else "packs wait"
        found.append(
            Need(
                kind="pack",
                text=f"{packs} application {waiting} for your review.",
                action="Open Studio",
                href="/studio",
            )
        )
    # Offers first: their dates cannot move.
    order = {
        "offer": 0,
        "email": 1,
        "follow_up": 2,
        "pack": 3,
        "suggestion": 4,
        "referral": 5,
        "calendar": 6,
        "network": 7,
    }
    return sorted([*found, *known], key=lambda need: order[need.kind])


async def _integrations(
    db: AsyncSession,
    user_id: uuid.UUID,
    cards: Sequence[Application],
    places: dict[uuid.UUID, board.Place],
) -> list[Need]:
    """Emails that wait, and a calendar that must be connected again."""
    needs = []
    waiting = (await board.from_gmail(db, user_id, [card.id for card in cards])).waiting
    for card in cards:
        place = places.get(card.job_id)
        if place is not None and waiting.get(card.id):
            needs.append(
                Need(
                    kind="email",
                    text=f"{place.company} sent an email that needs your look.",
                    action="Open the card",
                    href=f"/pipeline?card={card.id}",
                )
            )
    unmatched = await db.scalar(
        select(func.count()).where(
            InboundEmail.user_id == user_id,
            InboundEmail.application_id.is_(None),
            InboundEmail.action == "needs_look",
            InboundEmail.handled.is_(False),
        )
    )
    if unmatched:
        one = unmatched == 1
        needs.append(
            Need(
                kind="email",
                text=f"{unmatched} job {'email waits' if one else 'emails wait'} for your choice.",
                action="Choose",
                href="/settings?section=connections",
            )
        )
    reconnect = await db.scalar(
        select(func.count()).where(
            OauthConnection.user_id == user_id, OauthConnection.status == "needs_reconnect"
        )
    )
    if reconnect:
        needs.append(
            Need(
                kind="calendar",
                text="Google Calendar needs to be connected again.",
                action="Reconnect",
                href="/settings?section=connections",
            )
        )
    return needs


def _referrals(found: Network) -> list[Need]:
    """People to ask at top matches, and an export too old to trust (FR-171, FR-173)."""
    needs = []
    waiting = [match for match in found.matches if all(p.asked_at is None for p in match.people)]
    if waiting:
        first = waiting[0].company
        others = len(waiting) - 1
        also = f" and {others} more" if others else ""
        needs.append(
            Need(
                kind="referral",
                text=f"You know someone at {first}{also} among your top matches.",
                action="See people",
                href="/network",
            )
        )
    if found.stale:
        needs.append(
            Need(
                kind="network",
                text=f"Your LinkedIn export is {found.days_old} days old.",
                action="Import a new one",
                href="/network",
            )
        )
    return needs


async def week(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> Week:
    today = now.astimezone(IST).date()
    monday = today - timedelta(days=today.weekday())
    next_monday = monday + timedelta(days=7)
    cards = await applications.shown(db, user_id)
    places = await board.places(db, [card.job_id for card in cards])
    events = _events(cards, places)
    for task in await tasks.between(db, user_id, monday, next_monday + timedelta(days=6)):
        assert task.due_on is not None  # noqa: S101  (asked for by date)
        item = WeekItem(
            kind="done" if task.done else "todo",
            text=task.title,
            href="/progress/coach" if task.kind == "coach" else "/progress?tab=learn",
            task_id=task.id,
            version=task.version,
        )
        events.append(_Event(task.due_on, "", item))
    events.sort(key=lambda event: (event.on, event.at, event.item.text))
    days = [
        Day(on=on, items=[event.item for event in events if event.on == on])
        for on in (monday + timedelta(days=n) for n in range(7))
    ]
    later = [
        f"{event.item.text} ({words.day(event.on, today)})"
        for event in events
        if event.on >= next_monday and event.item.kind != "done"
    ][:NEXT_WEEK_SHOWN]
    suggestions = await db.scalar(
        select(func.count()).where(
            Proposal.user_id == user_id,
            Proposal.status == "pending",
            Proposal.kind == "interview_answer",
        )
    )
    packs = await db.scalar(
        select(func.count()).where(
            Document.user_id == user_id,
            Document.kind == "pack",
            Document.status == "draft",
            Document.removed.is_(False),
        )
    )
    known = await network.network(db, user_id, now, cards)
    return Week(
        network=known,
        cards=cards,
        days=days,
        next_week=f"Next week: {' · '.join(later)}" if later else "",
        needs=_needs(
            cards,
            places,
            int(suggestions or 0),
            int(packs or 0),
            today,
            [
                *await _integrations(db, user_id, cards, places),
                *_referrals(known),
            ],
        ),
        next_interview=_next_interview(cards, places, now),
    )
