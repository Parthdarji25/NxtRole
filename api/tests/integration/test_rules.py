"""The owner's rules hide only what clearly breaks them, can be undone, and are suggested,
never applied, after similar skips (FR-063, FR-071 to FR-075, D-060)."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from app.config import Settings
from app.db.models import Rule, UserJobState
from tests.integration.auth_helpers import code_of
from tests.integration.factories import owner_session
from tests.integration.matching_world import World, world

pytestmark = pytest.mark.usefixtures("quick_hashing")


@pytest.fixture
async def me(test_settings: Settings) -> AsyncIterator[World]:
    async with world(test_settings) as made:
        yield made


async def add_rule(me: World, kind: str, value: dict[str, Any], status: str = "active") -> None:
    async with owner_session(me.settings) as db:
        db.add(Rule(user_id=me.user_id, kind=kind, value=value, origin="you", status=status))


@pytest.mark.parametrize(
    ("kind", "value", "breaking", "fine"),
    [
        (
            "min_fixed_pay",
            {"amount_inr": 1_500_000},
            {"salary_max_inr": 1_200_000},
            [{"salary_max_inr": 1_500_000}, {"salary_max_inr": None}],
        ),
        (
            "work_modes",
            {"modes": ["remote"]},
            {"remote_type": "onsite"},
            [{"remote_type": "remote"}, {"remote_type": "unknown"}],
        ),
        (
            "places",
            {"places": ["Bengaluru", "Remote (India)"]},
            {"city": "Mumbai", "location_raw": "Mumbai"},
            [
                {"city": "Bengaluru", "location_raw": "Bangalore"},
                {"city": "Mumbai", "location_raw": "Mumbai or Bangalore"},
                {"city": "Mumbai", "location_raw": "Mumbai", "remote_type": "remote"},
                {"city": None, "location_raw": "India"},
            ],
        ),
        (
            "experience",
            {"min": 3, "max": 5},
            {"experience_min": 8},
            [
                {"experience_min": 5, "experience_max": 7},
                {"experience_min": None},
                {"experience_min": 1, "experience_max": 3},
            ],
        ),
        (
            "experience",
            {"min": 3, "max": None},
            {"experience_min": 0, "experience_max": 1},
            [{"experience_min": 12}],
        ),
        (
            "notice_period",
            {"days": 60},
            {"notice_requirement": "Immediate joiners only"},
            [{"notice_requirement": "Immediate joiners preferred"}, {"notice_requirement": None}],
        ),
        (
            "notice_period",
            {"days": 60},
            {"notice_requirement": "Notice period: 30 days"},
            [{"notice_requirement": "Notice period: 90 days"}],
        ),
        (
            "notice_period",
            {"days": 15},
            {"notice_requirement": "Notice period: 7 days"},
            [{"notice_requirement": "Immediate joiners only"}],
        ),
        (
            "exclude_title_word",
            {"word": "intern"},
            {"title": "Marketing Intern"},
            [{"title": "Internal Audit Manager"}],
        ),
        (
            "exclude_title_word",
            {"word": "C++"},
            {"title": "C++ Developer"},
            [{"title": "C Developer"}],
        ),
        (
            "exclude_city",
            {"city": "Delhi"},
            {"city": "Delhi", "location_raw": "New Delhi"},
            [{"city": "Pune"}, {"city": "Delhi", "remote_type": "remote"}],
        ),
        (
            "exclude_immediate_joiners",
            {},
            {"notice_requirement": "Immediate joiners only"},
            [{"notice_requirement": "Immediate joiners preferred"}],
        ),
        (
            "exclude_company_type",
            {"types": ["IT services"]},
            None,
            [{}],
        ),
    ],
)
async def test_a_rule_hides_only_what_clearly_breaks_it(
    me: World,
    kind: str,
    value: dict[str, Any],
    breaking: dict[str, Any] | None,
    fine: list[dict[str, Any]],
) -> None:
    for number, values in enumerate(fine):
        await me.job(**({"title": f"Fine {number}"} | values))
    if breaking is not None:
        await me.job(**({"title": "Breaks"} | breaking))
    await add_rule(me, kind, value)

    found = await me.get("/api/jobs")

    assert len(found["items"]) == len(fine)
    assert found["hidden"]["by_rules"] == (breaking is not None)
    if breaking is not None:
        assert breaking.get("title", "Breaks") not in [job["title"] for job in found["items"]]


async def test_a_suggested_rule_hides_nothing(me: World) -> None:
    await me.job("Intern")
    await add_rule(me, "exclude_title_word", {"word": "intern"}, status="suggested")

    assert await me.listed() == ["Intern"]


async def test_saved_and_hand_added_jobs_are_never_hidden_by_a_rule(me: World) -> None:
    saved = await me.job("Saved Intern")
    await me.job("Added Intern", added_by=me.user_id)
    await me.call("PUT", f"/api/jobs/{saved}/state", {"saved": True})
    await add_rule(me, "exclude_title_word", {"word": "intern"})

    assert sorted(await me.listed()) == ["Added Intern", "Saved Intern"]


async def test_a_hidden_job_says_which_rule_hid_it(me: World) -> None:
    job = await me.job("Intern")
    await add_rule(me, "exclude_title_word", {"word": "intern"})

    detail = await me.get(f"/api/jobs/{job}")

    assert [rule["text"] for rule in detail["hidden_by_rules"]] == [
        "Hide job titles with the word “intern”"
    ]


async def test_adding_changing_and_removing_a_rule_can_be_undone(me: World) -> None:
    await me.job("Marketing Intern")

    added = await me.call(
        "POST", "/api/rules", {"kind": "exclude_title_word", "value": {"word": "intern"}}
    )
    rule = added.json()["rule"]
    again = await me.call(
        "POST", "/api/rules", {"kind": "exclude_title_word", "value": {"word": "intern"}}
    )
    hidden = await me.listed()
    changed = await me.call(
        "PATCH",
        f"/api/rules/{rule['id']}",
        {"value": {"word": "manager"}, "version": rule["version"]},
    )
    shown = await me.listed()
    removed = await me.call("DELETE", f"/api/rules/{rule['id']}")
    gone = (await me.get("/api/rules"))["items"]
    back = await me.call("POST", f"/api/events/{removed.json()['event_id']}/undo")

    assert added.status_code == 201
    assert (rule["hid_count"], rule["editable"], rule["origin"]) == (1, True, "you")
    assert again.json()["event_id"] is None
    assert hidden == []
    assert changed.status_code == 200
    assert shown == ["Marketing Intern"]
    assert gone == []
    assert back.status_code == 200, back.text
    [restored] = (await me.get("/api/rules"))["items"]
    assert restored["text"] == "Hide job titles with the word “manager”"


async def test_a_stale_version_and_a_broken_value_are_refused(me: World) -> None:
    added = await me.call("POST", "/api/rules", {"kind": "exclude_city", "value": {"city": "Pune"}})
    rule = added.json()["rule"]

    stale = await me.call(
        "PATCH", f"/api/rules/{rule['id']}", {"value": {"city": "Goa"}, "version": 99}
    )
    broken = await me.call("POST", "/api/rules", {"kind": "exclude_city", "value": {}})
    unknown = await me.call(
        "POST",
        "/api/rules",
        {
            "kind": "exclude_companies",
            "value": {"companies": [{"id": "00000000-0000-0000-0000-000000000000", "name": "X"}]},
        },
    )

    assert code_of(stale) == "conflict"
    assert code_of(broken) == code_of(unknown) == "validation_error"


async def test_rules_from_the_search_settings_are_changed_there(me: World) -> None:
    await add_rule(me, "min_fixed_pay", {"amount_inr": 100})
    [rule] = (await me.get("/api/rules"))["items"]

    removed = await me.call("DELETE", f"/api/rules/{rule['id']}")

    assert (rule["editable"], removed.status_code) == (False, 409)
    assert code_of(removed) == "change_in_search"


async def skip(me: World, job: object, reason: str = "role_level") -> None:
    response = await me.call(
        "PUT", f"/api/jobs/{job}/state", {"skipped": True, "skip_reason": reason}
    )
    assert response.status_code == 200, response.text


async def suggestions(me: World) -> list[dict[str, Any]]:
    items = (await me.get("/api/rules"))["items"]
    return [rule for rule in items if rule["status"] == "suggested"]


async def test_three_similar_skips_suggest_a_rule_that_waits(me: World) -> None:
    jobs = [await me.job(f"Senior Engineer {n}") for n in range(3)]
    other = await me.job("Senior Designer")
    await skip(me, jobs[0])
    await skip(me, jobs[1])
    assert await suggestions(me) == []

    await skip(me, jobs[2])
    [suggested] = await suggestions(me)

    assert suggested["text"] == "Hide job titles with the word “senior”"
    assert (suggested["origin"], suggested["reason"]) == ("learned", "role_level")
    assert sorted(job["title"] for job in suggested["jobs"]) == [
        "Senior Engineer 0",
        "Senior Engineer 1",
        "Senior Engineer 2",
    ]
    assert suggested["hid_count"] == 1
    # Nothing is hidden until the owner confirms.
    assert await me.listed() == ["Senior Designer"]

    confirmed = await me.call(
        "PATCH",
        f"/api/rules/{suggested['id']}",
        {"status": "active", "version": suggested["version"]},
    )
    after = await me.listed()
    undone = await me.call("POST", f"/api/events/{confirmed.json()['event_id']}/undo")

    assert after == []
    assert undone.status_code == 200
    assert [rule["id"] for rule in await suggestions(me)] == [suggested["id"]]
    assert other


async def test_rule_dismissal_30_days(me: World) -> None:
    """E-39."""
    jobs = [await me.job(f"Senior Engineer {n}") for n in range(5)]
    for job in jobs[:3]:
        await skip(me, job)
    [suggested] = await suggestions(me)

    await me.call(
        "PATCH",
        f"/api/rules/{suggested['id']}",
        {"status": "dismissed", "version": suggested["version"]},
    )
    await skip(me, jobs[3])
    assert (await me.get("/api/rules"))["items"] == []

    async with owner_session(me.settings) as db:
        await db.execute(
            update(Rule).values(dismissed_until=datetime.now(UTC) - timedelta(minutes=1))
        )
    await skip(me, jobs[4])

    assert len(await suggestions(me)) == 1


async def test_old_skips_do_not_count(me: World) -> None:
    jobs = [await me.job(f"Senior Engineer {n}") for n in range(3)]
    await skip(me, jobs[0])
    await skip(me, jobs[1])
    async with owner_session(me.settings) as db:
        await db.execute(
            update(UserJobState).values(updated_at=datetime.now(UTC) - timedelta(days=31))
        )

    await skip(me, jobs[2])

    assert await suggestions(me) == []


@pytest.mark.parametrize(
    ("reason", "values", "text"),
    [
        ("location", {"city": "Delhi"}, "Hide jobs in Delhi"),
        (
            "pay",
            {"salary_max_inr": 900_000},
            "Fixed pay of ₹9.5 lakh a year or more",
        ),
        ("company_type", {}, "Hide jobs from Acme Labs"),
        (
            "notice_period",
            {"notice_requirement": "Immediate joiners only"},
            "Skip “immediate joiners only” jobs",
        ),
    ],
)
async def test_each_reason_suggests_something_concrete(
    me: World, reason: str, values: dict[str, Any], text: str
) -> None:
    for number in range(3):
        await skip(me, await me.job(f"Role {number}", **values), reason)

    assert [rule["text"] for rule in await suggestions(me)] == [text]


async def test_skips_with_nothing_in_common_suggest_nothing(me: World) -> None:
    for city in ("Pune", "Delhi", "Chennai"):
        await skip(me, await me.job(city=city), "location")
    for _ in range(3):
        await skip(me, await me.job("Role"), "other")

    async with owner_session(me.settings) as db:
        assert (await db.scalars(select(Rule))).all() == []
