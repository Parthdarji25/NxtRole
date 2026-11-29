"""How long companies took to reply, from the owner's own applications only (FR-112)."""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

from app.applications.models import Application
from app.core.time import IST


@dataclass(frozen=True)
class ReplyTimes:
    # The middle number of days, and how many applications it comes from.
    days: int
    applications: int


def days_to_reply(card: Application) -> int | None:
    if card.applied_at is None or card.replied_at is None:
        return None
    sent = card.applied_at.astimezone(IST).date()
    return max(0, (card.replied_at.astimezone(IST).date() - sent).days)


def by_company(
    cards: Sequence[Application], company_of: dict[uuid.UUID, uuid.UUID]
) -> dict[uuid.UUID, ReplyTimes]:
    """`company_of` maps a job to its company."""
    found: defaultdict[uuid.UUID, list[int]] = defaultdict(list)
    for card in cards:
        days = days_to_reply(card)
        company = company_of.get(card.job_id)
        if days is not None and company is not None:
            found[company].append(days)
    return {
        company: ReplyTimes(round(median(values)), len(values)) for company, values in found.items()
    }


def words(times: ReplyTimes | None) -> str:
    if times is None:
        return "No history with this company yet"
    days = "day" if times.days == 1 else "days"
    past = "application" if times.applications == 1 else "applications"
    return f"Usually replies in {times.days} {days} ({times.applications} past {past})"
