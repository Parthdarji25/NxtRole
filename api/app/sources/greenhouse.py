"""Greenhouse's public job board API: https://developers.greenhouse.io/job-board.html"""

import html
from typing import Any

from app.sources.base import (
    JsonGetter,
    Posting,
    iso_time,
    listed,
    path_part,
    web_address,
    words,
)

URL = "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"


def _locations(job: dict[str, Any]) -> tuple[str, ...]:
    main = job.get("location")
    found = [words(main.get("name"))] if isinstance(main, dict) else []
    offices = job.get("offices")
    if not any(found) and isinstance(offices, list):
        found = [
            words(office.get("location") or office.get("name"))
            for office in offices
            if isinstance(office, dict)
        ]
    return tuple(place for place in found if place)


def normalize(job: dict[str, Any]) -> Posting | None:
    """None when the entry has no id or title."""
    title = words(job.get("title"))
    if title is None or job.get("id") is None:
        return None
    url = web_address(job.get("absolute_url"))
    return Posting(
        external_id=str(job["id"]),
        title=title,
        # The HTML arrives written as entities: "&lt;p&gt;".
        description=html.unescape(words(job.get("content")) or ""),
        description_is_html=True,
        url=url,
        apply_url=url,
        locations=_locations(job),
        # `updated_at` is the last edit, not the day it was posted.
        posted_at=iso_time(job.get("first_published")),
        company_name=words(job.get("company_name")),
    )


class Greenhouse:
    kind = "greenhouse"

    async def fetch(self, client: JsonGetter, token: str) -> list[Posting]:
        data = await client.get_json(URL.format(path_part(token)))
        return [posting for job in listed(data, "jobs") if (posting := normalize(job))]
