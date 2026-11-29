"""The shapes of jobs as the screens send and receive them."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.evals.labels import Label
from app.jobs.state import JobStateValues, SkipReason

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class AddJob(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=2, max_length=200)
    company: str = Field(min_length=2, max_length=120)
    location: Short = ""
    pay: Short = ""
    experience: Short = ""
    description: str = Field(default="", max_length=20_000)
    link: str | None = Field(default=None, max_length=2_000, pattern=r"^https://\S+$")
    # Save it even though NxtRole already has the same job.
    add_anyway: bool = False


class AddedJob(BaseModel):
    job_id: uuid.UUID


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    url: str = Field(min_length=1, max_length=2_000)


class FilledFields(BaseModel):
    """What was read from a link, for the owner to check and fix."""

    title: str
    company: str
    location: str
    pay: str
    experience: str
    description: str


class FromLink(BaseModel):
    fields: FilledFields
    # Where the details came from, such as "careers.acme.example".
    filled_from: str


class Trust(BaseModel):
    level: Literal["high", "check", "risky"]
    # The main reason, in a few words.
    reason: str


class JobItem(BaseModel):
    id: uuid.UUID
    title: str
    company: str
    company_id: uuid.UUID
    city: str | None
    location: str | None
    remote_type: str
    salary_text: str | None
    salary_min_inr: int | None
    salary_max_inr: int | None
    experience_min: int | None
    experience_max: int | None
    posted_at: datetime | None
    first_seen_at: datetime
    closed_at: datetime | None
    sources: list[str]
    repost_count: int
    added_by_you: bool
    url: str | None
    trust: Trust | None
    saved: bool
    # The match score, 0 to 100; null when not scored.
    score: int | None
    unsure: bool
    # Chosen for scoring, and still waiting for the AI.
    score_pending: bool


class Counts(BaseModel):
    all: int
    saved: int
    companies: int


class HiddenCounts(BaseModel):
    # Left out by the "posted within" filter.
    older: int
    # Hidden or marked "Not for me" by the owner.
    set_aside: int
    by_safety: int
    by_rules: int


class JobList(BaseModel):
    items: list[JobItem]
    # Hidden by a rule, yet scored 85 or more (first page of "all" only).
    outside_rules: list[JobItem]
    next_cursor: str | None
    counts: Counts
    hidden: HiddenCounts


class SignalOut(BaseModel):
    rule: str
    status: Literal["pass", "warn", "fail"]
    label: str
    quote: str | None
    fact: str | None
    by: Literal["code", "ai"]


class Sighting(BaseModel):
    source: str
    url: str | None
    seen_at: datetime


class SignalNews(BaseModel):
    """The newest hiring signal of a company (FR-034)."""

    kind: str
    title: str
    url: str | None
    on: date


class Role(BaseModel):
    """Another open role at the company that fits the owner."""

    id: uuid.UUID
    title: str
    score: int


class CompanyInfo(BaseModel):
    name: str
    watch_id: uuid.UUID | None
    feed_kind: str | None
    open_jobs: int | None
    careers_url: str | None
    # Set while the company is watched (FR-040, FR-094).
    watching_since: datetime | None = None
    alerts_on: bool = False
    signal: SignalNews | None = None
    roles: list[Role] = []


class Known(BaseModel):
    """Someone from the owner's own connections at this company (FR-041)."""

    id: uuid.UUID
    name: str
    title: str | None
    connected_on: date | None
    asked_at: datetime | None


class Reason(BaseModel):
    kind: Literal["good", "gap"]
    point: str
    # Words of the posting, checked by code.
    quote: str


class Fit(BaseModel):
    status: Literal["scored", "pending", "not_scored", "no_profile", "risky"]
    score: int | None = None
    score_a: int | None = None
    score_b: int | None = None
    unsure: bool = False
    reasons: list[Reason] = []
    missing_skills: list[str] = []
    scored_at: datetime | None = None
    # Scored for an earlier version of the profile; the next run scores it again.
    older_profile: bool = False


class HidingRule(BaseModel):
    rule_id: uuid.UUID
    text: str


class LabelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # null removes the label.
    label: Label | None


class LabelSaved(BaseModel):
    label: Label | None
    event_id: uuid.UUID | None


class Applied(BaseModel):
    event_id: uuid.UUID | None


class JobDetail(JobItem):
    description: str
    apply_url: str | None
    notice_requirement: str | None
    days_open: int
    signals: list[SignalOut]
    checked_at: datetime | None
    sightings: list[Sighting]
    state: JobStateValues
    company_info: CompanyInfo
    people: list[Known] = []
    # Other jobs that share a personal contact with this one.
    similar: int
    fit: Fit
    # The owner's "Good fit" or "Not a fit".
    label: Label | None
    # Why the list does not show it.
    hidden_by_rules: list[HidingRule]
    # When the owner said they applied.
    applied_at: datetime | None


class ChangeState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    saved: bool | None = None
    skipped: bool | None = None
    # Needed when marking "Not for me".
    skip_reason: SkipReason | None = None
    hidden: bool | None = None


class StateSaved(BaseModel):
    state: JobStateValues
    # Undo with POST /api/events/{event_id}/undo. null when nothing changed.
    event_id: uuid.UUID | None


class HiddenSimilar(BaseModel):
    hidden_count: int
    # One per hidden job: undo each of them.
    event_ids: list[uuid.UUID]


class TrustReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    rule: str = Field(min_length=1, max_length=60)
    note: str | None = Field(default=None, max_length=500)
