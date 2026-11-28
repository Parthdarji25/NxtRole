"""Ashby's public job board API:
https://developers.ashbyhq.com/docs/public-job-posting-api
"""

from typing import Any

from app.sources.base import (
    Interval,
    JsonGetter,
    Pay,
    Posting,
    Workplace,
    iso_time,
    listed,
    path_part,
    web_address,
    words,
)

URL = "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=true"
WORKPLACES: dict[str, Workplace] = {"onsite": "onsite", "remote": "remote", "hybrid": "hybrid"}
INTERVALS: dict[str, Interval] = {
    "1 YEAR": "year",
    "1 MONTH": "month",
    "1 WEEK": "week",
    "1 DAY": "day",
    "1 HOUR": "hour",
}


def _country(entry: Any) -> str | None:
    address = entry.get("address") if isinstance(entry, dict) else None
    postal = address.get("postalAddress") if isinstance(address, dict) else None
    return words(postal.get("addressCountry")) if isinstance(postal, dict) else None


def _pay(job: dict[str, Any]) -> Pay | None:
    compensation = job.get("compensation")
    parts = compensation.get("summaryComponents") if isinstance(compensation, dict) else None
    for part in parts if isinstance(parts, list) else []:
        if not isinstance(part, dict) or part.get("compensationType") != "Salary":
            continue
        currency = words(part.get("currencyCode"))
        low, high = (
            value if isinstance(value, int | float) else None
            for value in (part.get("minValue"), part.get("maxValue"))
        )
        if currency and (low is not None or high is not None):
            return Pay(low, high, currency, INTERVALS.get(words(part.get("interval")) or ""))
    return None


def normalize(job: dict[str, Any]) -> Posting | None:
    """None for an entry the company does not list publicly, or without id or title."""
    title = words(job.get("title"))
    external_id = words(job.get("id"))
    if title is None or external_id is None or job.get("isListed") is False:
        return None
    secondary = job.get("secondaryLocations")
    others = [entry for entry in secondary if isinstance(entry, dict)] if secondary else []
    places = [words(job.get("location"))] + [words(entry.get("location")) for entry in others]
    countries = [country for entry in [job, *others] if (country := _country(entry))]
    # India among any of the places counts; otherwise the main place's country.
    country = next((c for c in countries if c.casefold() == "india"), _country(job))
    workplace = WORKPLACES.get((words(job.get("workplaceType")) or "").lower())
    if workplace is None and job.get("isRemote") is True:
        workplace = "remote"
    plain = words(job.get("descriptionPlain"))
    return Posting(
        external_id=external_id,
        title=title,
        description=plain or words(job.get("descriptionHtml")) or "",
        description_is_html=plain is None,
        url=web_address(job.get("jobUrl")),
        apply_url=web_address(job.get("applyUrl")),
        locations=tuple(dict.fromkeys(place for place in places if place)),
        posted_at=iso_time(job.get("publishedAt")),
        workplace=workplace,
        country=country,
        pay=_pay(job),
    )


class Ashby:
    kind = "ashby"

    async def fetch(self, client: JsonGetter, token: str) -> list[Posting]:
        data = await client.get_json(URL.format(path_part(token)))
        return [posting for job in listed(data, "jobs") if (posting := normalize(job))]
