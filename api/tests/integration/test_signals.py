"""The company radar (J5, FR-034): the newest public hiring signal of each watched company.
The web is a stand-in with made-up pages."""

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.agents import signals
from app.config import Settings
from app.db.models import Company, Job
from app.sources.safe_fetch import Page, fetch_failed
from tests.integration.factories import owner_session
from tests.integration.matching_world import World, world

NOW = datetime(2026, 11, 30, 0, 0, tzinfo=UTC)
CAREERS = "https://www.acmelabs.in/careers"
BLOG = "https://www.acmelabs.in/blog"


class Web:
    def __init__(self) -> None:
        self.pages: dict[str, str] = {
            CAREERS: '<h1>Work with us</h1><p>Three teams.</p><a href="/blog">Blog</a>',
            BLOG: '<time datetime="2026-11-25">25 Nov</time><h2>How we made billing faster</h2>',
        }
        self.asked: list[str] = []

    async def __call__(self, url: str) -> Page:
        self.asked.append(url)
        if url not in self.pages:
            raise fetch_failed()
        text = self.pages[url]
        return Page(url, "application/json" if text.startswith(("{", "[")) else "text/html", text)


@pytest.fixture
async def me(test_settings: Settings) -> AsyncIterator[World]:
    async with world(test_settings) as made:
        async with owner_session(test_settings) as db:
            await db.execute(
                update(Company).where(Company.id == made.company_id).values(careers_url=CAREERS)
            )
        yield made


async def company(me: World) -> Company:
    async with owner_session(me.settings) as db:
        return (await db.scalars(select(Company).where(Company.id == me.company_id))).one()


async def check(me: World, web: Web, now: datetime = NOW) -> int:
    return await signals.run(me.sessions, web, me.user_id, now)


def test_the_newest_recent_signal_wins() -> None:
    today = date(2026, 11, 30)
    blog = signals.Signal("blog", "Post", None, date(2026, 11, 25))
    job = signals.Signal("job", "Role", None, date(2026, 11, 25))
    newer = signals.Signal("github", "Code", None, date(2026, 11, 28))
    old = signals.Signal("job", "Old", None, date(2026, 10, 1))
    ahead = signals.Signal("blog", "Ahead", None, date(2026, 12, 30))

    assert signals.best([blog, job, old, ahead], today) == job
    assert signals.best([blog, job, newer], today) == newer
    assert signals.best([old, ahead], today) is None


async def test_a_blog_post_is_found_once(me: World) -> None:
    web = Web()

    first = await check(me, web)
    soon = await check(me, web, NOW + timedelta(hours=1))
    next_day = await check(me, web, NOW + timedelta(days=1))

    found = await company(me)
    assert (first, soon, next_day) == (1, 0, 0)
    assert (found.signal_kind, found.signal_title) == ("blog", "How we made billing faster")
    assert found.signal_url == BLOG
    assert web.asked.count(CAREERS) == 2


async def test_a_new_job_post_is_the_signal_and_shows_on_the_job_page(me: World) -> None:
    job_id = await me.job("Data Engineer", first_seen_at=NOW - timedelta(hours=2))

    assert await check(me, Web()) == 1

    job = await me.get(f"/api/jobs/{job_id}")
    assert job["company_info"]["signal"]["title"] == "New role: Data Engineer"
    assert job["company_info"]["signal"]["kind"] == "job"
    assert job["company_info"]["watching_since"] is not None


async def test_code_and_news_from_public_sources_are_read(me: World) -> None:
    web = Web()
    web.pages |= {
        "https://api.github.com/orgs/acmelabs": json.dumps(
            {"login": "acmelabs", "blog": "https://acmelabs.in"}
        ),
        "https://api.github.com/orgs/acmelabs/repos?sort=pushed&per_page=5&type=public": json.dumps(
            [
                {
                    "name": "billing-ui",
                    "pushed_at": "2026-11-29T00:00:00Z",
                    "html_url": "https://github.com/acmelabs/billing-ui",
                }
            ]
        ),
    }

    await check(me, web)

    found = await company(me)
    assert (found.signal_kind, found.signal_title) == ("github", "Public code updated: billing-ui")


async def test_a_changed_careers_page_is_noticed(me: World) -> None:
    web = Web()
    web.pages = {CAREERS: "<p>Three teams.</p>"}
    first = await check(me, web)
    web.pages = {CAREERS: "<p>Four teams.</p>"}

    changed = await check(me, web, NOW + timedelta(days=1))

    assert (first, changed) == (0, 1)
    assert (await company(me)).signal_title == "Their careers page changed"


async def test_a_page_that_cannot_be_read_changes_nothing(me: World) -> None:
    web = Web()
    web.pages = {}

    assert await check(me, web) == 0

    found = await company(me)
    assert found.signal_title is None
    assert found.signals_checked_at == NOW


async def test_private_jobs_are_never_a_signal(me: World) -> None:
    await me.job("Secret role", added_by=me.user_id, first_seen_at=NOW)
    web = Web()
    web.pages = {}

    await check(me, web)

    assert (await company(me)).signal_title is None
    async with owner_session(me.settings) as db:
        assert (await db.scalars(select(Job.id).where(Job.id == uuid.uuid4()))).first() is None
