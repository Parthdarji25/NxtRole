"""Fetching watched companies' boards: new, changed, merged, reposted, closed and failing
(FR-030, FR-044, E-10, E-12, E-13, E-20, E-59). Recorded boards, no network."""

import copy
from collections.abc import AsyncIterator
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import Company, CompanyWatch, Job, JobSighting, Source, User
from app.db.session import create_engine, create_session_factory
from app.jobs.command import fetch_jobs
from app.jobs.fetch import Report, run_fetch
from app.sources.base import BoardNotFound, SourceRateLimited, SourceUnavailable
from tests.integration.factories import add_job, owner_session
from tests.matching_helpers import WordEmbedder
from tests.source_helpers import recorded

START = datetime(2026, 11, 28, 6, 0, tzinfo=UTC)
NOTHING = {"new": 0, "updated": 0, "merged": 0, "reposted": 0, "reopened": 0, "closed": 0}


def board() -> dict[str, Any]:
    return copy.deepcopy(recorded("greenhouse", "groww"))


class Boards:
    """Gives each board its answer, by name. Set an exception to make it fail."""

    def __init__(self, **answers: Any) -> None:
        self.answers = answers
        self.asked: list[str] = []

    async def get_json(self, url: str) -> Any:
        token = url.split("/boards/")[1].split("/")[0]
        self.asked.append(token)
        answer = self.answers[token]
        if isinstance(answer, Exception):
            raise answer
        return answer


class World:
    def __init__(self, settings: Settings, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.settings = settings
        self.sessions = sessions

    async def watch(
        self, name: str = "Groww", board_name: str = "groww", *, paused: bool = False
    ) -> None:
        async with owner_session(self.settings) as db:
            user = (await db.scalars(select(User))).first()
            if user is None:
                user = User(email="a@example.com", password_hash="x", recovery_code_hash="x")
                db.add(user)
                await db.flush()
            company = Company(
                name=name,
                normalized_name=name.lower(),
                feed_kind="greenhouse",
                feed_token=board_name,
            )
            db.add(company)
            await db.flush()
            db.add(CompanyWatch(user_id=user.id, company_id=company.id, paused=paused))

    async def fetch(self, client: Boards, hours: float = 0) -> Report:
        return await run_fetch(self.sessions, client, now=START + timedelta(hours=hours))

    async def jobs(self) -> list[Job]:
        async with owner_session(self.settings) as db:
            return list((await db.scalars(select(Job).order_by(Job.external_id))).all())

    async def source(self) -> Source:
        async with owner_session(self.settings) as db:
            statement = select(Source).where(Source.kind == "greenhouse")
            return (await db.scalars(statement)).one()

    async def company(self, name: str = "Groww") -> Company:
        async with owner_session(self.settings) as db:
            return (await db.scalars(select(Company).where(Company.name == name))).one()


@pytest.fixture
async def world(test_settings: Settings) -> AsyncIterator[World]:
    # The fetch runs as the limited database user, signed in as nobody.
    engine = create_engine(test_settings.database_url.get_secret_value())
    yield World(test_settings, create_session_factory(engine))
    await engine.dispose()


def counts(report: Report) -> dict[str, int]:
    return asdict(report.totals())


async def test_a_watched_board_is_saved_once(world: World) -> None:
    await world.watch()
    data = board()
    total = len(data["jobs"])

    first = await world.fetch(Boards(groww=data))
    second = await world.fetch(Boards(groww=data), hours=1)

    assert counts(first) == NOTHING | {"new": total}
    assert counts(second) == NOTHING
    jobs = await world.jobs()
    assert len(jobs) == total
    assert {job.country for job in jobs} == {"IN"}
    assert all(job.added_by_user_id is None for job in jobs)
    assert jobs[0].last_seen_at == START + timedelta(hours=1)
    assert jobs[0].first_seen_at == START
    company = await world.company()
    assert (company.open_jobs, company.feed_error) == (total, None)
    source = await world.source()
    assert (source.status, source.last_ok_at) == ("ok", START + timedelta(hours=1))


async def test_companies_nobody_watches_are_not_fetched(world: World) -> None:
    await world.watch(paused=True)
    async with owner_session(world.settings) as db:
        db.add(
            Company(name="Other", normalized_name="other", feed_kind="greenhouse", feed_token="o")
        )
    client = Boards()

    report = await world.fetch(client)

    assert (client.asked, report.boards) == ([], [])


async def test_an_edited_posting_is_updated(world: World) -> None:
    await world.watch()
    data = board()
    await world.fetch(Boards(groww=data))
    data["jobs"][0]["content"] = "&lt;p&gt;A new description.&lt;/p&gt;"

    report = await world.fetch(Boards(groww=data), hours=1)

    assert counts(report) == NOTHING | {"updated": 1}
    changed = [j for j in await world.jobs() if j.external_id == str(data["jobs"][0]["id"])]
    assert changed[0].description_text == "A new description."


async def test_ingest_dedupes_same_job_listed_twice(world: World) -> None:
    """E-10: one card, with both listings kept."""
    await world.watch()
    data = board()
    twin = copy.deepcopy(data["jobs"][0]) | {"id": 111}
    data["jobs"].append(twin)

    report = await world.fetch(Boards(groww=data))
    again = await world.fetch(Boards(groww=data), hours=1)

    assert counts(report) == NOTHING | {"new": len(data["jobs"]) - 1, "merged": 1}
    assert counts(again) == NOTHING
    async with owner_session(world.settings) as db:
        listings = (await db.scalars(select(JobSighting))).all()
    assert len(listings) == len(data["jobs"])
    assert len({listing.job_id for listing in listings}) == len(data["jobs"]) - 1
    # Two openings listed together are not a repost.
    assert {job.repost_count for job in await world.jobs()} == {0}


async def test_ingest_marks_closed_and_keeps_snapshot(world: World) -> None:
    """E-13: closed after two checks without it, and its words are kept."""
    await world.watch()
    data = board()
    await world.fetch(Boards(groww=data))
    gone = data["jobs"].pop(0)

    once = await world.fetch(Boards(groww=data), hours=1)
    twice = await world.fetch(Boards(groww=data), hours=2)
    thrice = await world.fetch(Boards(groww=data), hours=3)

    assert (counts(once)["closed"], counts(twice)["closed"], counts(thrice)["closed"]) == (0, 1, 0)
    closed = [j for j in await world.jobs() if j.closed_at]
    assert [j.external_id for j in closed] == [str(gone["id"])]
    assert closed[0].description_text


async def test_a_job_listed_again_is_reopened(world: World) -> None:
    await world.watch()
    full = board()
    shorter = board()
    shorter["jobs"].pop(0)
    await world.fetch(Boards(groww=full))
    await world.fetch(Boards(groww=shorter), hours=1)
    await world.fetch(Boards(groww=shorter), hours=2)

    report = await world.fetch(Boards(groww=full), hours=3)

    assert counts(report) == NOTHING | {"reopened": 1}
    assert not [job for job in await world.jobs() if job.closed_at]


@pytest.mark.parametrize(("days", "reposted"), [(1, True), (59, True), (61, False)])
async def test_the_same_job_under_a_new_id_is_a_repost_within_60_days(
    world: World, days: int, reposted: bool
) -> None:
    """E-12."""
    await world.watch()
    data = board()
    await world.fetch(Boards(groww=data))
    shorter = board()
    removed = shorter["jobs"].pop(0)
    await world.fetch(Boards(groww=shorter), hours=1)
    await world.fetch(Boards(groww=shorter), hours=2)
    shorter["jobs"].append(removed | {"id": 222})

    report = await world.fetch(Boards(groww=shorter), hours=days * 24)

    jobs = await world.jobs()
    if reposted:
        assert counts(report) == NOTHING | {"reposted": 1, "reopened": 1}
        assert len(jobs) == len(data["jobs"])
        assert sum(job.repost_count for job in jobs) == 1
    else:
        assert counts(report) == NOTHING | {"new": 1}
        assert len(jobs) == len(data["jobs"]) + 1


async def test_a_repost_is_noticed_when_the_swap_happens_between_two_checks(world: World) -> None:
    await world.watch()
    data = board()
    await world.fetch(Boards(groww=data))
    data["jobs"][0]["id"] = 333

    first = await world.fetch(Boards(groww=data), hours=1)
    later = await world.fetch(Boards(groww=data), hours=2)

    assert counts(first) == NOTHING | {"reposted": 1}
    assert counts(later) == NOTHING


async def test_a_job_added_by_hand_is_never_touched(world: World) -> None:
    await world.watch()
    data = board()
    company = await world.company()
    async with owner_session(world.settings) as db:
        user = (await db.scalars(select(User))).one()
        mine = await add_job(db, added_by=user.id)
        mine.company_id = company.id

    await world.fetch(Boards(groww=data))
    await world.fetch(Boards(groww={"jobs": []}), hours=1)
    await world.fetch(Boards(groww={"jobs": []}), hours=2)

    private = [j for j in await world.jobs() if j.added_by_user_id]
    assert [(j.closed_at, j.missed_runs) for j in private] == [(None, 0)]


@pytest.mark.parametrize(
    "failure",
    [SourceUnavailable(), {"unexpected": True}, RuntimeError("boom")],
    ids=["timeout", "malformed", "our-own-fault"],
)
async def test_one_failing_board_never_stops_the_others(world: World, failure: Any) -> None:
    """E-20."""
    await world.watch("Broken", "broken")
    await world.watch()

    report = await world.fetch(Boards(broken=failure, groww=board()))

    assert [r.board.company for r in report.failed] == ["Broken"]
    assert counts(report)["new"] > 0
    assert (await world.company("Broken")).feed_error
    # The source works, as another of its boards was read.
    assert (await world.source()).status == "ok"


async def test_a_source_that_fails_completely_is_paused_and_recovers(world: World) -> None:
    await world.watch()

    await world.fetch(Boards(groww=SourceUnavailable()))
    paused = await world.source()
    await world.fetch(Boards(groww=board()), hours=1)
    working = await world.source()

    assert paused.status == "paused"
    assert paused.last_error == SourceUnavailable.message
    assert paused.next_retry_at == START + timedelta(hours=1)
    assert (working.status, working.last_error, working.next_retry_at) == ("ok", None, None)


async def test_a_failed_check_closes_nothing(world: World) -> None:
    await world.watch()
    await world.fetch(Boards(groww=board()))

    for hour in (1, 2, 3):
        await world.fetch(Boards(groww=SourceUnavailable()), hours=hour)

    assert {(job.closed_at, job.missed_runs) for job in await world.jobs()} == {(None, 0)}


async def test_when_a_source_asks_for_quiet_its_other_boards_wait(world: World) -> None:
    await world.watch("Alpha", "alpha")
    await world.watch()
    client = Boards(alpha=SourceRateLimited(120), groww=board())

    report = await world.fetch(client)

    assert client.asked == ["alpha"]
    assert len(report.failed) == 2
    assert (await world.source()).next_retry_at == START + timedelta(seconds=120)


async def test_feed_wrong_board_token(world: World) -> None:
    """E-59: the company shows the problem; the source is not paused."""
    await world.watch()

    report = await world.fetch(Boards(groww=BoardNotFound()))

    assert report.failed[0].error == "That job board was not found."
    assert (await world.company()).feed_error == "That job board was not found."
    assert (await world.source()).status == "ok"


async def test_two_runs_cannot_save_one_board_together(world: World) -> None:
    """E-21."""
    await world.watch()
    company = await world.company()
    async with world.sessions.begin() as other:
        await other.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:board, 0))"),
            {"board": str(company.id)},
        )
        report = await world.fetch(Boards(groww=board()))

    assert report.failed[0].error == "This board is already being checked."
    assert await world.jobs() == []


async def test_the_command_summarises_each_board(world: World) -> None:
    await world.watch("Broken", "broken")
    await world.watch()
    data = board()
    lines: list[str] = []

    status = await fetch_jobs(
        world.settings,
        client=Boards(broken=SourceUnavailable(), groww=data),
        embedder=WordEmbedder(),
        say=lines.append,
    )

    total = len(data["jobs"])
    assert status == 0
    assert lines[0] == "  Broken (greenhouse): FAILED. The source did not answer."
    assert lines[1].startswith(f"  Groww (greenhouse): {total} listed, {total} in India")
    assert lines[2].startswith(f"Total: 2 boards, 1 failed. new {total},")
    assert lines[3] == f"Search by meaning: {total} jobs prepared."
    assert lines[4] == "AI description check skipped: no Groq key in api/.env."


async def test_the_command_goes_on_without_the_local_model(world: World) -> None:
    await world.watch()
    embedder = WordEmbedder()
    embedder.broken = True
    lines: list[str] = []

    status = await fetch_jobs(
        world.settings, client=Boards(groww=board()), embedder=embedder, say=lines.append
    )

    assert status == 0
    assert "Search by meaning: the local model could not be used, so the jobs wait." in lines
    assert await world.jobs()


async def test_the_command_reports_when_nothing_works_or_nothing_is_watched(world: World) -> None:
    lines: list[str] = []
    assert (
        await fetch_jobs(world.settings, client=Boards(), embedder=WordEmbedder(), say=lines.append)
        == 0
    )
    assert "No watched company" in lines[0]

    await world.watch()
    client = Boards(groww=SourceUnavailable())

    assert (
        await fetch_jobs(world.settings, client=client, embedder=WordEmbedder(), say=lines.append)
        == 1
    )
