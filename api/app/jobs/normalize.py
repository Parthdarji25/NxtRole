"""A posting as a source lists it, cleaned into what NxtRole stores."""

from dataclasses import dataclass
from datetime import UTC, datetime

from app.jobs import identity, requirements, salary, text
from app.jobs.places import Place, place_of
from app.sources.base import Posting

MAX_TITLE = 200
MAX_LOCATION = 200


@dataclass(frozen=True)
class JobDraft:
    """Every value of a job that comes from its posting. Names match the columns."""

    external_id: str
    title: str
    normalized_title: str
    description_text: str
    url: str | None
    apply_url: str | None
    location_raw: str | None
    city: str | None
    country: str | None
    remote_type: str
    salary_text: str | None
    salary_min_inr: int | None
    salary_max_inr: int | None
    salary_currency: str | None
    experience_min: int | None
    experience_max: int | None
    notice_requirement: str | None
    posted_at: datetime | None
    content_hash: str
    fingerprint: str


def normalize(
    posting: Posting,
    company: str,
    now: datetime | None = None,
    *,
    keep_anywhere: bool = False,
) -> JobDraft | None:
    """None for a job NxtRole does not show: outside India and not open to it (D-006).
    `keep_anywhere` is for a job the owner adds themselves, wherever it is."""
    place = place_of(posting.locations, posting.workplace, posting.country)
    if place is None:
        if not keep_anywhere:
            return None
        place = Place(None, None, "unknown")
    now = now or datetime.now(UTC)
    title = text.capped(" ".join(text.tidy(posting.title).split()), MAX_TITLE)
    if not title:
        return None
    body = text.description(posting.description, is_html=posting.description_is_html)

    if posting.pay is not None:
        pay = salary.from_pay(posting.pay)
    else:
        pay = salary.from_text(posting.salary_text or "")
        if pay == salary.NOT_STATED:
            pay = salary.from_text(body)
    years = requirements.experience(title, body)
    location = text.capped("; ".join(dict.fromkeys(posting.locations)), MAX_LOCATION) or None
    posted = posting.posted_at
    if posted is not None and posted > now:
        # A date in the future is a mistake of the source.
        posted = now

    return JobDraft(
        external_id=posting.external_id,
        title=title,
        normalized_title=identity.title_key(title),
        description_text=body,
        url=posting.url,
        apply_url=posting.apply_url,
        location_raw=location,
        city=place.city,
        country=place.country,
        remote_type=place.remote_type,
        salary_text=pay.text,
        salary_min_inr=pay.minimum_inr,
        salary_max_inr=pay.maximum_inr,
        salary_currency=pay.currency,
        experience_min=years.minimum,
        experience_max=years.maximum,
        notice_requirement=requirements.notice(body),
        posted_at=posted,
        content_hash=identity.content_hash(title, body, location, pay.text, posting.url),
        fingerprint=identity.fingerprint(company, title, place.city, place.remote_type),
    )
