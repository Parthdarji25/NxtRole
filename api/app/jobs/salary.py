"""Reads pay, as rupees a year, from the words of a posting (FR-043, E-14).

It reads only what is clearly pay: a figure is ignored unless it says LPA, or sits beside a
word such as "CTC" or "salary", or says "per month" or "per annum". A figure that cannot be
read leaves the pay "Not stated"; nothing is guessed. Other currencies are kept as written
and not converted.
"""

import re
from dataclasses import dataclass

from app.sources.base import Pay

LAKH = 100_000
CRORE = 10_000_000
# Anything outside this, for a year, is not a salary that was read correctly.
LOWEST_YEARLY = 50_000
HIGHEST_YEARLY = 10 * CRORE
SNIPPET_LIMIT = 80

MONTHS_IN_YEAR = 12

NUMBER = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"
CURRENCY = r"₹|\brs\.?|\binr\b|\$|\busd\b|€|\beur\b|£|\bgbp\b|\bsgd\b|\baed\b"
UNIT = r"lpa\b|lacs?\b|lakhs?\b|l\b|crores?\b|cr\b|k\b|m\b"
PERIOD = (
    r"per\s+annum|per\s+year|per\s+month|a\s+year|a\s+month|annually|monthly|"
    r"p\.\s?a\.?|p\.\s?m\.?|pa\b|pm\b|/\s*(?:year|yr|annum|month|mo)\b"
)
AMOUNT = re.compile(
    rf"(?P<lead>(?:up\s?to|upto|maximum|max\.?|minimum|min\.?|from|starting(?:\s+at)?)\s*)?"
    rf"(?P<c1>{CURRENCY})?\s*(?P<n1>{NUMBER})\s*(?P<u1>{UNIT})?(?P<plus>\s*\+)?"
    rf"(?:\s*(?:-|–|—|\bto\b)\s*(?P<c2>{CURRENCY})?\s*(?P<n2>{NUMBER})\s*(?P<u2>{UNIT})?)?"
    rf"(?:\s*(?P<period>{PERIOD}))?",
    re.IGNORECASE,
)
PAY_WORDS = re.compile(
    r"\b(?:ctc|salary|salaries|compensation|remuneration|stipend|pay\s+range|package|lpa)\b",
    re.IGNORECASE,
)
# A sentence ends at a new line, or at a full stop that is not inside a number or "p.a.".
SENTENCES = re.compile(r"\n+|(?<=[.!?])\s+(?=[A-Z])")

CODES = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "rs": "INR"}


@dataclass(frozen=True)
class Salary:
    # The words as written.
    text: str | None = None
    minimum_inr: int | None = None
    maximum_inr: int | None = None
    currency: str | None = None


NOT_STATED = Salary()


def _currency(match: re.Match[str]) -> str | None:
    mark = (match["c1"] or match["c2"] or "").casefold().rstrip(".")
    if mark:
        return CODES.get(mark, mark.upper())
    unit = (match["u1"] or match["u2"] or "").casefold()
    return "INR" if unit.startswith(("l", "c")) else None


def _times(unit: str) -> int:
    if unit.startswith("l"):
        return LAKH
    if unit.startswith("c"):
        return CRORE
    return {"k": 1_000, "m": 1_000_000}.get(unit, 1)


def _yearly(number: str, unit: str, monthly: bool) -> int | None:
    value = float(number.replace(",", "")) * _times(unit)
    if monthly:
        value *= MONTHS_IN_YEAR
    amount = round(value)
    return amount if LOWEST_YEARLY <= amount <= HIGHEST_YEARLY else None


def _read(match: re.Match[str], sentence: str) -> Salary | None:
    """The pay this figure states, or None when it is not clearly pay."""
    units = [(match["u1"] or "").casefold(), (match["u2"] or "").casefold()]
    period = (match["period"] or "").casefold()
    says_lpa = "lpa" in units
    about_pay = bool(PAY_WORDS.search(sentence))
    currency = _currency(match)
    # Years of experience and other counts have neither a currency nor a pay unit.
    if not (says_lpa or (currency and (about_pay or period))):
        return None
    words = " ".join(match.group(0).split())[:SNIPPET_LIMIT]
    if currency != "INR":
        return Salary(text=words, currency=currency)

    monthly = "month" in period or period.replace(".", "").replace(" ", "") in ("pm", "/mo")
    # "12 - 15 LPA": the unit written once belongs to both numbers.
    first_unit = units[0] or units[1]
    low = _yearly(match["n1"], first_unit, monthly)
    high = _yearly(match["n2"], units[1] or units[0], monthly) if match["n2"] else None
    if low is None or (match["n2"] and high is None):
        return None
    if high is None:
        lead = (match["lead"] or "").casefold()
        if lead.startswith(("up", "max")):
            return Salary(words, None, low, "INR")
        if lead.startswith(("min", "from", "start")) or match["plus"]:
            return Salary(words, low, None, "INR")
        return Salary(words, low, low, "INR")
    if low > high:
        return None
    return Salary(words, low, high, "INR")


def from_text(text: str) -> Salary:
    for sentence in SENTENCES.split(text):
        for match in AMOUNT.finditer(sentence):
            found = _read(match, sentence)
            if found:
                return found
    return NOT_STATED


def from_pay(pay: Pay) -> Salary:
    """Pay a source states as numbers."""
    currency = pay.currency.upper()
    amounts = [value for value in (pay.minimum, pay.maximum) if value is not None]
    if not amounts:
        return NOT_STATED
    shown = " – ".join(f"{value:,.0f}" for value in dict.fromkeys(amounts))
    article = "an" if pay.interval == "hour" else "a"
    per = f" {article} {pay.interval}" if pay.interval else ""
    words = f"{currency} {shown}{per}"
    if currency != "INR" or pay.interval not in ("year", "month"):
        return Salary(text=words, currency=currency)
    times = MONTHS_IN_YEAR if pay.interval == "month" else 1
    low, high = (
        None if value is None else round(value * times) for value in (pay.minimum, pay.maximum)
    )
    usable = all(value is None or LOWEST_YEARLY <= value <= HIGHEST_YEARLY for value in (low, high))
    if not usable or (low is not None and high is not None and low > high):
        return Salary(text=words, currency=currency)
    return Salary(words, low, high, currency)
