"""The shapes of watched companies."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

FeedKind = Literal["greenhouse", "lever", "ashby"]
# A name needs a letter or a number: it is what jobs of one company are matched on.
CompanyName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=120, pattern=r"[^\W_]"),
]


class FindCompany(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name_or_url: str = Field(min_length=2, max_length=500)


class AddWatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CompanyName
    # Both empty: a company without a public feed.
    feed_kind: FeedKind | None = None
    feed_token: str | None = Field(default=None, max_length=104)
    careers_url: str | None = Field(default=None, max_length=500, pattern=r"^https://")


class ChangeWatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alerts_on: bool | None = None
    paused: bool | None = None


class WatchValues(BaseModel):
    """What history keeps about a watch, so that adding and removing can be undone."""

    model_config = ConfigDict(extra="forbid")

    watched: bool
    alerts_on: bool = True
    paused: bool = False


class Watch(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    careers_url: str | None
    # Empty: "No public feed".
    feed_kind: str | None
    alerts_on: bool
    paused: bool
    last_checked_at: datetime | None
    # Why the last check failed.
    problem: str | None
    open_jobs: int | None
    # Jobs first seen today, in India time.
    new_today: int


class Watches(BaseModel):
    items: list[Watch]


class WatchSaved(BaseModel):
    watch: Watch | None
    event_id: uuid.UUID | None
