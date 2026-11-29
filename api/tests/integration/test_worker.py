"""The scheduled runs end to end: the lock, safe repeats, the brief, alerts and their limits
(J1, J2, J9, E-21). Recorded job boards, stand-in AI and stand-in push: no network."""

import copy
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import select, update

from app.ai.transport import RateLimited, Transport
from app.brief import build
from app.config import Settings
from app.core.redis import create_redis
from app.core.time import IST
from app.db.models import AgentRun, Brief, Job, Notification, PushSubscription
from app.notify.push import Device, Gone, Message, NotSent
from app.sources.base import BoardNotFound
from app.sources.safe_fetch import Page, fetch_failed
from app.worker import locks, pipeline
from app.worker.command import NEEDS_FLAG, run_scheduled
from app.worker.router import next_run
from tests.ai_helpers import FakeTransport
from tests.integration.factories import owner_session
from tests.integration.matching_world import World, world
from tests.matching_helpers import WordEmbedder
from tests.source_helpers import recorded

pytestmark = pytest.mark.usefixtures("quick_hashing")

# 05:30 and 07:00 IST on one day.
MORNING = datetime(2026, 11, 30, 5, 30, tzinfo=IST)
SEVEN = datetime(2026, 11, 30, 7, 0, tzinfo=IST)
NOON = datetime(2026, 11, 30, 12, 0, tzinfo=IST)
ANSWER = {
    "score": 88,
    "reasons": [{"kind": "good", "point": "Fits", "quote": "Groww"}] * 3,
    "missing_skills": [],
}


class Boards:
    def __init__(self, jobs: int = 2) -> None:
        data = copy.deepcopy(recorded("greenhouse", "groww"))
        data["jobs"] = data["jobs"][:jobs]
        self.data = data
        self.fails = False

    async def get_json(self, url: str) -> Any:
        if self.fails or "groww" not in url:
            raise BoardNotFound
        return copy.deepcopy(self.data)


@dataclass
class Push:
    sent: list[Message] = field(default_factory=list)
    gone: bool = False
    fail: bool = False

    async def send(self, device: Device, message: Message) -> None:
        if self.gone:
            raise Gone
        if self.fail:
            raise NotSent
        self.sent.append(message)


async def no_page(url: str) -> Page:
    """No test reaches the web: the radar finds nothing there."""
    raise fetch_failed()


@dataclass
class Scheduler:
    me: World
    settings: Settings
    boards: Boards
    push: Push
    lines: list[str] = field(default_factory=list)

    async def run(
        self, kind: str = "morning", at: datetime = MORNING, transport: Transport | None = None
    ) -> int:
        return await run_scheduled(
            self.settings,
            "radar" if kind == "radar" else "morning",
            boards=self.boards,
            transport=transport or FakeTransport(ANSWER),
            embedder=WordEmbedder(),
            pusher=self.push,
            now=at,
            say=self.lines.append,
            fetch_page=no_page,
        )

    async def device(self) -> None:
        async with owner_session(self.settings) as db:
            db.add(
                PushSubscription(
                    user_id=self.me.user_id,
                    endpoint=f"https://fcm.googleapis.com/send/{len(self.push.sent)}",
                    p256dh="p" * 20,
                    auth="a" * 10,
                )
            )

    async def all(self, model: type[Any]) -> list[Any]:
        async with owner_session(self.settings) as db:
            return list((await db.scalars(select(model).order_by(model.created_at))).all())


@pytest.fixture
def ai_settings(test_settings: Settings) -> Settings:
    return test_settings.model_copy(
        update={
            "groq_api_key": SecretStr("test"),
            "groq_zdr_confirmed_on": date(2026, 11, 1),
            "ai_tokens_per_minute": 10_000_000,
            "ai_tokens_per_day": 100_000_000,
            "ai_requests_per_minute": 10_000,
            "ai_requests_per_day": 100_000,
        }
    )


@pytest.fixture
async def scheduler(ai_settings: Settings) -> AsyncIterator[Scheduler]:
    async with world(ai_settings) as me:
        # The company of the recorded board, watched.
        added = await me.call(
            "POST",
            "/api/company-watches",
            {"name": "Groww", "feed_kind": None, "feed_token": None},
        )
        assert added.status_code == 201
        async with owner_session(ai_settings) as db:
            from app.db.models import Company

            company = (await db.scalars(select(Company).where(Company.name == "Groww"))).one()
            company.feed_kind, company.feed_token = "greenhouse", "groww"
        await me.profile()
        # Overnight packs have their own tests (test_agents.py).
        off = await me.call("PUT", "/api/settings/agents", {"overnight_packs": False, "version": 0})
        assert off.status_code == 200, off.text
        yield Scheduler(me, ai_settings, Boards(), Push())


async def test_the_morning_run_makes_todays_brief(scheduler: Scheduler) -> None:
    status = await scheduler.run()

    [run] = await scheduler.all(AgentRun)
    [brief] = await scheduler.all(Brief)
    assert status == 0, scheduler.lines
    assert (run.status, run.kind) == ("done", "morning")
    assert (run.counts["new_jobs"], run.counts["scored"], run.counts["strong"]) == (2, 2, 2)
    assert brief.day == date(2026, 11, 30)
    assert len(brief.items) == 2


async def test_running_again_makes_nothing_twice(scheduler: Scheduler) -> None:
    await scheduler.run()
    await scheduler.run(at=MORNING + timedelta(minutes=10))

    assert len(await scheduler.all(AgentRun)) == 2
    [brief] = await scheduler.all(Brief)
    assert brief.version == 2
    keys = [n.dedupe_key for n in await scheduler.all(Notification)]
    assert len(keys) == len(set(keys))


async def test_a_second_run_at_the_same_time_is_skipped(
    scheduler: Scheduler,
) -> None:
    redis = create_redis(scheduler.settings.redis_url.get_secret_value())
    async with locks.run_lock(redis) as held:
        assert held
        status = await scheduler.run()
    await redis.aclose()

    assert status == 0
    assert "skipped" in scheduler.lines[0]
    assert await scheduler.all(AgentRun) == []
    # Released: the next one runs.
    await scheduler.run()
    assert len(await scheduler.all(AgentRun)) == 1


async def test_a_lock_is_released_only_by_its_owner(test_settings: Settings) -> None:
    redis = create_redis(test_settings.redis_url.get_secret_value())
    async with locks.run_lock(redis, "test-lock") as held:
        assert held
        await redis.set("test-lock", "another run")
    assert await redis.get("test-lock") == "another run"
    await redis.aclose()


async def test_a_run_cut_off_earlier_is_closed_by_the_next(scheduler: Scheduler) -> None:
    async with owner_session(scheduler.settings) as db:
        db.add(
            AgentRun(
                user_id=scheduler.me.user_id,
                kind="radar",
                created_at=MORNING - timedelta(hours=3),
            )
        )

    await scheduler.run()

    old, new = await scheduler.all(AgentRun)
    assert (old.status, new.status) == ("failed", "done")
    assert old.problem == "The run was cut off before it finished."


async def test_ai_limits_leave_scores_pending_and_still_make_the_brief(
    scheduler: Scheduler,
) -> None:
    await scheduler.device()

    await scheduler.run(at=NOON, transport=FakeTransport(RateLimited(3600)))

    [run] = await scheduler.all(AgentRun)
    [brief] = await scheduler.all(Brief)
    assert (run.status, run.counts["scores_waiting"]) == ("done", 2)
    assert run.problem
    assert brief.stats["scores_waiting"] == 2
    assert sorted(m.title for m in scheduler.push.sent) == [
        "AI scoring is waiting",
        "Your morning brief is ready",
    ]
    # Once a day only.
    await scheduler.run(
        "radar", at=NOON + timedelta(hours=1), transport=FakeTransport(RateLimited(3600))
    )
    assert len(scheduler.push.sent) == 2


async def test_the_brief_push_waits_until_seven(scheduler: Scheduler) -> None:
    await scheduler.device()

    await scheduler.run(at=MORNING)
    before = list(scheduler.push.sent)
    await scheduler.run("radar", at=SEVEN)

    assert before == []
    titles = [m.title for m in scheduler.push.sent]
    assert titles.count("Your morning brief is ready") == 1


async def test_a_strong_fresh_job_alerts_exactly_once(scheduler: Scheduler) -> None:
    await scheduler.device()

    await scheduler.run("radar", at=NOON)
    await scheduler.run("radar", at=NOON + timedelta(hours=1))

    jobs = [m for m in scheduler.push.sent if m.title.startswith("New match 88")]
    assert len(jobs) == 2
    assert all(m.url == "/today/fresh" for m in jobs)
    assert len(await scheduler.all(Notification)) == 2


async def test_alerts_stop_at_the_daily_cap(scheduler: Scheduler) -> None:
    await scheduler.device()
    scheduler.boards = Boards(jobs=4)
    saved = await scheduler.me.get("/api/settings/alerts")
    await scheduler.me.call(
        "PUT",
        "/api/settings/alerts",
        {k: v for k, v in saved.items() if k not in ("devices", "set_up")} | {"max_per_day": 3},
    )

    await scheduler.run("radar", at=NOON)

    assert len([m for m in scheduler.push.sent if m.title.startswith("New match")]) == 3
    states = sorted(n.status for n in await scheduler.all(Notification))
    assert states == ["sent", "sent", "sent", "skipped"]


async def test_nothing_is_sent_in_quiet_hours(scheduler: Scheduler) -> None:
    await scheduler.device()
    night = datetime(2026, 11, 30, 23, 0, tzinfo=IST)

    await scheduler.run("radar", at=night)

    assert scheduler.push.sent == []
    assert {n.status for n in await scheduler.all(Notification)} == {"pending"}


async def test_a_company_with_alerts_off_stays_quiet(scheduler: Scheduler) -> None:
    await scheduler.device()
    watches = (await scheduler.me.get("/api/company-watches"))["items"]
    groww = next(w for w in watches if w["name"] == "Groww")
    await scheduler.me.call("PATCH", f"/api/company-watches/{groww['id']}", {"alerts_on": False})

    await scheduler.run("radar", at=NOON)

    assert scheduler.push.sent == []


async def test_a_device_that_is_gone_is_forgotten(scheduler: Scheduler) -> None:
    await scheduler.device()
    scheduler.push.gone = True

    await scheduler.run("radar", at=NOON)

    assert await scheduler.all(PushSubscription) == []


async def test_a_push_that_fails_is_tried_three_times(scheduler: Scheduler) -> None:
    await scheduler.device()
    scheduler.push.fail = True

    for hour in range(3):
        await scheduler.run("radar", at=NOON + timedelta(hours=hour))

    assert {n.status for n in await scheduler.all(Notification)} == {"failed"}


async def test_an_old_alert_expires_instead_of_arriving_late(scheduler: Scheduler) -> None:
    await scheduler.device()
    await scheduler.run("radar", at=datetime(2026, 11, 30, 23, 0, tzinfo=IST))

    await scheduler.run("radar", at=datetime(2026, 12, 1, 12, 0, tzinfo=IST))

    assert scheduler.push.sent == [] or all(m.title.startswith("Your") for m in scheduler.push.sent)
    assert "expired" in {n.status for n in await scheduler.all(Notification)}


async def test_a_failing_board_does_not_fail_the_run(scheduler: Scheduler) -> None:
    scheduler.boards.fails = True

    status = await scheduler.run()

    [run] = await scheduler.all(AgentRun)
    assert (status, run.status, run.counts["boards_failed"]) == (0, "done", 1)


async def test_a_failed_morning_run_says_so_once(
    scheduler: Scheduler, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E-22."""
    await scheduler.device()

    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError

    monkeypatch.setattr(pipeline, "run_fetch", broken)

    first = await scheduler.run(at=NOON)
    second = await scheduler.run(at=NOON + timedelta(minutes=5))

    assert (first, second) == (1, 1)
    assert [m.title for m in scheduler.push.sent] == ["This morning’s run did not finish"]
    assert {run.status for run in await scheduler.all(AgentRun)} == {"failed"}


async def test_the_radar_scores_only_new_and_waiting_jobs(scheduler: Scheduler) -> None:
    await scheduler.run("radar", at=NOON)
    async with owner_session(scheduler.settings) as db:
        await db.execute(update(Job).values(first_seen_at=NOON - timedelta(days=2)))
    transport = FakeTransport(ANSWER)

    await scheduler.run("radar", at=NOON + timedelta(hours=1), transport=transport)

    # The description check may run; no job is scored again.
    assert [call for call in transport.sent if call.prompt.startswith("job_score")] == []


async def test_production_needs_the_flag(scheduler: Scheduler) -> None:
    settings = scheduler.settings.model_copy(update={"app_env": "production"})
    lines: list[str] = []

    status = await run_scheduled(settings, "radar", say=lines.append)

    assert (status, lines) == (1, [NEEDS_FLAG])


async def test_without_redis_nothing_runs(scheduler: Scheduler) -> None:
    """E-62."""
    unreachable = SecretStr("redis://127.0.0.1:1/0")
    scheduler.settings = scheduler.settings.model_copy(update={"redis_url": unreachable})

    status = await scheduler.run()

    assert status == 1
    [line] = scheduler.lines
    # A refused connection or a timeout, depending on the computer.
    assert line.startswith("Redis could not be reached (")
    assert line.endswith("). Nothing was run.")
    assert await scheduler.all(AgentRun) == []


async def test_with_nothing_to_do_the_run_says_so(ai_settings: Settings) -> None:
    lines: list[str] = []

    status = await run_scheduled(
        ai_settings,
        "morning",
        boards=Boards(),
        transport=FakeTransport(ANSWER),
        embedder=WordEmbedder(),
        say=lines.append,
    )

    assert status == 0
    assert "Nothing to do yet" in lines[0]


@pytest.mark.parametrize(
    ("moment", "day"),
    [
        # 01:30 UTC is already the next morning in India.
        (datetime.fromisoformat("2026-11-30T01:30:00+00:00"), date(2026, 11, 30)),
        (datetime.fromisoformat("2026-11-29T18:29:00+00:00"), date(2026, 11, 29)),
        (datetime.fromisoformat("2026-11-29T18:31:00+00:00"), date(2026, 11, 30)),
    ],
)
def test_the_brief_day_is_the_day_in_india(moment: datetime, day: date) -> None:
    assert build.today(moment) == day


@pytest.mark.parametrize(
    ("now", "kind", "at"),
    [
        ("2026-11-30T04:00:00+05:30", "morning", "2026-11-30T05:30:00+05:30"),
        ("2026-11-30T05:30:00+05:30", "radar", "2026-11-30T07:00:00+05:30"),
        ("2026-11-30T13:10:00+05:30", "radar", "2026-11-30T14:00:00+05:30"),
        ("2026-11-30T21:00:00+05:30", "morning", "2026-12-01T05:30:00+05:30"),
    ],
)
def test_the_next_run_follows_the_schedule(now: str, kind: str, at: str) -> None:
    found = next_run(datetime.fromisoformat(now))

    assert (found.kind, found.at) == (kind, datetime.fromisoformat(at))
