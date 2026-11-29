"""Progress, the weekly coach, the interview log, what to learn and the morning reminders
(FR-090, FR-120 to FR-127). The AI is a stand-in. E-38."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select

from app.ai.budget import Budget
from app.ai.gateway import Gateway
from app.ai.transport import RateLimited
from app.ai.usage import UsageLog
from app.config import Settings
from app.core.redis import create_redis
from app.db.models import InterviewQuestion, JobScore, Notification, ProfileVersion
from app.worker import reminders
from tests.ai_helpers import FakeTransport
from tests.integration.factories import owner_session
from tests.integration.pipeline_helpers import (
    Pipeline,
    in_days,
    pipeline,
    with_ai,
)

ANSWERS = {
    "answers": [
        {
            "number": n,
            "topic": topic,
            "better": f"Explain it with [Your example]. Point {n}.",
            "improve": "Name one trade-off.",
        }
        for n, topic in ((1, "Event loop"), (2, "Event loop"), (3, "Conflict at work"))
    ]
}
LOG = {
    "company": "Acme Labs",
    "role": "Frontend Developer",
    "held_on": "2026-11-20",
    "round": "Technical",
    "questions": ["What is the event loop?", "What is a microtask?", "A conflict you solved?"],
}


@pytest.fixture
def ai() -> FakeTransport:
    return FakeTransport(ANSWERS)


@pytest.fixture
async def flow(test_settings: Settings, ai: FakeTransport) -> AsyncIterator[Pipeline]:
    async with pipeline(with_ai(test_settings), ai) as made:
        await made.me.profile()
        yield made


async def test_the_coach_with_no_applications_says_what_to_do(flow: Pipeline) -> None:
    coach = await flow.me.get("/api/progress/coach")
    overview = await flow.me.get("/api/progress/overview")

    assert coach["headline"] == "No applications yet."
    assert coach["since"] is None
    assert [row["percent"] for row in coach["sections"][0]["rows"]] == [None, None]
    assert overview["funnel"] == {"applied": 0, "replied": 0, "interviews": 0, "offers": 0}
    await flow.do("PUT", "/api/progress/coach/plan", status=422)
    await flow.do("GET", "/api/progress/overview?days=45", status=422)


async def test_coach_too_few_group(flow: Pipeline) -> None:
    """E-38: four applications, no percentage."""
    for number in range(4):
        await flow.applied(f"Role {number}")

    coach = await flow.me.get("/api/progress/coach")

    assert coach["applications"] == 4
    assert coach["headline"] == "4 sent so far: too few to see a pattern."
    for section in coach["sections"]:
        assert all(row["percent"] is None for row in section["rows"])
    assert coach["week"]["applied"] == 4


async def test_the_overview_counts_the_period_and_lists_what_is_cold(flow: Pipeline) -> None:
    replied = await flow.applied("Role A")
    await flow.add_round(replied)
    quiet = await flow.applied("Role B", company="Quiet Co")
    await flow.sent_days_ago(quiet, 16)
    old = await flow.applied("Role C", company="Old Co")
    await flow.sent_days_ago(old, 45)

    month = await flow.me.get("/api/progress/overview", days=30)
    quarter = await flow.me.get("/api/progress/overview", days=90)

    assert month["funnel"] == {"applied": 2, "replied": 1, "interviews": 1, "offers": 0}
    assert quarter["funnel"]["applied"] == 3
    assert [(c["company"], c["action"]) for c in month["cold"]] == [
        ("Old Co", "close"),
        ("Quiet Co", "follow_up"),
    ]


async def test_add_to_next_week_makes_one_task_and_can_be_taken_back(flow: Pipeline) -> None:
    await flow.applied()

    first = await flow.do("PUT", "/api/progress/coach/plan")
    second = await flow.do("PUT", "/api/progress/coach/plan")

    assert second["task_id"] == first["task_id"]
    assert second["event_id"] is None
    assert (await flow.me.get("/api/progress/coach"))["planned"] is True
    await flow.do("POST", f"/api/events/{first['event_id']}/undo")
    assert (await flow.me.get("/api/progress/coach"))["planned"] is False


async def test_ai_words_with_made_up_numbers_are_not_shown(
    flow: Pipeline, ai: FakeTransport
) -> None:
    for number in range(5):
        await flow.applied(f"Role {number}")
    ai.steps = [{"summary": "You will get 90% replies.", "change": "Apply more."}]
    plain = (await flow.me.get("/api/progress/coach"))["summary"]

    invented = await flow.do("POST", "/api/progress/coach/words")
    ai.steps = [{"summary": "None of your 5 got a reply yet.", "change": "Follow up."}]
    worded = await flow.do("POST", "/api/progress/coach/words")

    assert invented["summary"] == plain
    assert worded["summary"] == "None of your 5 got a reply yet."
    assert "Meera" not in ai.everything_sent()


async def test_three_questions_get_three_suggestions_that_change_nothing_until_kept(
    flow: Pipeline, ai: FakeTransport
) -> None:
    made = await flow.do("POST", "/api/interview-logs", LOG, 201)
    drafted = await flow.do("POST", f"/api/interview-logs/{made['log_id']}/drafts")
    again = await flow.do("POST", f"/api/interview-logs/{made['log_id']}/drafts")

    assert (drafted["drafts"], again["drafts"]) == (3, 0)
    assert len(ai.sent) == 1
    logs = await flow.me.get("/api/interview-logs")
    [entry] = logs["logs"]
    assert [q["better"] for q in entry["questions"]] == ["", "", ""]
    assert all(q["suggestion"] for q in entry["questions"])
    assert logs["patterns"][0] == {
        "topic": "Event loop",
        "why": "Asked 2 times; still to improve.",
    }
    first = entry["questions"][0]
    assert first["resources"][0]["source"] == "javascript.info"
    assert (await flow.me.get("/api/brief/today"))["needs"][0]["kind"] == "suggestion"

    # Writing what you said does not make the suggestion stale.
    await flow.do(
        "PATCH",
        f"/api/interview-questions/{first['id']}",
        {"answer": "It runs tasks.", "version": 1},
    )
    approved = await flow.do("POST", f"/api/proposals/{first['suggestion']['proposal_id']}/approve")
    [entry] = (await flow.me.get("/api/interview-logs"))["logs"]
    kept = entry["questions"][0]
    assert kept["better"].startswith("Explain it with [Your example].")
    assert (kept["answer"], kept["suggestion"]) == ("It runs tasks.", None)

    await flow.do("POST", f"/api/events/{approved['event_id']}/undo")
    [entry] = (await flow.me.get("/api/interview-logs"))["logs"]
    assert entry["questions"][0]["better"] == ""

    second = entry["questions"][1]["suggestion"]["proposal_id"]
    await flow.do("POST", f"/api/proposals/{second}/reject")
    [entry] = (await flow.me.get("/api/interview-logs"))["logs"]
    assert entry["questions"][1]["suggestion"] is None


async def test_without_the_ai_the_log_is_still_saved(flow: Pipeline, ai: FakeTransport) -> None:
    ai.steps = [RateLimited(3600)]
    made = await flow.do("POST", "/api/interview-logs", LOG, 201)

    drafted = await flow.do("POST", f"/api/interview-logs/{made['log_id']}/drafts")

    assert drafted["drafts"] == 0
    assert "Nothing is lost" in drafted["problem"]
    [entry] = (await flow.me.get("/api/interview-logs"))["logs"]
    assert len(entry["questions"]) == 3


async def test_a_log_can_be_changed_deleted_and_brought_back(flow: Pipeline) -> None:
    made = await flow.do("POST", "/api/interview-logs", LOG, 201)
    path = f"/api/interview-logs/{made['log_id']}"
    await flow.do("PATCH", path, {"outcome": "cleared", "version": 1})

    deleted = await flow.do("DELETE", f"{path}?version=2")
    assert (await flow.me.get("/api/interview-logs"))["logs"] == []
    await flow.do("POST", f"/api/events/{deleted['event_id']}/undo")

    [entry] = (await flow.me.get("/api/interview-logs"))["logs"]
    assert (entry["outcome"], len(entry["questions"])) == ("cleared", 3)
    # Undoing the creation takes the log away again; the questions are kept with it.
    await flow.do("POST", f"/api/events/{made['event_id']}/undo")
    assert (await flow.me.get("/api/interview-logs"))["logs"] == []
    async with owner_session(flow.me.settings) as db:
        assert len((await db.scalars(select(InterviewQuestion))).all()) == 3


@pytest.mark.parametrize(
    "wrong",
    [
        {"questions": []},
        {"company": " "},
        {"held_on": "2099-01-01"},
        {"outcome": "great"},
        {"questions": [""]},
    ],
)
async def test_a_log_needs_a_company_a_past_date_and_a_question(
    flow: Pipeline, wrong: dict[str, Any]
) -> None:
    refused = await flow.do("POST", "/api/interview-logs", LOG | wrong, 422)

    assert refused["detail"]["code"] == "validation_error"


async def test_what_to_learn_counts_the_gaps_of_jobs_that_fit(flow: Pipeline) -> None:
    jobs = [
        await flow.me.job(
            salary_min_inr=1_000_000 + n * 100_000, salary_max_inr=1_200_000 + n * 100_000
        )
        for n in range(5)
    ]
    async with owner_session(flow.me.settings) as db:
        version = await db.scalar(
            select(ProfileVersion.id).where(ProfileVersion.user_id == flow.me.user_id)
        )
        for number, job_id in enumerate(jobs):
            db.add(
                JobScore(
                    user_id=flow.me.user_id,
                    job_id=job_id,
                    profile_version_id=version,
                    prompt_version="test",
                    input_hash="test",
                    score=80 if number < 4 else 20,
                    missing_skills=["GraphQL", "Docker"] if number < 2 else ["GraphQL"],
                )
            )

    learn = await flow.me.get("/api/progress/learn")

    assert learn["matches"] == 4
    assert [(s["name"], s["jobs"], s["percent"]) for s in learn["skills"]] == [
        ("GraphQL", 4, 100),
        ("Docker", 2, 50),
    ]
    assert learn["market"]["postings"] == 5
    assert learn["market"]["median"] == 1_300_000

    planned = await flow.do("PUT", "/api/progress/learn", {"skill": "GraphQL", "planned": True})
    learn = await flow.me.get("/api/progress/learn")
    assert learn["skills"][0]["task_id"] == planned["task_id"]
    await flow.do("PUT", f"/api/tasks/{planned['task_id']}", {"done": True, "version": 1})
    week = (await flow.me.get("/api/brief/today"))["week"]
    items = [item for day in week for item in day["items"]]
    assert [(item["kind"], item["text"]) for item in items] == [("done", "Learn GraphQL")]


async def test_the_morning_work_drafts_follow_ups_and_reminds_once(
    flow: Pipeline, ai: FakeTransport
) -> None:
    quiet = await flow.applied(company="Quiet Co")
    await flow.sent_days_ago(quiet, 7)
    interview = await flow.applied(company="Interview Co")
    await flow.add_round(interview, days=1, time="11:00 AM")
    await flow.to_offer("Offer Co", reply_by=in_days(2))
    ai.steps = [{"subject": "Following up", "body": "Hi [Recipient], any news? [Your name]"}]
    settings = with_ai(flow.me.settings)
    redis = create_redis(settings.redis_url.get_secret_value())
    gateway = Gateway(
        ai,
        Budget(redis, settings),
        settings,
        UsageLog(flow.me.sessions, flow.me.user_id),
    )
    now = datetime.now(UTC)

    first = await reminders.run(flow.me.sessions, gateway, flow.me.user_id, now)
    second = await reminders.run(flow.me.sessions, gateway, flow.me.user_id, now)
    await redis.aclose()

    assert (first.drafts, second.drafts) == (1, 0)
    assert second.queued == 0
    async with owner_session(flow.me.settings) as db:
        kinds = sorted(n.kind for n in (await db.scalars(select(Notification))).all())
    assert kinds == ["follow_up", "interview", "offer"]
