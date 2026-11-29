import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.documents.target import Status, Tone

# A blank to fill in: "[1]", "[Recipient]" or "[Your name]".
PLACEHOLDER = re.compile(r"\[(?:\d{1,2}|[A-Za-z][A-Za-z ’']{0,40})\]")

Line = Annotated[str, Field(max_length=600)]
Text = Annotated[str, Field(max_length=4_000)]
DraftKind = Literal["cover_letter", "referral", "recruiter_reply", "manager_note", "negotiation"]


class Bullet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Line
    facts: list[str] = Field(default_factory=list, max_length=20)


class Answered(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Line
    answer: Text


class PackText(BaseModel):
    """The parts of a pack the owner may change."""

    model_config = ConfigDict(extra="forbid")

    bullets: list[Bullet] = Field(max_length=12)
    note: Text
    answers: list[Answered] = Field(max_length=20)


class MessageText(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: Line
    body: Text


class NewPack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: uuid.UUID
    tone: Tone = "warm"


class NewDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: DraftKind
    application_id: uuid.UUID
    tone: Tone = "warm"
    # What to answer or mention, such as the recruiter's message. Removed of identity.
    context: Annotated[str, Field(max_length=3_000)] = ""


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    body: dict[str, Any]


class Rewrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    tone: Tone
    # Needed when the shown version holds the owner's own edits.
    replace_edits: bool = False


class Versioned(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int


class Started(BaseModel):
    document_id: uuid.UUID
    run_id: uuid.UUID | None


class Saved(BaseModel):
    event_id: uuid.UUID | None


class Summary(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    status: Status
    company: str | None
    updated_at: datetime
    # Blanks still to fill.
    blanks: int


class Waiting(BaseModel):
    """Other things waiting for the owner, kept on their own screens."""

    kind: Literal["follow_up", "interview_answer"]
    title: str
    href: str


class Documents(BaseModel):
    documents: list[Summary]
    waiting: list[Waiting]


class VersionOut(BaseModel):
    number: int
    made_by: str
    created_at: datetime


class Step(BaseModel):
    name: str
    ok: bool
    summary: str


class Run(BaseModel):
    id: uuid.UUID
    status: str
    problem: str | None
    tool_calls: int
    steps: list[Step]


class JobRef(BaseModel):
    id: uuid.UUID
    title: str
    company: str
    company_id: uuid.UUID
    apply_url: str | None
    closed: bool


class Keywords(BaseModel):
    percent: int
    present: list[str]
    missing: list[str]


class Detail(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    status: Status
    tone: Tone
    version: int
    current: int
    body: dict[str, Any]
    checks: dict[str, Any]
    made_by: str
    versions: list[VersionOut]
    blanks: list[str]
    job: JobRef | None
    application_id: uuid.UUID | None
    keywords: Keywords | None
    run: Run | None


class DraftAnswer(BaseModel):
    """The shape the AI answers in."""

    model_config = ConfigDict(extra="forbid")

    subject: str
    body: str
