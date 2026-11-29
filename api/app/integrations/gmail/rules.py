"""Reading a job email with code (D-004, FR-189, FR-190).

Only two things are clear enough to move a card on their own: a rejection, and an invite
with one date, one time and one time zone that cannot be misread. Everything else is left
to a proposal or to the owner.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

Kind = Literal["rejection", "interview_invite", "offer", "receipt", "unknown"]

REJECTIONS = (
    r"we regret to inform",
    r"(?:will|shall) not be (?:moving|proceeding|progressing) (?:forward )?with",
    r"(?:are|we're|we are) not (?:be )?(?:moving|proceeding) forward with your",
    r"decided not to (?:move|proceed|go) (?:forward|ahead)",
    r"decided to (?:move|proceed|go)(?: forward| ahead)? with (?:other|another) "
    r"(?:candidates?|applicants?)",
    r"(?:moving|move) forward with other candidates",
    r"your application (?:was|has been) (?:unsuccessful|not (?:been )?(?:successful|selected|"
    r"shortlisted))",
    r"unable to (?:offer you (?:the|this) (?:role|position)|move (?:forward|ahead) with your)",
    r"not (?:been )?(?:selected|shortlisted) for (?:the|this) (?:role|position)",
)
REJECTION = re.compile("|".join(REJECTIONS), re.IGNORECASE)
# "If you are not selected, ..." is a general line, not news.
CONDITIONAL = re.compile(r"\b(?:if|in case|should you|unless|whether)\b", re.IGNORECASE)
OFFER = re.compile(
    r"\b(?:offer letter|pleased to offer you|happy to offer you|delighted to offer you|"
    r"extend (?:you )?an offer)\b",
    re.IGNORECASE,
)
# "We received your application" is not a reply, unless it also asks for something.
RECEIPT = re.compile(
    r"thank(?:s| you) for (?:applying|your application)|(?:we have|we've|we) received your "
    r"application|your application (?:was|has been) (?:received|submitted|sent)",
    re.IGNORECASE,
)
ASKS = re.compile(r"[?]|(?:please|kindly|could you|can you)", re.IGNORECASE)
INTERVIEW = re.compile(r"\binterview\b", re.IGNORECASE)
ARRANGED = re.compile(
    r"\b(?:invite[ds]?|invitation|scheduled?|confirmed|slot|calendar)\b", re.IGNORECASE
)
MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
MONTH = (
    r"(January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\.?"
)
DAY_FIRST = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{MONTH},?\s+(\d{{4}})\b", re.IGNORECASE)
MONTH_FIRST = re.compile(rf"\b{MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.IGNORECASE)
ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
SLASHED = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")
CLOCK = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?(?![a-z])|\b([01]\d|2[0-3]):([0-5]\d)\b",
    re.IGNORECASE,
)
ZONES = {
    "Asia/Kolkata": r"\bIST\b|\bIndia(?:n)? (?:Standard )?Time\b|Asia/Kolkata",
    "America/New_York": r"\b(?:EST|EDT)\b",
    "America/Los_Angeles": r"\b(?:PST|PDT)\b",
    "Europe/London": r"\bBST\b",
    "Europe/Berlin": r"\b(?:CET|CEST)\b",
    "Asia/Singapore": r"\bSGT\b",
}
# An invite further away than this is probably a misread date.
FARTHEST = timedelta(days=120)


@dataclass(frozen=True)
class When:
    on: date
    time: str
    tz: str


@dataclass(frozen=True)
class Reading:
    kind: Kind
    # Set for an invite whose date, time and zone are certain.
    when: When | None = None
    round: str = "technical"


def sentences(text: str) -> list[str]:
    return [
        " ".join(piece.split())
        for piece in re.split(r"(?<=[.!?])\s+|\n{2,}", text)
        if piece.strip()
    ]


def dates(text: str) -> set[date]:
    found: set[date] = set()

    def add(year: int, month: int, day: int) -> None:
        try:
            found.add(date(year, month, day))
        except ValueError:
            return

    def month_number(name: str) -> int:
        prefix = name.casefold()[:3]
        return next(i for i, m in enumerate(MONTHS, 1) if m.startswith(prefix))

    for day, month, year in DAY_FIRST.findall(text):
        add(int(year), month_number(month), int(day))
    for month, day, year in MONTH_FIRST.findall(text):
        add(int(year), month_number(month), int(day))
    for year, month, day in ISO.findall(text):
        add(int(year), int(month), int(day))
    return found


def times(text: str) -> set[str]:
    """Times that can only mean one thing: with AM or PM, or written on the 24-hour clock
    after noon or with a leading zero."""
    found = set()
    for hour, minute, half, hour24, minute24 in CLOCK.findall(text):
        if half:
            if not 1 <= int(hour) <= 12:
                continue
            value = int(hour) % 12 + (12 if half.casefold() == "p" else 0)
            found.add(f"{value:02d}:{int(minute or 0):02d}")
        elif int(hour24) >= 13 or hour24.startswith("0"):
            found.add(f"{hour24}:{minute24}")
        else:
            # "10:00" with no AM or PM could be either: nothing is certain.
            found.add("unclear")
    return found


def zones(text: str) -> set[str]:
    return {name for name, pattern in ZONES.items() if re.search(pattern, text)}


def round_kind(text: str) -> str:
    folded = text.casefold()
    for words, kind in (
        (("system design",), "system_design"),
        (("machine coding",), "machine_coding"),
        (("online assessment", "coding test"), "online_assessment"),
        (("hiring manager", "managerial"), "manager"),
        (("hr round", "hr interview", "hr screen"), "hr_screen"),
        (("recruiter", "screening"), "recruiter_screen"),
    ):
        if any(word in folded for word in words):
            return kind
    return "technical"


def _when(text: str, received: datetime) -> When | None:
    found_dates, found_times, found_zones = dates(text), times(text), zones(text)
    if SLASHED.search(text) or len(found_dates) != 1:
        return None
    if len(found_times) != 1 or "unclear" in found_times or len(found_zones) != 1:
        return None
    [on], [at], [zone] = found_dates, found_times, found_zones
    if not received.date() <= on <= received.date() + FARTHEST:
        return None
    return When(on, at, zone)


def read(subject: str, body: str, received: datetime) -> Reading:
    text = f"{subject}.\n\n{body}"
    parts = sentences(text)
    for sentence in parts:
        if REJECTION.search(sentence) and not CONDITIONAL.search(sentence):
            return Reading("rejection")
    for sentence in parts:
        if OFFER.search(sentence) and not CONDITIONAL.search(sentence):
            return Reading("offer")
    if INTERVIEW.search(text) and ARRANGED.search(text):
        return Reading("interview_invite", _when(text, received), round_kind(text))
    if RECEIPT.search(text) and not ASKS.search(body):
        return Reading("receipt")
    return Reading("unknown")
