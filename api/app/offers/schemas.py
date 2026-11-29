import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.applications.values import OfferTerms

LETTER_CHARACTERS = 14_000


class ClauseAnswer(BaseModel):
    """The shape the AI answers in."""

    model_config = ConfigDict(extra="forbid")

    name: str
    quote: str
    plain: str
    ask_hr: bool


class LetterAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clauses: list[ClauseAnswer]
    questions: list[str]


class Clause(BaseModel):
    name: str
    quote: str
    plain: str
    # "ask_hr" or "good_to_know".
    tag: str


class Letter(BaseModel):
    # "done", or "waiting" while the AI could not be asked.
    status: str
    clauses: list[Clause]
    questions: list[str]
    # Why it is waiting, in words to show.
    problem: str | None = None


class Part(BaseModel):
    name: str
    when: str
    rupees: int
    # True when the amount may not be paid.
    up_to: bool = False


class Lines(BaseModel):
    gross: int
    income_tax: int
    provident_fund: int
    professional_tax: int
    in_hand: int


class Assumptions(BaseModel):
    basic_percent: int
    pf_capped: bool
    professional_tax: int


class Estimate(BaseModel):
    financial_year: str
    # None when there is no table for that year.
    monthly: Lines | None
    problem: str | None


class OtherOffer(BaseModel):
    application_id: uuid.UUID
    company: str


class OfferCheck(BaseModel):
    application_id: uuid.UUID
    version: int
    company: str
    role: str
    stage: str
    offer: OfferTerms
    # Days until the reply-by date; negative when it has passed.
    days_left: int
    parts: list[Part]
    total: int
    certain: int
    estimate: Estimate
    assumptions: Assumptions
    letter: Letter | None
    others: list[OtherOffer]
    can_read_letter: bool


class CompareOffer(BaseModel):
    application_id: uuid.UUID
    company: str
    role: str


class CompareRow(BaseModel):
    label: str
    values: list[str]
    # The column that is best on this line, when one clearly is.
    best: int | None = None


class Comparison(BaseModel):
    offers: list[CompareOffer]
    rows: list[CompareRow]
    note: str


class PastedLetter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=50, max_length=100_000)
