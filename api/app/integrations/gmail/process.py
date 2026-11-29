"""One job email: what happens to it (J8, D-004).

Code reads every email; no AI sees it (D-066). Two clear cases move a card, with Undo.
Anything else becomes a suggestion or waits for the owner. The email's words are used here
and then forgotten: only a few facts are kept, never a sentence of it.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.applications import board, words
from app.applications import service as pipeline
from app.applications.models import Application
from app.applications.values import ApplicationValues, Round
from app.db.session import set_current_user
from app.history import service as history
from app.integrations.gmail import alerts, jobs, match, rules
from app.integrations.models import InboundEmail

ACTOR = "gmail"
KEPT_FOR = timedelta(days=30)
SUBJECT = 200
OPEN_FOR_REJECTION = ("applied", "interview")


@dataclass(frozen=True)
class Email:
    message_id: str
    domain: str
    subject: str
    body: str
    received_at: datetime


async def _claim(db: AsyncSession, user_id: uuid.UUID, email: Email) -> uuid.UUID | None:
    """Keeps the email's id. None when it was already processed (E-31)."""
    statement = (
        insert(InboundEmail)
        .values(
            user_id=user_id,
            message_id=email.message_id,
            sender_domain=email.domain,
            subject=email.subject[:SUBJECT],
            received_at=email.received_at,
            expires_at=datetime.now(UTC) + KEPT_FOR,
        )
        .on_conflict_do_nothing(constraint="uq_inbound_emails_user_id")
        .returning(InboundEmail.id)
    )
    return await db.scalar(statement)


async def _record(db: AsyncSession, row_id: uuid.UUID, **values: object) -> None:
    row = await db.get(InboundEmail, row_id)
    assert row is not None  # noqa: S101  (claimed in this transaction or the one before)
    for name, value in values.items():
        setattr(row, name, value)


async def _cards(db: AsyncSession, user_id: uuid.UUID) -> list[tuple[Application, match.Card]]:
    shown = [c for c in await pipeline.shown(db, user_id) if c.stage != "closed"]
    places = await board.places(db, [c.job_id for c in shown])
    return [
        (card, match.Card(card.id, places[card.job_id].company, places[card.job_id].title))
        for card in shown
        if card.job_id in places
    ]


def rejection_values(card: Application, now: datetime) -> dict[str, object]:
    values: dict[str, object] = {"stage": "closed", "stage_at": now, "closed_reason": "rejected"}
    if card.replied_at is None:
        values["replied_at"] = now
    return values


def invite_values(
    card: Application, when: rules.When, kind: str, now: datetime
) -> dict[str, object] | None:
    """None when that round is already on the card."""
    rounds = [Round.model_validate(r) for r in card.rounds]
    if any(r.date == when.on and r.time == when.time for r in rounds):
        return None
    added = Round(id=uuid.uuid4(), kind=kind, date=when.on, time=when.time, tz=when.tz)
    values: dict[str, object] = {"rounds": [*rounds, added]}
    if card.stage == "applied":
        values |= {"stage": "interview", "stage_at": now}
        if card.replied_at is None:
            values["replied_at"] = now
    return values


def payload(values: dict[str, object]) -> dict[str, object]:
    return ApplicationValues.model_validate(values).model_dump(mode="json", include=set(values))


def _words(when: rules.When) -> str:
    return words.round_when(
        Round(id=uuid.uuid4(), kind="technical", date=when.on, time=when.time, tz=when.tz)
    )


async def _act(
    db: AsyncSession,
    user_id: uuid.UUID,
    row_id: uuid.UUID,
    card: Application,
    reading: rules.Reading,
    now: datetime,
) -> str:
    """The two clear cases move the card, with a history row that can be undone."""
    values = None
    note = ""
    if reading.kind == "rejection" and card.stage in OPEN_FOR_REJECTION:
        values, note = rejection_values(card, now), "Closed: they will not go on."
    elif (
        reading.kind == "interview_invite"
        and reading.when is not None
        and card.stage in OPEN_FOR_REJECTION
    ):
        values = invite_values(card, reading.when, reading.round, now)
        note = f"Round added: {_words(reading.when)}."
        if values is None:
            await _record(db, row_id, action="ignored", note="That round is already there.")
            return "ignored"
    if values is None:
        return ""
    event = await history.apply_change(
        db,
        user_id,
        "application",
        card.id,
        payload(values),
        expected_version=card.version,
        actor=ACTOR,
    )
    await _record(db, row_id, action="auto_moved", event_id=event.id if event else None, note=note)
    return "auto_moved"


async def suggest(
    db: AsyncSession,
    user_id: uuid.UUID,
    row_id: uuid.UUID,
    card: Application,
    kind: str,
    now: datetime,
) -> None:
    """A suggestion the owner approves on the card, or a line asking them to look."""
    values: dict[str, object] | None = None
    if kind == "rejection" and card.stage in OPEN_FOR_REJECTION:
        values = rejection_values(card, now)
        note = "This looks like a rejection. Close it?"
    elif kind == "other" and card.replied_at is None:
        values = {"replied_at": now}
        note = "An email from them came. Mark it as answered?"
    elif kind == "interview_invite":
        note = "This looks like an interview invite. Add the round on the card."
    elif kind == "offer":
        note = "This looks like an offer. Record it on the card."
    else:
        note = "A reply came. Have a look in your email."
    if values is None:
        await _record(db, row_id, action="needs_look", classification=kind, note=note)
        return
    proposal = await history.propose(
        db, user_id, "application", card.id, payload(values), created_by=ACTOR
    )
    await _record(
        db, row_id, action="proposed", classification=kind, proposal_id=proposal.id, note=note
    )


async def _alert(
    sessions: async_sessionmaker[AsyncSession],
    user_id: uuid.UUID,
    email: Email,
    service: str,
) -> str | None:
    """None when the email lists no job at all, so it is read as an ordinary email."""
    found = alerts.parse(service, email.body)
    if not found.jobs and not found.unreadable:
        return None
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        row_id = await _claim(db, user_id, email)
        if row_id is None:
            return "duplicate"
        added = await jobs.add(db, user_id, found)
        if not found.jobs:
            await _record(
                db,
                row_id,
                classification="job_alert",
                action="needs_look",
                note=f"A {service} alert could not be read. Its layout may have changed.",
            )
            return "unreadable"
        await _record(
            db,
            row_id,
            classification="job_alert",
            action="job_added",
            note=f"{added} new of {len(found.jobs)} jobs"
            + (f"; {found.unreadable} could not be read" if found.unreadable else ""),
        )
    return "job_added"


async def process(
    sessions: async_sessionmaker[AsyncSession],
    user_id: uuid.UUID,
    email: Email,
    now: datetime | None = None,
) -> str:
    """What was done: "duplicate", "job_added", "unreadable", "auto_moved", "proposed",
    "needs_look" or "ignored"."""
    now = now or datetime.now(UTC)
    service = alerts.sender_of(email.domain)
    if service is not None:
        done = await _alert(sessions, user_id, email, service)
        if done is not None:
            return done
    reading = rules.read(email.subject, email.body, email.received_at)
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        row_id = await _claim(db, user_id, email)
        if row_id is None:
            return "duplicate"
        cards = await _cards(db, user_id)
        found = match.matches([c for _, c in cards], email.domain, email.subject, email.body)
        kind = "other" if reading.kind in ("receipt", "unknown") else reading.kind
        if not found:
            await _record(db, row_id, classification=kind, note="No application matched.")
            return "ignored"
        if len(found) > 1:
            await _record(
                db,
                row_id,
                classification=kind,
                action="needs_look",
                candidates=[str(c.id) for c in found[:6]],
                note="This could be about more than one application. Which one?",
            )
            return "needs_look"
        [chosen] = found
        card = next(app for app, each in cards if each.id == chosen.id)
        await _record(db, row_id, application_id=card.id, classification=kind)
        if reading.kind == "receipt":
            await _record(db, row_id, note="They confirmed your application. Nothing to change.")
            return "ignored"
        done_as = await _act(db, user_id, row_id, card, reading, now)
        if done_as:
            return done_as
        await suggest(db, user_id, row_id, card, kind, now)
        row = await db.get(InboundEmail, row_id)
        assert row is not None  # noqa: S101  (written above)
        return row.action
