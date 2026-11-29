import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Short = Annotated[str, Field(max_length=200)]
Line = Annotated[str, Field(max_length=400)]
Template = Literal["classic", "compact", "modern"]


class Contact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Short = ""
    email: Short = ""
    phone: Short = ""
    links: list[Short] = Field(default_factory=list, max_length=6)


class Experience(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Short
    company: Short = ""
    dates: Short = ""
    bullets: list[Line] = Field(default_factory=list, max_length=12)


class ResumeText(BaseModel):
    """A resume: one column, plain headings, so that hiring software can read it."""

    model_config = ConfigDict(extra="forbid")

    template: Template = "classic"
    contact: Contact = Field(default_factory=Contact)
    headline: Short = ""
    summary: Annotated[str, Field(max_length=900)] = ""
    skills: list[Short] = Field(default_factory=list, max_length=60)
    experience: list[Experience] = Field(default_factory=list, max_length=20)
    projects: list[Line] = Field(default_factory=list, max_length=12)
    education: list[Line] = Field(default_factory=list, max_length=10)
    certifications: list[Line] = Field(default_factory=list, max_length=12)


class Check(BaseModel):
    label: str
    ok: bool
    points: int
    # What to do about it, when it is not right.
    fix: str


class Ats(BaseModel):
    score: int
    checks: list[Check]
    # About how many printed lines; more than one page is a warning.
    lines: int
    one_page: bool


class ResumeRef(BaseModel):
    id: uuid.UUID
    title: str
    job_id: uuid.UUID | None
    updated_at: datetime


class JobChoice(BaseModel):
    id: uuid.UUID
    title: str
    company: str


class KeywordsOut(BaseModel):
    job: JobChoice
    percent: int
    present: list[str]
    missing: list[str]


class Resume(BaseModel):
    has_profile: bool
    resumes: list[ResumeRef]
    # None until it is saved: then it is built from the approved facts.
    id: uuid.UUID | None
    title: str
    version: int
    body: ResumeText
    blanks: list[str]
    ats: Ats
    keywords: KeywordsOut | None
    jobs: list[JobChoice]


class SaveResume(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: Annotated[str, Field(min_length=1, max_length=120)]
    body: ResumeText
    job_id: uuid.UUID | None = None


class Suggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The line as it is now, and a better one.
    before: str
    after: str
    why: str


class Suggestions(BaseModel):
    """The shape the AI answers in."""

    model_config = ConfigDict(extra="forbid")

    suggestions: list[Suggestion]


class Review(BaseModel):
    suggestions: list[Suggestion]
    # Suggestions left out because they said something the facts do not.
    left_out: int


class Parsed(BaseModel):
    text: str
    headings: list[str]
    email_found: bool
    phone_found: bool
    warnings: list[str]
