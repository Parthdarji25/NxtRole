"""The kinds of rules: what each holds and how it reads in words (FR-071, D-060)."""

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.preferences.schemas import WorkMode
from app.preferences.values import lakhs

MIN_FIXED_PAY = "min_fixed_pay"
WORK_MODES = "work_modes"
PLACES = "places"
EXPERIENCE = "experience"
NOTICE_PERIOD = "notice_period"
EXCLUDE_COMPANY_TYPE = "exclude_company_type"
EXCLUDE_COMPANIES = "exclude_companies"
EXCLUDE_TITLE_WORD = "exclude_title_word"
EXCLUDE_CITY = "exclude_city"
EXCLUDE_IMMEDIATE = "exclude_immediate_joiners"

# Made from the search settings: changed there, one of each per person.
PREFERENCE_KINDS = (
    MIN_FIXED_PAY,
    WORK_MODES,
    PLACES,
    EXPERIENCE,
    NOTICE_PERIOD,
    EXCLUDE_COMPANY_TYPE,
)
# The owner can add these on Sources and memory.
ADDED_KINDS = (EXCLUDE_COMPANIES, EXCLUDE_TITLE_WORD, EXCLUDE_CITY, EXCLUDE_IMMEDIATE)
# NxtRole knows no company's type, so this one cannot be checked yet (D-060).
NOT_CHECKED = (EXCLUDE_COMPANY_TYPE,)

WORK_MODE_WORDS = {"remote": "remote", "hybrid": "hybrid", "onsite": "on-site"}

Word = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]
Place = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]


class _Value(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Pay(_Value):
    amount_inr: int = Field(gt=0, le=1_000_000_000)


class Modes(_Value):
    modes: list[WorkMode] = Field(min_length=1, max_length=3)


class Places(_Value):
    places: list[Place] = Field(min_length=1, max_length=20)


class Experience(_Value):
    min: int | None = Field(default=None, ge=0, le=50)
    max: int | None = Field(default=None, ge=0, le=50)


class Notice(_Value):
    days: int = Field(ge=0, le=365)


class CompanyTypes(_Value):
    types: list[Place] = Field(min_length=1, max_length=20)


class NamedCompany(_Value):
    id: uuid.UUID
    name: str = Field(min_length=1, max_length=200)


class Companies(_Value):
    companies: list[NamedCompany] = Field(min_length=1, max_length=20)


class TitleWord(_Value):
    word: Word


class City(_Value):
    city: Place


class Nothing(_Value):
    pass


VALUES: dict[str, type[_Value]] = {
    MIN_FIXED_PAY: Pay,
    WORK_MODES: Modes,
    PLACES: Places,
    EXPERIENCE: Experience,
    NOTICE_PERIOD: Notice,
    EXCLUDE_COMPANY_TYPE: CompanyTypes,
    EXCLUDE_COMPANIES: Companies,
    EXCLUDE_TITLE_WORD: TitleWord,
    EXCLUDE_CITY: City,
    EXCLUDE_IMMEDIATE: Nothing,
}

Kind = Literal[
    "min_fixed_pay",
    "work_modes",
    "places",
    "experience",
    "notice_period",
    "exclude_company_type",
    "exclude_companies",
    "exclude_title_word",
    "exclude_city",
    "exclude_immediate_joiners",
]


def checked_value(kind: str, value: dict[str, Any]) -> dict[str, Any]:
    """The value in the one shape its kind has. Raises `ValueError` (from Pydantic)."""
    return VALUES[kind].model_validate(value).model_dump(mode="json")


def _years(low: int | None, high: int | None) -> str:
    if low is not None and high is not None:
        return f"{low} to {high} years"
    return f"{low} years or more" if low is not None else f"up to {high} years"


def _joined(names: list[str]) -> str:
    return " and ".join(names) if len(names) < 3 else f"{', '.join(names[:-1])} and {names[-1]}"


def describe(kind: str, value: dict[str, Any]) -> str:
    """The rule in words."""
    match kind:
        case "min_fixed_pay":
            return f"Fixed pay of ₹{lakhs(value['amount_inr'])} lakh a year or more"
        case "work_modes":
            wanted = [WORK_MODE_WORDS[mode] for mode in value["modes"]]
            return f"Only {' or '.join(wanted)} jobs"
        case "places":
            return f"Only jobs in {', '.join(value['places'])}"
        case "experience":
            return f"Only jobs asking for {_years(value.get('min'), value.get('max'))}"
        case "notice_period":
            return f"Skip jobs that cannot wait for a {value['days']}-day notice period"
        case "exclude_company_type":
            return f"Skip these kinds of company: {', '.join(value['types'])}"
        case "exclude_companies":
            return f"Hide jobs from {_joined([c['name'] for c in value['companies']])}"
        case "exclude_title_word":
            return f"Hide job titles with the word “{value['word']}”"
        case "exclude_city":
            return f"Hide jobs in {value['city']}"
        case "exclude_immediate_joiners":
            return "Skip “immediate joiners only” jobs"
    return kind.replace("_", " ").capitalize()
