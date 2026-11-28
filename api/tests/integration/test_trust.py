"""Trust results kept with each job, and the one AI signal (FR-052 to FR-056, FR-062).
Recorded boards and a stand-in AI: no network."""

from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.ai.transport import RateLimited
from app.config import Settings
from app.db.models import AiUsage, Job, JobContactKey, TrustCheck, User
from app.db.session import create_engine, create_session_factory
from app.jobs.command import fetch_jobs
from app.trust import rules
from tests.ai_helpers import FakeTransport
from tests.integration.factories import add_job, owner_session
from tests.integration.test_fetch_jobs import START, Boards, World, board
from tests.integration.test_profile import ready

SCAM = (
    "&lt;p&gt;Pay a refundable registration fee of Rs 2,499. WhatsApp your CV to "
    "+91 98765 43210 or hr.hiring@gmail.com.&lt;/p&gt;"
)
SPECIFIC = {"specific": True, "reason": "It names the tools and the team."}
VAGUE = {"specific": False, "reason": "Only general promises."}


@pytest.fixture
async def world(test_settings: Settings) -> AsyncIterator[World]:
    engine = create_engine(test_settings.database_url.get_secret_value())
    yield World(test_settings, create_session_factory(engine))
    await engine.dispose()


async def checks(settings: Settings) -> dict[str, TrustCheck]:
    """By the job's id on its board."""
    async with owner_session(settings) as db:
        statement = select(Job.external_id, TrustCheck).join(
            TrustCheck, TrustCheck.job_id == Job.id
        )
        return {external: check for external, check in (await db.execute(statement)).all()}


def with_scam() -> tuple[dict, str]:  # type: ignore[type-arg]
    data = board()
    data["jobs"][0]["content"] = SCAM
    return data, str(data["jobs"][0]["id"])


async def test_every_fetched_job_has_a_level_with_reasons(world: World) -> None:
    await world.watch()
    data, scam = with_scam()

    await world.fetch(Boards(groww=data))

    found = await checks(world.settings)
    assert set(found) == {str(job["id"]) for job in data["jobs"]}
    assert found[scam].level == "risky"
    assert found[scam].rules_version == rules.RULES_VERSION
    money = next(s for s in found[scam].signals if s["rule"] == "asks_for_money")
    assert money["status"] == "fail"
    assert "registration fee" in money["quote"]
    for check in found.values():
        assert check.level in ("high", "check", "risky")
        assert all(signal["quote"] or signal["fact"] for signal in check.signals)
    async with owner_session(world.settings) as db:
        kinds = {key.kind for key in await db.scalars(select(JobContactKey))}
    assert kinds == {"whatsapp", "email"}


async def test_an_old_post_says_so_and_keeps_its_level(world: World) -> None:
    await world.watch()
    data = board()
    job = data["jobs"][0]
    job["first_published"] = START.isoformat()
    await world.fetch(Boards(groww=data))
    young = (await checks(world.settings))[str(job["id"])]

    await world.fetch(Boards(groww=data), hours=31 * 24)

    old = (await checks(world.settings))[str(job["id"])]
    assert (young.level, old.level) == ("high", "high")
    age = next(s for s in old.signals if s["rule"] == "open_long")
    assert (age["status"], age["label"]) == ("pass", "Open for 31 days")


async def test_jobs_added_by_hand_are_checked_again(world: World) -> None:
    """They are on no board, yet their age and the rules change. Each owner's are read
    signed in as that owner."""
    async with owner_session(world.settings) as db:
        for email, words in (("a@example.com", SCAM), ("b@example.com", "Build dashboards.")):
            user = User(email=email, password_hash="x", recovery_code_hash="x")
            db.add(user)
            await db.flush()
            await add_job(db, user.id, description_text=words, first_seen_at=START)

    await world.fetch(Boards(), hours=40 * 24)

    async with owner_session(world.settings) as db:
        statement = select(TrustCheck).where(TrustCheck.rules_version == rules.RULES_VERSION)
        found = (await db.scalars(statement)).all()
    assert sorted(check.level for check in found) == ["check", "risky"]
    ages = {s["label"] for check in found for s in check.signals if s["rule"] == "open_long"}
    assert ages == {"Open for 40 days"}


async def test_trust_fee_post_is_risky_and_unscored(world: World) -> None:
    """E-11 and FR-056: a Risky job is never sent to AI, and what is sent has no contacts."""
    await world.watch()
    data, scam = with_scam()
    data["jobs"][1]["content"] += "&lt;p&gt;Questions: careers@groww.example 9876501234&lt;/p&gt;"
    await world.fetch(Boards(groww=data))
    ai = FakeTransport(SPECIFIC)
    lines: list[str] = []

    await fetch_jobs(
        ready(world.settings), client=Boards(groww=data), ai_transport=ai, say=lines.append
    )

    sent = ai.everything_sent()
    judged = len(data["jobs"]) - 1
    assert len(ai.sent) == judged
    assert "registration fee" not in sent
    assert "careers@groww.example" not in sent
    assert "9876501234" not in sent
    assert f"AI description check: {judged} jobs checked, 0 waiting." in lines
    found = await checks(world.settings)
    assert found[scam].ai_signal is None
    async with owner_session(world.settings) as db:
        usage = (await db.scalars(select(AiUsage))).one()
    assert usage.requests == judged


async def test_a_vague_description_asks_for_a_closer_look_once(world: World) -> None:
    await world.watch()
    data = board()
    for job in data["jobs"]:
        job["first_published"] = START.isoformat()
    await world.fetch(Boards(groww=data))
    ai = FakeTransport(VAGUE)
    settings = ready(world.settings)

    await fetch_jobs(settings, client=Boards(groww=data), ai_transport=ai, say=lambda _line: None)
    await fetch_jobs(settings, client=Boards(groww=data), ai_transport=ai, say=lambda _line: None)

    found = await checks(world.settings)
    assert len(ai.sent) == len(data["jobs"]), "each description is judged once"
    assert {check.ai_signal["reason"] for check in found.values() if check.ai_signal} == {
        "Only general promises."
    }
    assert "high" not in {check.level for check in found.values()}
    # The words changed, so the old opinion no longer applies.
    data["jobs"][0]["content"] = "&lt;p&gt;" + "A new description of the work. " * 20 + "&lt;/p&gt;"
    await world.fetch(Boards(groww=data), hours=1)
    assert (await checks(world.settings))[str(data["jobs"][0]["id"])].ai_signal is None


async def test_when_the_ai_limit_is_used_up_the_rest_wait(world: World) -> None:
    await world.watch()
    data = board()
    await world.fetch(Boards(groww=data))
    lines: list[str] = []
    ai = FakeTransport(SPECIFIC, RateLimited(3_600))

    status = await fetch_jobs(
        ready(world.settings), client=Boards(groww=data), ai_transport=ai, say=lines.append
    )

    waiting = len(data["jobs"]) - 1
    assert status == 0, "the jobs were still fetched"
    assert lines[-1].startswith(f"AI description check: 1 jobs checked, {waiting} waiting. Stopped")


async def test_without_a_key_the_ai_check_is_skipped(world: World) -> None:
    await world.watch()
    lines: list[str] = []
    settings = world.settings.model_copy(update={"groq_api_key": None})

    await fetch_jobs(settings, client=Boards(groww=board()), say=lines.append)

    assert lines[-1] == "AI description check skipped: no Groq key in api/.env."
    assert (await checks(world.settings)).values()


async def test_a_closed_job_is_not_checked_again(world: World) -> None:
    await world.watch()
    data = board()
    await world.fetch(Boards(groww=data))
    gone = str(data["jobs"].pop(0)["id"])
    await world.fetch(Boards(groww=data), hours=1)
    await world.fetch(Boards(groww=data), hours=2)

    await world.fetch(Boards(groww=data), hours=50)

    found = await checks(world.settings)
    assert found[gone].checked_at < START + timedelta(hours=3)
