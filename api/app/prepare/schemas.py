import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SECTIONS = ("company", "process", "behavioural", "questions", "salary", "sources")
Section = Literal["company", "process", "behavioural", "questions", "salary", "sources"]


class Interview(BaseModel):
    application_id: uuid.UUID
    company: str
    role: str
    # Empty while no round is booked.
    round: str
    number: int | None
    when: str
    starts_at: datetime | None


class Interviews(BaseModel):
    interviews: list[Interview]


class Source(BaseModel):
    label: str
    url: str
    on: str


class CompanyView(BaseModel):
    company_id: uuid.UUID
    company: str
    # None until the research has been done once.
    brief: dict[str, Any] | None
    sources: list[Source]
    made_at: datetime | None
    stale: bool
    tool_calls: int
    # The research running now, if any.
    run_status: str | None
    problem: str | None
    history: list[str]


class RoundView(BaseModel):
    number: int
    name: str
    when: str
    status: str
    outcome: str


class Asked(BaseModel):
    question: str
    on: date


class Predicted(BaseModel):
    question: str
    why: str
    quote: str


class Salary(BaseModel):
    # Postings with stated pay for similar titles.
    count: int
    low: int | None
    median: int | None
    high: int | None
    words: list[str]


class Prepare(BaseModel):
    application_id: uuid.UUID
    job_id: uuid.UUID
    company: str
    role: str
    company_view: CompanyView
    rounds: list[RoundView]
    asked: list[Asked]
    predicted: list[Predicted]
    behavioural: list[str]
    salary: Salary
    done: list[str]
    mock_id: uuid.UUID | None


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    done: list[Section] = Field(max_length=len(SECTIONS))


class Question(BaseModel):
    """The shape the AI answers in."""

    model_config = ConfigDict(extra="forbid")

    question: str
    why: str
    quote: str


class Questions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questions: list[Question]


class StartMock(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    application_id: uuid.UUID
    # "Practise this answer": that question comes first.
    question: Annotated[str, Field(max_length=500)] = ""


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Literal["weak", "ok", "strong"]
    heard: str
    improve: str
    better: str


class Answered(BaseModel):
    index: int
    answer: str
    feedback: Feedback | None


class Mock(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID
    company: str
    questions: list[str]
    answers: list[Answered]
    version: int


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    index: Annotated[int, Field(ge=0, le=19)]
    answer: Annotated[str, Field(min_length=1, max_length=3_000)]
    version: int
