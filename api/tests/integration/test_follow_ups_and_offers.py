"""Follow-ups (FR-108 to FR-113) and offers (FR-114 to FR-119). The AI is a stand-in.

E-06, E-40, E-41.
"""

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import select

from app.ai.transport import RateLimited
from app.config import Settings
from app.core.redis import create_redis
from app.db.models import FollowUpDraft, OfferLetter
from tests.ai_helpers import FakeTransport
from tests.integration.factories import owner_session
from tests.integration.pipeline_helpers import Pipeline, in_days, pipeline, with_ai

DRAFT = {
    "subject": "Following up on my application",
    "body": "Hi [Recipient],\n\nI applied for the role and wanted to ask if there is news.\n\n"
    "Thanks,\n[Your name]",
}
NOTICE = "Notice period: 90 days. Buyout is at the company's discretion."
LETTER = (
    "Dear Meera Iyer,\nWe are pleased to offer you the role.\n"
    f"{NOTICE}\n"
    "The joining bonus is recoverable in full if you resign within 12 months of joining.\n"
    "Your PAN ABCDE1234F and email meera.iyer@example.com are on file. "
    "Please reply to accept this offer."
)
CLAUSES = {
    "clauses": [
        {"name": "Notice period", "quote": NOTICE, "plain": "Ask for 60 days.", "ask_hr": True},
        {
            "name": "Non-compete",
            "quote": "You may not join a competitor for a year.",
            "plain": "Invented.",
            "ask_hr": True,
        },
    ],
    "questions": ["Can the notice period be shorter?"],
}


@pytest.fixture
def ai() -> FakeTransport:
    return FakeTransport(DRAFT)


@pytest.fixture
async def flow(test_settings: Settings, ai: FakeTransport) -> AsyncIterator[Pipeline]:
    async with pipeline(with_ai(test_settings), ai) as made:
        await made.me.profile()
        yield made


async def rows(flow: Pipeline) -> dict[str, Any]:
    return await flow.me.get("/api/follow-ups")


async def test_a_follow_up_is_due_on_day_7_and_can_be_marked_sent(
    flow: Pipeline, ai: FakeTransport
) -> None:
    application_id = await flow.applied()
    [row] = (await rows(flow))["rows"]
    assert (row["step"], row["due"]) == ("waiting", False)

    await flow.sent_days_ago(application_id, 7)
    listed = await rows(flow)
    [row] = listed["rows"]
    assert (row["step"], row["due"], row["draft"]) == ("nudge_1", True, None)
    assert listed["counts"] == {"waiting": 1, "due": 1, "ghosted": 0, "replies_this_week": 0}

    draft = await flow.do("POST", f"/api/follow-ups/{application_id}/draft")
    again = await flow.do("POST", f"/api/follow-ups/{application_id}/draft")
    assert draft == again == {"subject": DRAFT["subject"], "body": DRAFT["body"]}
    assert len(ai.sent) == 1
    sent = ai.everything_sent()
    assert "Frontend Developer" in sent
    assert "Meera" not in sent

    marked = await flow.do(
        "POST", f"/api/follow-ups/{application_id}/sent", {"version": row["version"]}
    )
    [row] = (await rows(flow))["rows"]
    assert (row["step"], row["next_on"]) == ("sent", in_days(7))
    history = [line["text"] for line in (await flow.detail(application_id))["history"]]
    assert history[0] == "First follow-up marked as sent"

    await flow.do("POST", f"/api/events/{marked['event_id']}/undo")
    assert (await rows(flow))["rows"][0]["step"] == "nudge_1"


async def test_snooze_waits_three_days_and_a_reply_stops_the_reminders(flow: Pipeline) -> None:
    application_id = await flow.applied()
    await flow.sent_days_ago(application_id, 8)
    path = f"/api/follow-ups/{application_id}"

    await flow.do("POST", f"{path}/snooze", {"version": 1})
    [row] = (await rows(flow))["rows"]
    assert (row["step"], row["next_on"]) == ("snoozed", in_days(3))

    await flow.do("POST", f"{path}/replied", {"version": 2})
    listed = await rows(flow)
    assert listed["rows"] == []
    assert listed["counts"]["replies_this_week"] == 1
    refused = await flow.do("POST", f"{path}/sent", {"version": 3}, 422)
    assert "No follow-up is due" in refused["detail"]["message"]


async def test_day_21_is_likely_ghosted_and_can_be_closed(flow: Pipeline) -> None:
    application_id = await flow.applied()
    await flow.sent_days_ago(application_id, 21)

    listed = await rows(flow)
    [row] = listed["rows"]
    assert (row["step"], row["due"]) == ("ghosted", False)
    assert listed["counts"]["ghosted"] == 1
    await flow.do("POST", f"/api/follow-ups/{application_id}/draft", status=422)

    await flow.do("POST", f"/api/follow-ups/{application_id}/close", {"version": 1})
    card = await flow.card(application_id)
    assert (card["stage"], card["closed_reason"], card["replied_at"]) == (
        "closed",
        "ghosted",
        None,
    )


async def test_without_the_ai_the_draft_waits(flow: Pipeline, ai: FakeTransport) -> None:
    ai.steps = [RateLimited(3600)]
    application_id = await flow.applied()
    await flow.sent_days_ago(application_id, 7)

    refused = await flow.do("POST", f"/api/follow-ups/{application_id}/draft", status=503)

    assert refused["detail"]["code"] == "ai_limits_reached"
    async with owner_session(flow.me.settings) as db:
        assert (await db.scalars(select(FollowUpDraft))).all() == []


async def test_offer_check_shows_the_parts_and_the_pay_in_hand(flow: Pipeline) -> None:
    application_id = await flow.to_offer(
        "Offer Co", variable=200_000, joining_bonus=100_000, joining_date="2026-12-01"
    )

    page = await flow.me.get(f"/api/offers/{application_id}")

    assert (page["total"], page["certain"]) == (2_200_000, 2_000_000)
    assert [part["name"] for part in page["parts"]] == [
        "Fixed pay",
        "Variable pay",
        "Joining bonus",
    ]
    assert page["estimate"]["financial_year"] == "2026-27"
    assert page["estimate"]["monthly"] == {
        "gross": 158_333,
        "income_tax": 14_300,
        "provident_fund": 9_500,
        "professional_tax": 208,
        "in_hand": 134_325,
    }
    capped = await flow.me.get(f"/api/offers/{application_id}", pf_capped=True)
    assert capped["estimate"]["monthly"]["in_hand"] == 142_025
    assert page["days_left"] == 10
    assert page["letter"] is None


async def test_offer_estimate_cases(flow: Pipeline) -> None:
    """E-40: no variable pay; a year with no tax table; a reply-by date that passed."""
    application_id = await flow.to_offer(
        "Offer Co", joining_date="2027-05-03", reply_by=in_days(-2)
    )

    page = await flow.me.get(f"/api/offers/{application_id}")

    assert [part["name"] for part in page["parts"]] == ["Fixed pay"]
    assert page["estimate"]["monthly"] is None
    assert "2027-28" in page["estimate"]["problem"]
    assert page["days_left"] == -2
    [card] = (await flow.me.get("/api/applications"))["cards"]
    assert card["next"].endswith("has passed")
    await flow.do("GET", f"/api/offers/{application_id}?professional_tax=9000", status=422)


async def test_two_offers_are_compared_in_code(flow: Pipeline) -> None:
    first = await flow.to_offer("Alpha Co", joining_bonus=100_000, reply_by=in_days(9))
    await flow.do("GET", "/api/offers/compare", status=422)
    await flow.to_offer("Beta Co", fixed=2_100_000, reply_by=in_days(4))

    compared = await flow.me.get("/api/offers/compare")

    names = [offer["company"] for offer in compared["offers"]]
    assert names == ["Beta Co", "Alpha Co"]
    table = {row["label"]: row for row in compared["rows"]}
    assert table["Year one total"]["values"] == ["₹21 L", "₹20 L"]
    assert table["Year one total"]["best"] == 0
    assert table["Variable"]["best"] is None
    assert table["Clauses to ask about"]["values"] == ["Letter not read"] * 2
    assert compared["note"].startswith("Beta Co pays ₹1 L more in year one.")
    others = (await flow.me.get(f"/api/offers/{first}"))["others"]
    assert [each["company"] for each in others] == ["Beta Co"]


async def test_offer_letter_redaction(flow: Pipeline, ai: FakeTransport) -> None:
    """E-41: nothing personal is stored or sent; only clauses in the letter are kept."""
    ai.steps = [CLAUSES]
    application_id = await flow.to_offer("Offer Co")

    letter = await flow.do("POST", f"/api/offers/{application_id}/letter/text", {"text": LETTER})

    assert letter["status"] == "done"
    assert [clause["name"] for clause in letter["clauses"]] == ["Notice period"]
    assert letter["questions"] == ["Can the notice period be shorter?"]
    async with owner_session(flow.me.settings) as db:
        [stored] = (await db.scalars(select(OfferLetter))).all()
    for private in ("Meera", "ABCDE1234F", "meera.iyer@example.com"):
        assert private not in stored.redacted_text
        assert private not in ai.everything_sent()
    compared = (await flow.me.get(f"/api/offers/{application_id}"))["letter"]
    assert compared["clauses"][0]["tag"] == "ask_hr"

    await flow.do("DELETE", f"/api/offers/{application_id}/letter", status=204)
    assert (await flow.me.get(f"/api/offers/{application_id}"))["letter"] is None


async def test_a_letter_waits_when_the_ai_is_busy_and_is_read_later(
    flow: Pipeline, ai: FakeTransport
) -> None:
    ai.steps = [RateLimited(3600)]
    application_id = await flow.to_offer("Offer Co")

    waiting = await flow.do("POST", f"/api/offers/{application_id}/letter/text", {"text": LETTER})
    assert waiting["status"] == "waiting"
    assert "Nothing is lost" in waiting["problem"]

    ai.steps = [CLAUSES]
    # The provider's pause is over.
    await clear_ai_pauses(flow.me.settings)
    done = await flow.do("POST", f"/api/offers/{application_id}/letter/read")
    assert done["status"] == "done"


async def clear_ai_pauses(settings: Settings) -> None:
    redis = create_redis(settings.redis_url.get_secret_value())
    await redis.flushdb()
    await redis.aclose()


async def test_a_file_that_is_not_a_letter_is_explained(flow: Pipeline) -> None:
    application_id = await flow.to_offer("Offer Co")
    path = f"/api/offers/{application_id}/letter"

    wrong = await flow.me.call(
        "PUT", path, content=b"plain words", headers={"Content-Type": "application/pdf"}
    )
    empty = await flow.me.call("PUT", path, content=b"")

    assert wrong.status_code == 415, wrong.text
    assert empty.status_code == 422, empty.text
    assert (await flow.me.get(f"/api/offers/{application_id}"))["letter"] is None


async def test_an_offer_check_needs_a_recorded_offer(flow: Pipeline) -> None:
    application_id = await flow.applied()

    await flow.do("GET", f"/api/offers/{application_id}", status=404)
    await flow.do("GET", f"/api/offers/{uuid.uuid4()}", status=404)
    await flow.do("POST", f"/api/offers/{application_id}/letter/text", {"text": LETTER}, status=404)
