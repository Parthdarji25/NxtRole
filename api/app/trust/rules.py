"""The trust rules (FR-052 to FR-055). Plain code: the same post always gives the same
result, with the words or the fact behind it. Only "specific description" uses AI, and it
is added elsewhere.

Real job posts talk about fees, deposits, bonds and WhatsApp as part of the work, so a rule
asks for the whole pattern, such as being told to pay, not for one word.

Change RULES_VERSION whenever a rule changes: jobs are then checked again.
"""

import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from app.ai.privacy import EMAIL, PHONE

RULES_VERSION = "2026-11-29.2"

Status = Literal["pass", "warn", "fail"]
Level = Literal["high", "check", "risky"]

QUOTE_LIMIT = 240
LONG_OPEN_DAYS = 30
MANY_REPOSTS = 2
WIDE_RANGE_TIMES = 2.5
LAKH = 100_000
# Yearly pay above this, for this little experience, is far outside what is normal in India.
HIGH_PAY = ((1, 30 * LAKH), (3, 60 * LAKH), (6, 120 * LAKH))
HIGHEST_PAY = 200 * LAKH

MAIL_SITES = (
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "yahoo.co.in",
    "yahoo.in",
    "ymail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "rediffmail.com",
    "icloud.com",
    "proton.me",
    "protonmail.com",
    "aol.com",
    "yandex.com",
    "zohomail.com",
    "zohomail.in",
)


@dataclass(frozen=True)
class Signal:
    rule: str
    status: Status
    # What was found, in a few words.
    label: str
    # The sentence of the post that shows it, or a fact.
    quote: str | None = None
    fact: str | None = None
    by: Literal["code", "ai"] = "code"


@dataclass(frozen=True)
class JobFacts:
    """What the rules look at."""

    description: str
    # Read from a company's own job board.
    from_board: bool
    first_seen_at: datetime
    posted_at: datetime | None = None
    repost_count: int = 0
    salary_min_inr: int | None = None
    salary_max_inr: int | None = None
    experience_min: int | None = None
    # Seen only in a job alert email (FR-191).
    from_alert: bool = False


def sentences(text: str) -> Iterator[str]:
    for piece in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z0-9])", text):
        piece = " ".join(piece.split())
        if piece:
            yield piece


def quoted(sentence: str) -> str:
    if len(sentence) <= QUOTE_LIMIT:
        return sentence
    return sentence[:QUOTE_LIMIT].rsplit(" ", 1)[0] + "…"


def _pattern(*parts: str) -> re.Pattern[str]:
    return re.compile("|".join(parts), re.IGNORECASE)


# ------------------------------------------------------------------ asks for money

FEE_KINDS = (
    r"(?:registration|application|joining|training|placement|verification|interview|"
    r"onboarding|enrol?lment|security|processing|documentation|membership)"
)
PAY_WHAT = r"(?:fees?|deposit|charges?|amount|money)"
MONEY = r"(?:₹|rs\.?|inr)\s*\d"
ASKS_FOR_MONEY = _pattern(
    # "pay a refundable registration fee", "submit the security deposit"
    rf"\b(?:pay|paying|submit|deposit|transfer|send)\b[^.]{{0,60}}\b{FEE_KINDS}\s+{PAY_WHAT}\b",
    # "registration fee of Rs 2,499", "security deposit: ₹5000"
    rf"\b{FEE_KINDS}\s+{PAY_WHAT}\b[^.]{{0,30}}{MONEY}",
    # "a refundable deposit is required"
    r"\brefundable\s+(?:security\s+|registration\s+)?(?:deposit|fee|amount)\b",
    rf"\b(?:candidates?|applicants?|you)\b[^.]{{0,40}}\b(?:pay|bear)\b[^.]{{0,40}}\b{PAY_WHAT}\b",
    rf"\b{FEE_KINDS}\s+{PAY_WHAT}\b[^.]{{0,30}}\b(?:is\s+required|is\s+mandatory|must\s+be\s+paid|"
    r"to\s+be\s+paid|payable)\b",
)
BOND = _pattern(
    r"\b(?:service|employment|training)\s+(?:bond|agreement\s+bond)\b",
    rf"\bbond\s+(?:of|for)\s+(?:{MONEY}|\d+\s*(?:years?|months?))",
    r"\boriginal\s+(?:educational\s+)?(?:certificates?|documents?|mark\s?sheets?|degrees?)\b"
    r"[^.]{0,60}\b(?:submit\w*|retain\w*|kept|keep|held|deposit\w*|collect\w*|surrender\w*)",
    r"\b(?:submit|deposit|surrender)\w*\b[^.]{0,40}\boriginal\s+(?:certificates?|documents?|"
    r"mark\s?sheets?|degrees?)\b",
)
# "We never ask for a fee": a warning against scams, not one.
DENIAL = _pattern(
    r"\b(?:never|not|no|don[’']?t|doesn[’']?t|won[’']?t|without|beware|fraud\w*|scam\w*|"
    r"fake|impersonat\w*)\b"
)


def asks_for_money(facts: JobFacts) -> Signal:
    for sentence in sentences(facts.description):
        found = ASKS_FOR_MONEY.search(sentence) or BOND.search(sentence)
        if found and not DENIAL.search(sentence):
            return Signal(
                "asks_for_money",
                "fail",
                "Asks for money, a bond or your original certificates",
                quote=quoted(sentence),
            )
    return Signal(
        "asks_for_money", "pass", "Asks for no money", fact="No fee, deposit or bond is asked for"
    )


# ------------------------------------------------------------------ how to make contact

APP = r"(?:whats\s?app|telegram)"
CONTACT_BY_APP = _pattern(
    rf"\b(?:apply|contact|send|share|ping|message|msg|text|reach|dm|call|forward|drop)\b"
    rf"(?:(?!\bcampaign)[^.]){{0,50}}\b(?:on|via|over|through|at|us|me|to)\s+{APP}\b"
    rf"(?!\s+(?:campaigns?|channels?|marketing|business|api|automation|and\b))",
    rf"\b{APP}\b[^.]{{0,40}}(?:\+?\d[\d\s-]{{8,}}\d)",
    rf"\b{APP}\s+(?:me|us|your\s+(?:resume|cv|details))\b",
)
# An Indian mobile number, which is how a person rather than a company is reached.
MOBILE = r"(?<![\d.])(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\.?\d)"
CONTACT_BY_NUMBER = _pattern(
    rf"\b(?:apply|contact|call|reach|sms|text|dial|ring)\b[^.]{{0,60}}{MOBILE}",
    rf"{MOBILE}[^.]{{0,30}}\bto\s+apply\b",
)
FREE_EMAIL = re.compile(
    r"[A-Za-z0-9._%+-]+@(?:" + "|".join(re.escape(site) for site in MAIL_SITES) + r")\b",
    re.IGNORECASE,
)


def company_email(text: str) -> bool:
    return any(not FREE_EMAIL.fullmatch(found.group(0)) for found in EMAIL.finditer(text))


def messaging_only(facts: JobFacts) -> Signal:
    """Contact only through a person: a messaging app or a mobile number (FR-053)."""
    only = not company_email(facts.description) and not facts.from_board
    for sentence in sentences(facts.description):
        by_app = CONTACT_BY_APP.search(sentence)
        by_number = CONTACT_BY_NUMBER.search(sentence)
        if not (by_app or by_number) or (by_number and not by_app and DENIAL.search(sentence)):
            continue
        way = "on WhatsApp or Telegram" if by_app else "on a personal phone number"
        return Signal(
            "messaging_only",
            "fail" if only else "warn",
            f"Contact only {way}" if only else f"Asks you to get in touch {way}",
            quote=quoted(sentence),
        )
    return Signal(
        "messaging_only",
        "pass",
        "No personal contact asked for",
        fact="Does not ask you to message an app or call a personal number",
    )


def free_email(facts: JobFacts) -> Signal:
    for sentence in sentences(facts.description):
        if FREE_EMAIL.search(sentence) and not DENIAL.search(sentence):
            return Signal(
                "free_email",
                "warn",
                "Recruiter uses a free email address",
                quote=quoted(sentence),
            )
    return Signal("free_email", "pass", "No free email address", fact="No Gmail or similar address")


# ------------------------------------------------------------------ pay

QUICK_PAY = _pattern(
    rf"\bearn(?:ing|ings)?\b[^.]{{0,40}}{MONEY}[\d,]*(?:\s*(?:-|to)\s*(?:{MONEY})?[\d,]+)?\s*"
    r"(?:per\s+day|/\s*day|daily|a\s+day|per\s+week|/\s*week|weekly|a\s+week)",
    rf"{MONEY}[\d,]*\s*(?:per\s+day|/\s*day|daily|per\s+week|/\s*week|weekly)\b[^.]{{0,40}}"
    r"\b(?:from\s+home|part[- ]time|income|earn)",
)


def _lakhs(amount: int) -> str:
    return f"₹{amount / LAKH:g} lakh"


def high_pay(facts: JobFacts) -> Signal:
    for sentence in sentences(facts.description):
        if QUICK_PAY.search(sentence):
            return Signal(
                "pay_far_above", "warn", "Promises daily or weekly earnings", quote=quoted(sentence)
            )
    offered = facts.salary_min_inr or facts.salary_max_inr
    if offered is not None and facts.experience_min is not None:
        limit = next((top for years, top in HIGH_PAY if facts.experience_min <= years), HIGHEST_PAY)
        if offered > limit:
            return Signal(
                "pay_far_above",
                "warn",
                "Pay far above normal for this experience",
                fact=f"{_lakhs(offered)} a year for {facts.experience_min}+ years",
            )
    fact = "Pay is in a normal range" if offered else "No pay is stated"
    return Signal("pay_far_above", "pass", "Nothing unusual about the pay", fact=fact)


def wide_range(facts: JobFacts) -> Signal:
    low, high = facts.salary_min_inr, facts.salary_max_inr
    if low and high and high > low * WIDE_RANGE_TIMES:
        return Signal(
            "wide_salary_range",
            "warn",
            "Very wide salary range",
            fact=f"{_lakhs(low)} to {_lakhs(high)}",
        )
    return Signal(
        "wide_salary_range",
        "pass",
        "No unusually wide range",
        fact=f"{_lakhs(low)} to {_lakhs(high)}" if low and high else "No pay range is stated",
    )


# ------------------------------------------------------------------ how it hires

NO_INTERVIEW = _pattern(
    r"\bno\s+interview\b",
    r"\bwithout\s+(?:an?\s+|any\s+)?interview\b",
    r"\bdirect\s+(?:joining|selection|offer\s+letter)\b",
    r"\boffer\s+letter\b[^.]{0,40}\b(?:same\s+day|immediately|instantly|within\s+\d+\s*hours?)\b",
)


def offer_without_interview(facts: JobFacts) -> Signal:
    for sentence in sentences(facts.description):
        if NO_INTERVIEW.search(sentence):
            return Signal(
                "offer_without_interview",
                "warn",
                "Offers the job without a real interview",
                quote=quoted(sentence),
            )
    return Signal(
        "offer_without_interview",
        "pass",
        "No instant offer",
        fact="Does not promise an offer without an interview",
    )


# ------------------------------------------------------------------ where and how long


def on_company_board(facts: JobFacts) -> Signal:
    if facts.from_board:
        return Signal(
            "company_page",
            "pass",
            "On the company's own job board",
            fact="Read from the company's public job board",
        )
    if facts.from_alert:
        return Signal(
            "company_page",
            "warn",
            "Found in one alert email",
            fact="Seen only in a job alert email, not on a company job board",
        )
    return Signal(
        "company_page",
        "warn",
        "Not confirmed on a company job board",
        fact="NxtRole has not seen it on the company's own job board",
    )


def reposted(facts: JobFacts) -> Signal:
    times = facts.repost_count
    if times >= MANY_REPOSTS:
        return Signal("reposted", "warn", f"Reposted {times} times", fact="A new job id each time")
    fact = "Listed again once" if times else "Never reposted"
    return Signal("reposted", "pass", "Not repeatedly reposted", fact=fact)


def open_long(facts: JobFacts, now: datetime) -> Signal:
    since = min(facts.posted_at or facts.first_seen_at, facts.first_seen_at)
    days = max(0, (now - since).days)
    seen = "posted" if facts.posted_at else "first seen"
    fact = f"{seen.capitalize()} {days} days ago" if days != 1 else f"{seen.capitalize()} 1 day ago"
    # Shown, never counted against the job: most genuine jobs stay open this long (D-057).
    label = f"Open for {days} days" if days >= LONG_OPEN_DAYS else "Recent posting"
    return Signal("open_long", "pass", label, fact=fact)


def check(facts: JobFacts, now: datetime) -> list[Signal]:
    return [
        on_company_board(facts),
        asks_for_money(facts),
        messaging_only(facts),
        free_email(facts),
        high_pay(facts),
        wide_range(facts),
        offer_without_interview(facts),
        reposted(facts),
        open_long(facts, now),
    ]


def level_of(statuses: list[str]) -> Level:
    """One red flag makes a job Risky; anything to look at makes it Check first."""
    if "fail" in statuses:
        return "risky"
    return "check" if "warn" in statuses else "high"


# ------------------------------------------------------------------ shared contacts


def contact_keys(description: str) -> set[tuple[str, str]]:
    """Fingerprints of the personal contacts in a post: phone numbers and free email
    addresses. A company's own addresses are left out, or hiding one post would hide the
    whole company (FR-057)."""
    found: set[tuple[str, str]] = set()
    for match in PHONE.finditer(description):
        digits = re.sub(r"\D", "", match.group(0))[-10:]
        if len(digits) == 10:
            around = description[max(0, match.start() - 60) : match.start()]
            kind = "whatsapp" if re.search(APP, around, re.IGNORECASE) else "phone"
            found.add((kind, _hashed(digits)))
    for match in FREE_EMAIL.finditer(description):
        found.add(("email", _hashed(match.group(0).casefold())))
    return found


def _hashed(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()
