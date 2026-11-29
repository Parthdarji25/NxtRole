"""The shapes of what a pipeline card holds. The database keeps rounds and the offer as JSON
in exactly these shapes, and history compares them."""

import re
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

Stage = Literal["saved", "applied", "interview", "offer", "closed"]
CloseReason = Literal["rejected", "withdrawn", "ghosted", "declined", "accepted"]

RoundKind = Literal[
    "recruiter_screen",
    "hr_screen",
    "online_assessment",
    "technical",
    "machine_coding",
    "system_design",
    "manager",
    "manager_hr",
]
RoundStatus = Literal["scheduled", "rescheduled", "done", "cancelled"]
Outcome = Literal["", "waiting", "cleared", "rejected"]
# The zones the screen offers, by their proper names, so that summer time is right.
Zone = Literal[
    "Asia/Kolkata",
    "America/New_York",
    "America/Los_Angeles",
    "Europe/London",
    "Europe/Berlin",
    "Asia/Singapore",
]
WorkMode = Literal["", "office", "hybrid", "remote"]

NOTES_LIMIT = 10_000
MOST_ROUNDS = 20
# A hundred crore rupees: more is a typing mistake.
MOST_RUPEES = 1_000_000_000

# "3:00 PM", "3 pm" or "15:00".
TIME = re.compile(r"\s*(\d{1,2})(?::(\d{2}))?\s*([AaPp]\.?[Mm]\.?)?\s*")


def in_utc(moment: datetime) -> datetime:
    """One way to write each moment, so that history can compare them."""
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def clock_time(value: str) -> str:
    """The time as 24-hour "HH:MM"."""
    found = TIME.fullmatch(value)
    if found:
        hour, minute = int(found[1]), int(found[2] or 0)
        half = (found[3] or "").lower().replace(".", "")
        # A bare number with no AM or PM, such as "3", could mean either.
        if half or found[2] is not None:
            if half and 1 <= hour <= 12:
                hour = hour % 12 + (12 if half == "pm" else 0)
            if (not half or 1 <= int(found[1]) <= 12) and hour < 24 and minute < 60:
                return f"{hour:02d}:{minute:02d}"
    raise ValueError("Write a time like 3:00 PM.")


Moment = Annotated[datetime, AfterValidator(in_utc)]
ClockTime = Annotated[str, Field(max_length=20), AfterValidator(clock_time)]
Words = Annotated[str, Field(max_length=200)]
Money = Annotated[int, Field(ge=0, le=MOST_RUPEES)]


class Round(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    kind: RoundKind
    date: date
    # As written in the invite, in the invite's zone.
    time: ClockTime
    tz: Zone = "Asia/Kolkata"
    status: RoundStatus = "scheduled"
    outcome: Outcome = ""
    # The time it was moved from, in words.
    was: Words = ""


class OfferTerms(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Rupees a year; the joining bonus is paid once.
    fixed: Annotated[int, Field(gt=0, le=MOST_RUPEES)]
    variable: Money = 0
    bonus: Money = 0
    joining_bonus: Money = 0
    joining_date: date | None = None
    reply_by: date
    location: Words = ""
    work_mode: WorkMode = ""
    notice_days: Annotated[int, Field(ge=0, le=365)] | None = None
    notice_buyout: Words = ""


class FollowUpState(BaseModel):
    """What the owner did about following up."""

    model_config = ConfigDict(extra="forbid")

    nudge_1_sent: date | None = None
    nudge_2_sent: date | None = None
    snoozed_until: date | None = None


class ApplicationValues(BaseModel):
    """Everything on a card. A change names only the fields it sets."""

    model_config = ConfigDict(extra="forbid")

    # False for a card that is deleted, or not made yet.
    exists: bool = False
    job_id: uuid.UUID | None = None
    stage: Stage = "applied"
    closed_reason: CloseReason | None = None
    stage_at: Moment | None = None
    applied_at: Moment | None = None
    replied_at: Moment | None = None
    notes: Annotated[str, Field(max_length=NOTES_LIMIT)] = ""
    rounds: Annotated[list[Round], Field(max_length=MOST_ROUNDS)] = Field(default_factory=list)
    offer: OfferTerms | None = None
    followup: FollowUpState = Field(default_factory=FollowUpState)
    profile_version: int | None = None
    reapply_of_id: uuid.UUID | None = None
