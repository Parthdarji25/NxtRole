"""The company radar: once a day, the newest hiring signal of each watched company (J5,
FR-034): a new job post, a blog or news headline, a Hacker News story, a public repository
push, or a changed careers page. Public pages only, no sign-in, no AI, no funding news
(D-021). Nothing about the owner is read or sent.
"""

import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents import research, web
from app.companies.detect import FetchPage
from app.companies.models import Company, CompanyWatch
from app.core.errors import AppError
from app.core.time import IST
from app.db.session import set_current_user
from app.jobs.models import Job

# Checked again after this long; a little under a day, so that a morning run is not skipped.
EVERY = timedelta(hours=20)
# Anything older than this says nothing about hiring now.
RECENT = timedelta(days=14)
# Companies checked in one run, so that a run stays short.
MOST_COMPANIES = 30
# Newest first; on the same day the earlier kind wins.
ORDER = ("job", "blog", "hacker_news", "github", "careers_page")

log = structlog.get_logger("nxtrole.radar")


@dataclass(frozen=True)
class Signal:
    kind: str
    title: str
    url: str | None
    on: date


def best(found: list[Signal], today: date) -> Signal | None:
    recent = [each for each in found if today - RECENT <= each.on <= today]
    if not recent:
        return None
    return min(recent, key=lambda each: (-each.on.toordinal(), ORDER.index(each.kind)))


def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


async def _attempt[T](work: Callable[[], Awaitable[T]]) -> T | None:
    """One public source. Its trouble never stops the others."""
    try:
        return await work()
    except (AppError, ValueError, KeyError, TypeError):
        return None
    except Exception as error:
        log.warning("signal_source_failed", error_type=type(error).__name__)
        return None


async def _new_post(db: AsyncSession, company_id: uuid.UUID, now: datetime) -> list[Signal]:
    row = (
        await db.execute(
            select(Job.title, Job.apply_url, Job.url, Job.first_seen_at)
            .where(
                Job.company_id == company_id,
                Job.added_by_user_id.is_(None),
                Job.closed_at.is_(None),
                Job.first_seen_at >= now - RECENT,
            )
            .order_by(Job.first_seen_at.desc(), Job.id)
            .limit(1)
        )
    ).first()
    if row is None:
        return []
    title, apply_url, url, seen = row
    return [
        Signal("job", f"New role: {title}"[:200], apply_url or url, seen.astimezone(IST).date())
    ]


async def _public(
    fetch_page: FetchPage,
    domain: str | None,
    careers: str | None,
    old_hash: str | None,
    today: date,
) -> tuple[list[Signal], str | None]:
    found: list[Signal] = []
    new_hash = old_hash

    async def page(address: str) -> web.Reading:
        fetched = await fetch_page(address)
        return web.read(fetched.text, fetched.url)

    async def data(address: str) -> Any:
        return json.loads((await fetch_page(address)).text)

    home = await _attempt(lambda: page(careers)) if careers else None
    if home is not None and careers:
        new_hash = hashlib.sha256(" ".join(home.text.split()).encode()).hexdigest()
        # The first reading has nothing to compare with.
        if old_hash is not None and new_hash != old_hash:
            found.append(Signal("careers_page", "Their careers page changed", careers, today))
        blog = research.blog_link(home, domain)
        news = await _attempt(lambda: page(blog)) if blog else None
        if news is not None and blog:
            found += [
                Signal("blog", headline.title[:200], blog, on)
                for headline in news.headlines
                if headline.date and (on := _day(headline.date))
            ]
    if domain:
        about = research.github_address(domain)
        organisation = await _attempt(lambda: data(about))
        if research.is_theirs(organisation, domain):
            rows = await _attempt(lambda: data(research.repos_address(about)))
            found += [
                Signal("github", f"Public code updated: {repo['name']}", repo["url"], on)
                for repo in research.repos_of(rows)
                if (on := _day(repo["pushed"]))
            ]
        stories = await _attempt(lambda: data(research.stories_address(domain)))
        found += [
            Signal("hacker_news", story["title"], story["url"], on)
            for story in research.stories_of(stories, domain)
            if (on := _day(story["date"]))
        ]
    return found, new_hash


async def check(
    sessions: async_sessionmaker[AsyncSession],
    fetch_page: FetchPage,
    user_id: uuid.UUID,
    company_id: uuid.UUID,
    now: datetime,
) -> bool:
    """Whether the company has a signal it did not have before."""
    today = now.astimezone(IST).date()
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        company = await db.get(Company, company_id)
        if company is None:
            return False
        posts = await _new_post(db, company_id, now)
        urls = (
            await db.scalars(
                select(Job.apply_url)
                .where(Job.company_id == company_id, Job.added_by_user_id.is_(None))
                .limit(20)
            )
        ).all()
        domain = research.domain_of(company.domain, [company.careers_url, *urls])
        careers = company.careers_url or (f"https://{domain}" if domain else None)
        old_hash = company.careers_hash
    # The web is read with no database session open.
    public, new_hash = await _public(fetch_page, domain, careers, old_hash, today)
    signal = best([*posts, *public], today)
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        company = await db.get(Company, company_id)
        if company is None:
            return False
        company.signals_checked_at = now
        company.careers_hash = new_hash
        if signal is None:
            return False
        before = (company.signal_kind, company.signal_title)
        # A careers page change is old news once something dated is already shown.
        if signal.kind == "careers_page" and company.signal_on == signal.on:
            return False
        company.signal_kind, company.signal_title = signal.kind, signal.title
        company.signal_url, company.signal_on = signal.url, signal.on
        return before != (signal.kind, signal.title)


async def run(
    sessions: async_sessionmaker[AsyncSession],
    fetch_page: FetchPage,
    user_id: uuid.UUID,
    now: datetime,
) -> int:
    """Checks the watched companies that are due. Returns how many have a new signal."""
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        due = (
            await db.scalars(
                select(Company.id)
                .join(CompanyWatch, CompanyWatch.company_id == Company.id)
                .where(
                    CompanyWatch.user_id == user_id,
                    CompanyWatch.paused.is_(False),
                    (Company.signals_checked_at.is_(None))
                    | (Company.signals_checked_at <= now - EVERY),
                )
                .order_by(Company.signals_checked_at.asc().nulls_first(), Company.id)
                .limit(MOST_COMPANIES)
            )
        ).all()
    new = 0
    for company_id in due:
        new += await check(sessions, fetch_page, user_id, company_id, now)
    return new
