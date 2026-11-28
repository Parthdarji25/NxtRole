"""Lever's public postings API: https://github.com/lever/postings-api"""

import html
from datetime import UTC, datetime
from typing import Any

from app.sources.base import (
    Interval,
    JsonGetter,
    Pay,
    Posting,
    Workplace,
    listed,
    path_part,
    web_address,
    words,
)

URL = "https://api.lever.co/v0/postings/{}?mode=json"
# Boards kept in Europe have their own address. Their name is stored as "eu:acme".
EU_URL = "https://api.eu.lever.co/v0/postings/{}?mode=json"
EU_PREFIX = "eu:"
WORKPLACES: dict[str, Workplace] = {
    "onsite": "onsite",
    "on-site": "onsite",
    "remote": "remote",
    "hybrid": "hybrid",
}
INTERVALS: tuple[Interval, ...] = ("year", "month", "week", "day", "hour")


def board_url(token: str) -> str:
    if token.startswith(EU_PREFIX):
        return EU_URL.format(path_part(token.removeprefix(EU_PREFIX)))
    return URL.format(path_part(token))


def _description(job: dict[str, Any]) -> tuple[str, bool]:
    """The opening, the lists with their headings, and the closing words."""
    parts = [words(job.get("description")) or ""]
    lists = job.get("lists")
    for entry in lists if isinstance(lists, list) else []:
        if isinstance(entry, dict):
            heading = html.escape(words(entry.get("text")) or "")
            parts.append(f"<h3>{heading}</h3><ul>{words(entry.get('content')) or ''}</ul>")
    parts.append(words(job.get("additional")) or "")
    joined = "\n".join(part for part in parts if part)
    if joined:
        return joined, True
    return words(job.get("descriptionPlain")) or "", False


def _pay(job: dict[str, Any]) -> Pay | None:
    stated = job.get("salaryRange")
    if not isinstance(stated, dict):
        return None
    currency = words(stated.get("currency"))
    low, high = (
        value if isinstance(value, int | float) else None
        for value in (stated.get("min"), stated.get("max"))
    )
    if currency is None or (low is None and high is None):
        return None
    interval = words(stated.get("interval")) or ""
    return Pay(low, high, currency, next((i for i in INTERVALS if i in interval), None))


def _created(value: Any) -> datetime | None:
    """Lever counts milliseconds since 1970."""
    if not isinstance(value, int) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value / 1000, UTC)
    except (OverflowError, OSError, ValueError):
        return None


def normalize(job: dict[str, Any]) -> Posting | None:
    title = words(job.get("text"))
    external_id = words(job.get("id"))
    if title is None or external_id is None:
        return None
    categories = job.get("categories")
    categories = categories if isinstance(categories, dict) else {}
    every = categories.get("allLocations")
    places = [words(categories.get("location"))]
    places += [words(place) for place in every] if isinstance(every, list) else []
    description, is_html = _description(job)
    return Posting(
        external_id=external_id,
        title=title,
        description=description,
        description_is_html=is_html,
        url=web_address(job.get("hostedUrl")),
        apply_url=web_address(job.get("applyUrl")),
        locations=tuple(dict.fromkeys(place for place in places if place)),
        posted_at=_created(job.get("createdAt")),
        workplace=WORKPLACES.get((words(job.get("workplaceType")) or "").lower()),
        country=words(job.get("country")),
        salary_text=words(job.get("salaryDescriptionPlain")),
        pay=_pay(job),
    )


class Lever:
    kind = "lever"

    async def fetch(self, client: JsonGetter, token: str) -> list[Posting]:
        data = await client.get_json(board_url(token))
        return [posting for job in listed(data) if (posting := normalize(job))]
