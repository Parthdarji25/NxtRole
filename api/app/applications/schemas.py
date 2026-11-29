"""What the pipeline routes receive and answer."""

import uuid
from datetime import date as Day
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.applications.values import (
    NOTES_LIMIT,
    ClockTime,
    CloseReason,
    OfferTerms,
    Outcome,
    Round,
    RoundKind,
    RoundStatus,
    Stage,
    Zone,
)


class CardRound(Round):
    number: int
    name: str
    # In India time; `for_them` is the invite's own time when it differs.
    when: str
    for_them: str
    starts_at: datetime


class Card(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    company: str
    role: str
    stage: str
    closed_reason: str | None
    version: int
    # The line about what comes next, and whether it needs the owner now.
    next: str
    due: bool
    reapplied: bool
    applied_at: datetime | None
    replied_at: datetime | None
    notes: str
    rounds: list[CardRound]
    offer: OfferTerms | None
    # The reasons this card can be closed with now.
    closings: list[str]
    # The newest change to the card came from an email, and can still be undone.
    moved_by_gmail: bool = False
    # Emails about this card that wait for the owner.
    gmail_waiting: int = 0


class StageCount(BaseModel):
    stage: str
    count: int


class GmailMove(BaseModel):
    """A card Gmail moved that the owner has not acknowledged."""

    email_id: uuid.UUID
    application_id: uuid.UUID
    company: str
    # The stage the card is in now.
    stage: str


class Board(BaseModel):
    cards: list[Card]
    counts: list[StageCount]
    summary: str
    gmail_moves: list[GmailMove] = []
    # Recorded offers still open: two or more can be compared.
    offers: int


class HistoryLine(BaseModel):
    # Empty for the line that only says the job was saved.
    event_id: uuid.UUID | None
    at: datetime
    text: str
    by: str
    can_undo: bool


class CardDetail(BaseModel):
    card: Card
    linked: str
    reply_times: str
    history: list[HistoryLine]


class Changed(BaseModel):
    # Empty when nothing needed to change.
    event_id: uuid.UUID | None
    application_id: uuid.UUID


class Versioned(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The version of the card the person was looking at.
    version: int


class Move(Versioned):
    to_stage: Stage
    close_reason: CloseReason | None = None


class NewRound(Versioned):
    kind: RoundKind
    date: Day
    time: ClockTime
    tz: Zone = "Asia/Kolkata"


class RoundChange(Versioned):
    date: Day | None = None
    time: ClockTime | None = None
    tz: Zone | None = None
    status: RoundStatus | None = None
    outcome: Outcome | None = None


class SetOffer(Versioned):
    offer: OfferTerms


class SetNotes(Versioned):
    notes: str = Field(max_length=NOTES_LIMIT)
