"""Today, "Not today", "I applied", alert settings, devices and the agent log (FR-076 to
FR-095)."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from app.brief import build
from app.config import Settings
from app.db.models import PushSubscription
from app.db.session import set_current_user
from app.matching.models import JobScore
from app.worker import runs
from tests.integration.auth_helpers import COOKIE, CSRF, code_of
from tests.integration.factories import owner_session
from tests.integration.matching_world import World, world

pytestmark = pytest.mark.usefixtures("quick_hashing")

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"
KEYS = {"p256dh": "B" * 40, "auth": "a" * 22}


@pytest.fixture
async def me(test_settings: Settings) -> AsyncIterator[World]:
    async with world(test_settings) as made:
        yield made


async def scored(me: World, title: str, score: int, **job: Any) -> str:
    job_id = await me.job(title, **job)
    await me.profile() if not (await me.get("/api/brief/today"))["has_profile"] else None
    async with owner_session(me.settings) as db:
        from app.db.models import ProfileVersion

        version = (
            await db.scalars(select(ProfileVersion).where(ProfileVersion.user_id == me.user_id))
        ).first()
        assert version is not None
        db.add(
            JobScore(
                user_id=me.user_id,
                job_id=job_id,
                profile_version_id=version.id,
                prompt_version="job_score@v1",
                input_hash="x",
                score=score,
                reasons=[{"kind": "good", "point": "React is their stack", "quote": "React"}],
                scored_at=datetime.now(UTC),
            )
        )
    return str(job_id)


async def make_brief(me: World) -> None:
    async with me.sessions.begin() as db:
        await set_current_user(db, me.user_id)
        await build.build(db, me.user_id)


async def titles(me: World) -> list[str]:
    return [job["title"] for job in (await me.get("/api/brief/today"))["matches"]]


async def test_before_the_first_run_today_says_what_is_missing(me: World) -> None:
    today = await me.get("/api/brief/today")

    assert (today["day"], today["matches"], today["has_profile"], today["watches"]) == (
        None,
        [],
        False,
        1,
    )


async def test_the_brief_holds_strong_open_trusted_matches_best_first(me: World) -> None:
    await scored(me, "Strong", 91)
    await scored(me, "Good", 75)
    await scored(me, "Weak", 60)
    await scored(me, "Risky", 95, level="risky")
    await scored(me, "Old", 90, first_seen_at=datetime.now(UTC) - timedelta(days=8))
    await make_brief(me)

    today = await me.get("/api/brief/today")

    assert [m["title"] for m in today["matches"]] == ["Strong", "Good"]
    assert today["matches"][0]["reason"] == "React is their stack"
    assert (today["stats"]["strong"], today["stale"]) == (2, False)
    # Only what appeared in the last hour is "fresh".
    assert [m["title"] for m in today["fresh"]] == ["Strong", "Good"]


async def test_not_today_leaves_the_brief_and_can_be_undone(me: World) -> None:
    strong = await scored(me, "Strong", 91)
    await scored(me, "Good", 75)
    await make_brief(me)

    gone = await me.call(
        "POST", "/api/brief/today/dismiss", {"job_id": strong, "reason": "location"}
    )
    after = await me.get("/api/brief/today")
    await make_brief(me)
    rebuilt = await titles(me)
    undone = await me.call("POST", f"/api/events/{gone.json()['event_id']}/undo")

    assert (after["dismissed"], [m["title"] for m in after["matches"]]) == (1, ["Good"])
    # Making the brief again keeps what was set aside.
    assert rebuilt == ["Good"]
    assert undone.status_code == 200, undone.text
    assert await titles(me) == ["Strong", "Good"]


async def test_a_job_not_in_the_brief_cannot_be_set_aside(me: World) -> None:
    other = await me.job("Elsewhere")
    await make_brief(me)

    response = await me.call("POST", "/api/brief/today/dismiss", {"job_id": str(other)})

    assert response.status_code == 404


async def test_i_applied_takes_the_job_out_of_the_brief_and_can_be_undone(me: World) -> None:
    job = await scored(me, "Strong", 91)
    await make_brief(me)

    done = await me.call("POST", f"/api/jobs/{job}/applied")
    again = await me.call("POST", f"/api/jobs/{job}/applied")
    detail = await me.get(f"/api/jobs/{job}")
    after = await titles(me)
    await me.call("POST", f"/api/events/{done.json()['event_id']}/undo")

    assert done.json()["event_id"] and again.json()["event_id"] is None
    assert detail["applied_at"] is not None
    assert after == []
    assert (await me.get(f"/api/jobs/{job}"))["applied_at"] is None
    assert await titles(me) == ["Strong"]


async def test_an_earlier_day_can_be_read_again(me: World) -> None:
    await scored(me, "Strong", 91)
    async with me.sessions.begin() as db:
        await set_current_user(db, me.user_id)
        await build.build(db, me.user_id, datetime.now(UTC) - timedelta(days=2))
    day = build.today(datetime.now(UTC) - timedelta(days=2)).isoformat()

    today = await me.get("/api/brief/today")
    earlier = await me.get(f"/api/brief/{day}")
    missing = await me.call("GET", "/api/brief/2000-01-01")

    assert (today["stale"], today["day"]) == (True, day)
    assert [m["title"] for m in earlier["matches"]] == ["Strong"]
    assert missing.status_code == 404


async def devices(me: World) -> list[str]:
    async with owner_session(me.settings) as db:
        return list((await db.scalars(select(PushSubscription.endpoint))).all())


async def test_a_device_subscribes_once_and_signing_out_removes_it(me: World) -> None:
    body = {"endpoint": ENDPOINT, "keys": KEYS, "expirationTime": None}

    first = await me.call("POST", "/api/push/subscribe", body)
    second = await me.call("POST", "/api/push/subscribe", body)
    shown = await me.get("/api/settings/alerts")

    assert (first.status_code, second.status_code, shown["devices"]) == (204, 204, 1)
    assert (shown["set_up"], (await me.get("/api/push/key"))["public_key"]) == (False, None)
    out = await me.call(
        "POST",
        "/api/auth/logout",
        headers=CSRF | {"Cookie": f"{COOKIE}={me.device.refresh_token}"},
    )
    assert out.status_code == 204, out.text
    assert await devices(me) == []


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/x",
        "https://127.0.0.1/x",
        "https://example.com/push",
        "https://fcm.googleapis.com.evil.example/x",
        "https://user@fcm.googleapis.com/x",
        "https://fcm.googleapis.com:8443/x",
    ],
)
async def test_only_browser_push_services_are_accepted(me: World, endpoint: str) -> None:
    response = await me.call("POST", "/api/push/subscribe", {"endpoint": endpoint, "keys": KEYS})

    assert (response.status_code, code_of(response)) == (422, "validation_error")
    assert await devices(me) == []


async def test_a_device_can_be_removed(me: World) -> None:
    await me.call("POST", "/api/push/subscribe", {"endpoint": ENDPOINT, "keys": KEYS})

    removed = await me.call("DELETE", "/api/push/subscribe", {"endpoint": ENDPOINT})

    assert removed.status_code == 204
    assert await devices(me) == []


async def test_alert_choices_are_saved_with_undo_and_checked(me: World) -> None:
    before = await me.get("/api/settings/alerts")
    wanted = {k: v for k, v in before.items() if k not in ("devices", "set_up")}

    saved = await me.call(
        "PUT", "/api/settings/alerts", wanted | {"quiet_start": "23:00", "max_per_day": 3}
    )
    stale = await me.call("PUT", "/api/settings/alerts", wanted | {"brief": False})
    bad = await me.call("PUT", "/api/settings/alerts", wanted | {"quiet_start": "25:00"})
    undone = await me.call("POST", f"/api/events/{saved.json()['event_id']}/undo")

    assert (before["quiet_start"], before["quiet_end"], before["max_per_day"]) == (
        "22:00",
        "07:00",
        5,
    )
    assert saved.json()["alerts"]["quiet_start"] == "23:00"
    assert code_of(stale) == "conflict"
    assert bad.status_code == 422
    assert undone.status_code == 200
    assert (await me.get("/api/settings/alerts"))["quiet_start"] == "22:00"


async def test_the_agent_log_shows_the_owners_runs(me: World) -> None:
    async with me.sessions.begin() as db:
        await set_current_user(db, me.user_id)
        run = await runs.start(db, me.user_id, "radar", datetime.now(UTC))
        await runs.finish(db, me.user_id, run, {"new_jobs": 2})

    shown = await me.get("/api/runs")
    one = await me.get(f"/api/runs/{run}")
    unknown = await me.call("GET", "/api/runs/00000000-0000-0000-0000-000000000000")
    ai = await me.get("/api/settings/ai-status")

    assert [(r["kind"], r["status"]) for r in shown["items"]] == [("radar", "done")]
    assert one["counts"] == {"new_jobs": 2}
    assert shown["next"]["kind"] in ("morning", "radar")
    assert unknown.status_code == 404
    assert (ai["status"], ai["waiting"]) == ("not_set_up", 0)
