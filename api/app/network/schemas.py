import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class Imported(BaseModel):
    imported: int
    skipped: int
    duplicates: int


class Person(BaseModel):
    id: uuid.UUID
    name: str
    title: str
    company: str
    connected_on: date | None
    profile_url: str
    asked_at: datetime | None
    version: int
    # The referral message with their name already in it, if one was written.
    draft: str
    draft_job_id: uuid.UUID | None


class Match(BaseModel):
    job_id: uuid.UUID
    title: str
    company: str
    score: int | None
    people: list[Person]
    # Others at the same company, not listed.
    more: int


class Network(BaseModel):
    total: int
    imported_at: datetime | None
    days_old: int | None
    stale: bool
    asked: int
    matches: list[Match]
    # Companies of top matches where nobody is known.
    no_one_at: list[str]


class DraftFor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: uuid.UUID
    tone: Literal["warm", "formal", "brief"] = "warm"


class Asked(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    version: int
    note: Annotated[str, Field(max_length=500)] = ""


class AskedSaved(BaseModel):
    event_id: uuid.UUID | None


class Removed(BaseModel):
    removed: int


class ReferralAnswer(BaseModel):
    """The shape the AI answers in."""

    model_config = ConfigDict(extra="forbid")

    message: str
