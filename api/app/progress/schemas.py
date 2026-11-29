import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.progress.targets import Long, Outcome, Short

MOST_QUESTIONS = 20


class GroupOut(BaseModel):
    label: str
    replied: int
    total: int
    # None: too few to say.
    percent: int | None


class FunnelOut(BaseModel):
    applied: int
    replied: int
    interviews: int
    offers: int


class Finding(BaseModel):
    headline: str
    detail: str
    bars: list[GroupOut]


class Cold(BaseModel):
    application_id: uuid.UUID
    version: int
    company: str
    note: str
    # "follow_up" while a follow-up is due, else "close".
    action: str


class Overview(BaseModel):
    days: int
    funnel: FunnelOut
    findings: list[Finding]
    cold: list[Cold]
    # How many applications there are in all, to say what an empty page means.
    applications: int


class CoachSection(BaseModel):
    title: str
    note: str
    rows: list[GroupOut]


class WeekNumbers(BaseModel):
    applied: int
    replies: int
    interviews: int
    median_hours_to_apply: float | None


class SuggestedRule(BaseModel):
    id: uuid.UUID
    version: int
    text: str
    reason: str | None


class Coach(BaseModel):
    week_start: date
    week_end: date
    applications: int
    since: date | None
    headline: str
    summary: str
    # The one change for next week, and why.
    advice: str
    why: str
    planned: bool
    sections: list[CoachSection]
    week: WeekNumbers
    rule: SuggestedRule | None


class CoachWords(BaseModel):
    """The shape the AI answers in."""

    model_config = ConfigDict(extra="forbid")

    summary: str
    change: str


class Planned(BaseModel):
    event_id: uuid.UUID | None
    task_id: uuid.UUID
    planned: bool


QuestionText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]


class NewLog(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    company: Annotated[str, Field(min_length=1, max_length=200)]
    role: Short = ""
    held_on: date
    round: Short = ""
    outcome: Outcome = "waiting"
    questions: Annotated[list[QuestionText], Field(min_length=1, max_length=MOST_QUESTIONS)]
    feedback: Long = ""


class Resource(BaseModel):
    label: str
    url: str
    source: str


class Suggestion(BaseModel):
    """An AI draft waiting for the owner to keep or dismiss."""

    proposal_id: uuid.UUID
    better: str
    improve: str
    topic: str


class QuestionOut(BaseModel):
    id: uuid.UUID
    version: int
    text: str
    answer: str
    better: str
    improve: str
    topic: str
    improved: bool
    suggestion: Suggestion | None
    resources: list[Resource]


class LogOut(BaseModel):
    id: uuid.UUID
    version: int
    company: str
    role: str
    held_on: date
    round: str
    outcome: str
    feedback: str
    created_at: datetime
    questions: list[QuestionOut]


class Weak(BaseModel):
    topic: str
    why: str


class Logs(BaseModel):
    logs: list[LogOut]
    companies: int
    questions: int
    patterns: list[Weak]


class LogSaved(BaseModel):
    log_id: uuid.UUID
    event_id: uuid.UUID | None
    # Why no draft answers were made, if none were.
    drafts: str | None


class Drafted(BaseModel):
    drafts: int
    problem: str | None


class AnswerIn(BaseModel):
    """One draft answer from the AI."""

    model_config = ConfigDict(extra="forbid")

    number: int
    topic: str
    better: str
    improve: str


class AnswersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[AnswerIn]


class QuestionChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    answer: Long | None = None
    improved: bool | None = None


class LogChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    outcome: Outcome | None = None
    feedback: Long | None = None


class Saved(BaseModel):
    event_id: uuid.UUID | None


class Skill(BaseModel):
    name: str
    jobs: int
    percent: int
    planned: bool
    task_id: uuid.UUID | None
    resources: list[Resource]


class Market(BaseModel):
    titles: list[str]
    postings: int
    # Rupees a year; None while too few postings state pay.
    low: int | None
    median: int | None
    high: int | None
    target: int | None


class Learn(BaseModel):
    matches: int
    skills: list[Skill]
    topics: list[Weak]
    market: Market


class PlanSkill(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    skill: Annotated[str, Field(min_length=1, max_length=60)]
    planned: bool


class TaskOut(BaseModel):
    id: uuid.UUID
    version: int
    kind: Literal["coach", "learn"]
    title: str
    due_on: date | None
    done: bool


class TaskDone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    done: bool
