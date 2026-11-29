import uuid
from datetime import date

from pydantic import BaseModel, ConfigDict


class DraftAnswer(BaseModel):
    """The shape the AI answers in."""

    model_config = ConfigDict(extra="forbid")

    subject: str
    body: str


class Draft(BaseModel):
    subject: str
    body: str


class Row(BaseModel):
    application_id: uuid.UUID
    version: int
    company: str
    role: str
    applied_on: date
    day: int
    # waiting, nudge_1, nudge_2, sent, snoozed or ghosted.
    step: str
    due: bool
    next_on: date | None
    usual: str
    draft: Draft | None


class Counts(BaseModel):
    waiting: int
    due: int
    ghosted: int
    replies_this_week: int


class FollowUps(BaseModel):
    counts: Counts
    rows: list[Row]
    # False when no AI key is set, so no draft can be written.
    can_draft: bool


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
