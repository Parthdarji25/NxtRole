"""The experience and notice period a posting asks for. Left empty when not clearly said."""

import re
from dataclasses import dataclass

MOST_YEARS = 40

YEARS = r"(?:years?|yrs?)\b"
RANGE = re.compile(
    rf"(?<![\d.])(\d{{1,2}})(?:\.\d)?\s*(?:-|–|—|\bto\b)\s*(\d{{1,2}})(?:\.\d)?\s*\+?\s*{YEARS}",
    re.IGNORECASE,
)
AT_LEAST = re.compile(
    rf"(?<![\d.\-–])(\d{{1,2}})(?:\.\d)?\s*(?:\+|plus)\s*{YEARS}|"
    rf"(?:minimum|at\s+least|min\.?)\s+(?:of\s+)?(\d{{1,2}})(?:\.\d)?\s*\+?\s*{YEARS}",
    re.IGNORECASE,
)
PLAIN = re.compile(
    rf"(?<![\d.\-–])(\d{{1,2}})(?:\.\d)?\s*{YEARS}[’']?\s+(?:of\s+)?(?:[\w-]+\s+){{0,3}}experience",
    re.IGNORECASE,
)
# "For over 10 years we have..." describes the company, not the person wanted.
ABOUT_THE_PAST = re.compile(
    r"\b(?:for|founded|since|last|past|over\s+the|in\s+the|than)\s+(?:(?:over|more\s+than|"
    r"nearly|almost|the)\s+)*$",
    re.IGNORECASE,
)
FRESHER = re.compile(r"\bfreshers?\b(?!\s+(?:air|look|ideas?|produce))", re.IGNORECASE)

IMMEDIATE_ONLY = re.compile(
    r"\b(?:only\s+immediate\s+joiners?|immediate\s+joiners?\s+only)\b", re.IGNORECASE
)
IMMEDIATE = re.compile(
    r"\bimmediate\s+join(?:er|ers|ing)\b|\bjoin(?:ing)?\s+immediately\b|"
    r"\bimmediately\s+join\b",
    re.IGNORECASE,
)
NOTICE_DAYS = re.compile(
    r"notice\s+period\D{0,30}?(\d{1,3})\s*days?|(\d{1,3})\s*days?[’']?\s+notice", re.IGNORECASE
)


@dataclass(frozen=True)
class Experience:
    minimum: int | None = None
    maximum: int | None = None


def _first(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    for match in pattern.finditer(text):
        before = text[max(0, match.start() - 30) : match.start()]
        if not ABOUT_THE_PAST.search(before):
            return match
    return None


def experience(title: str, description: str) -> Experience:
    """The title is trusted first: "Developer (2-4 yrs)"."""
    for text in (title, description):
        found: list[tuple[int, Experience]] = []
        if match := _first(RANGE, text):
            low, high = int(match[1]), int(match[2])
            if low <= high <= MOST_YEARS:
                found.append((match.start(), Experience(low, high)))
        for pattern in (AT_LEAST, PLAIN):
            if match := _first(pattern, text):
                years = int(next(group for group in match.groups() if group))
                if years <= MOST_YEARS:
                    found.append((match.start(), Experience(years, None)))
        if found:
            # The earliest mention is the main requirement.
            return min(found, key=lambda item: item[0])[1]
        if text == title and FRESHER.search(title):
            return Experience(0, 0)
    return Experience(0, 0) if FRESHER.search(description) else Experience()


def notice(text: str) -> str | None:
    if IMMEDIATE_ONLY.search(text):
        return "Immediate joiners only"
    if match := NOTICE_DAYS.search(text):
        days = int(match[1] or match[2])
        if days <= 180:
            return f"Notice period: {days} days"
    return "Immediate joiners preferred" if IMMEDIATE.search(text) else None
