"""The pipeline (FR-097 to FR-107): E-27, E-28, E-29, E-30, E-34."""

from collections.abc import AsyncIterator

import pytest

from app.config import Settings
from tests.integration.auth_helpers import device, make_user
from tests.integration.pipeline_helpers import Pipeline, in_days, pipeline


@pytest.fixture
async def flow(test_settings: Settings) -> AsyncIterator[Pipeline]:
    async with pipeline(test_settings) as made:
        yield made


async def test_i_applied_makes_a_card_with_what_comes_next(flow: Pipeline) -> None:
    application_id = await flow.applied()

    board = await flow.me.get("/api/applications")
    detail = await flow.detail(application_id)

    [card] = board["cards"]
    assert (card["stage"], card["company"], card["role"]) == (
        "applied",
        "Acme Labs",
        "Frontend Developer",
    )
    assert "follow up in 7 days" in card["next"]
    assert board["summary"].startswith("1 waiting to hear back")
    assert [line["text"] for line in detail["history"]] == ["Marked as applied"]
    assert detail["reply_times"] == "No history with this company yet"


async def test_saving_a_job_puts_it_in_saved_and_unsaving_takes_it_back(flow: Pipeline) -> None:
    job_id = await flow.me.job()

    saved = await flow.do("PUT", f"/api/jobs/{job_id}/state", {"saved": True})
    [card] = (await flow.me.get("/api/applications"))["cards"]
    assert (card["stage"], card["next"].split(" · ")[1]) == ("saved", "not applied yet")
    detail = await flow.detail(card["id"])
    assert [line["text"] for line in detail["history"]] == ["Saved the job"]

    await flow.do("POST", f"/api/events/{saved['event_id']}/undo")
    assert (await flow.me.get("/api/applications"))["cards"] == []

    await flow.do("PUT", f"/api/jobs/{job_id}/state", {"saved": True})
    await flow.do("PUT", f"/api/jobs/{job_id}/state", {"saved": False})
    assert (await flow.me.get("/api/applications"))["cards"] == []


async def test_applying_moves_the_saved_card(flow: Pipeline) -> None:
    job_id = await flow.me.job()
    await flow.do("PUT", f"/api/jobs/{job_id}/state", {"saved": True})

    await flow.do("POST", f"/api/jobs/{job_id}/applied")

    [card] = (await flow.me.get("/api/applications"))["cards"]
    assert card["stage"] == "applied"


@pytest.mark.parametrize(
    ("body", "words"),
    [
        ({"to_stage": "offer"}, "one stage at a time"),
        ({"to_stage": "interview"}, "Add the first interview round"),
        ({"to_stage": "saved"}, "one stage at a time"),
        ({"to_stage": "closed"}, "Choose why"),
        ({"to_stage": "closed", "close_reason": "accepted"}, "cannot be closed"),
    ],
)
async def test_pipeline_invalid_moves_refused(
    flow: Pipeline, body: dict[str, str], words: str
) -> None:
    """E-29."""
    application_id = await flow.applied()

    refused = await flow.do(
        "POST", f"/api/applications/{application_id}/move", body | {"version": 1}, 422
    )

    assert words in refused["detail"]["message"]
    assert (await flow.card(application_id))["stage"] == "applied"


async def test_an_offer_needs_an_interview_first(flow: Pipeline) -> None:
    application_id = await flow.applied()

    refused = await flow.offer(application_id, status=422)

    assert "once the card is in Interview" in refused["detail"]["message"]


async def test_pipeline_stale_version_returns_409(flow: Pipeline) -> None:
    """E-27: two tabs hold version 1; the second save is refused."""
    application_id = await flow.applied()
    path = f"/api/applications/{application_id}"
    await flow.do("PUT", f"{path}/notes", {"notes": "From the first tab", "version": 1})

    stale = await flow.do("PUT", f"{path}/notes", {"notes": "Second tab", "version": 1}, 409)

    assert stale["detail"]["code"] == "conflict"
    assert (await flow.card(application_id))["notes"] == "From the first tab"


async def test_a_double_click_moves_once(flow: Pipeline) -> None:
    """E-34."""
    application_id = await flow.applied()
    body = {"to_stage": "closed", "close_reason": "withdrawn", "version": 1}
    headers = {"Idempotency-Key": "move-once-0001"}
    path = f"/api/applications/{application_id}/move"

    first = await flow.do("POST", path, body, headers=headers)
    second = await flow.do("POST", path, body, headers=headers)

    assert first == second
    lines = [line["text"] for line in (await flow.detail(application_id))["history"]]
    assert lines.count("Closed · Withdrawn") == 1


async def test_the_first_round_moves_to_interview_and_undo_takes_both_back(
    flow: Pipeline,
) -> None:
    application_id = await flow.applied()

    added = await flow.add_round(application_id, days=1)
    card = await flow.card(application_id)
    assert card["stage"] == "interview"
    assert card["due"] is True
    assert card["next"].startswith("Round 1 · ")
    assert card["replied_at"] is not None

    await flow.do("POST", f"/api/events/{added['event_id']}/undo")

    card = await flow.card(application_id)
    assert (card["stage"], card["rounds"], card["replied_at"]) == ("applied", [], None)
    lines = [line["text"] for line in (await flow.detail(application_id))["history"]]
    assert lines[0].startswith("Undone: Added Technical on ")


async def test_notes_written_later_do_not_block_undoing_a_move(flow: Pipeline) -> None:
    """E-28: only the fields a change set can block its undo."""
    application_id = await flow.applied()
    added = await flow.add_round(application_id)
    await flow.do(
        "PUT",
        f"/api/applications/{application_id}/notes",
        {"notes": "Ask about on-call", "version": 2},
    )

    await flow.do("POST", f"/api/events/{added['event_id']}/undo")

    card = await flow.card(application_id)
    assert (card["stage"], card["notes"]) == ("applied", "Ask about on-call")


async def test_undo_after_a_second_round_says_what_blocks_it(flow: Pipeline) -> None:
    """E-28."""
    application_id = await flow.applied()
    first = await flow.add_round(application_id)
    await flow.add_round(application_id, days=9, kind="manager")

    blocked = await flow.do("POST", f"/api/events/{first['event_id']}/undo", status=409)

    assert blocked["detail"]["code"] == "undo_blocked"
    assert "rounds" in blocked["detail"]["blocked_by"]
    assert len((await flow.card(application_id))["rounds"]) == 2


async def test_rounds_can_be_moved_finished_and_cancelled(flow: Pipeline) -> None:
    application_id = await flow.applied()
    await flow.add_round(application_id, tz="America/New_York", time="12:00 PM")
    card = await flow.card(application_id)
    [each] = card["rounds"]
    assert each["when"].endswith("IST")
    assert each["for_them"].endswith("for the interviewer")
    path = f"/api/applications/{application_id}/rounds/{each['id']}"

    await flow.do("PATCH", path, {"date": in_days(8), "time": "4 pm", "version": 2})
    [moved] = (await flow.card(application_id))["rounds"]
    assert (moved["status"], moved["was"], moved["time"]) == ("rescheduled", each["when"], "16:00")

    early = await flow.do("PATCH", path, {"outcome": "cleared", "version": 3}, 422)
    assert "Mark the round done" in early["detail"]["message"]

    await flow.do("PATCH", path, {"status": "done", "version": 3})
    [done] = (await flow.card(application_id))["rounds"]
    assert (done["status"], done["outcome"]) == ("done", "waiting")
    await flow.do("PATCH", path, {"outcome": "cleared", "version": 4})

    finished = await flow.do("PATCH", path, {"status": "cancelled", "version": 5}, 422)
    assert "finished" in finished["detail"]["message"]


async def test_an_unclear_round_time_is_refused(flow: Pipeline) -> None:
    """E-30."""
    application_id = await flow.applied()

    refused = await flow.add_round(application_id, time="afternoon", status=422)

    assert refused["detail"]["code"] == "validation_error"


async def test_an_offer_is_recorded_corrected_and_answered(flow: Pipeline) -> None:
    application_id = await flow.to_offer("Offer Co", variable=200_000, joining_bonus=100_000)
    card = await flow.card(application_id)
    assert card["stage"] == "offer"
    assert card["next"].startswith("₹22 L year one · reply by ")
    assert card["closings"] == ["accepted", "declined"]

    await flow.offer(application_id, fixed=2_000_000)
    await flow.do(
        "POST",
        f"/api/applications/{application_id}/move",
        {"to_stage": "closed", "close_reason": "accepted", "version": card["version"] + 1},
    )

    card = await flow.card(application_id)
    assert (card["stage"], card["closed_reason"]) == ("closed", "accepted")
    lines = [line["text"] for line in (await flow.detail(application_id))["history"]]
    assert lines[:3] == ["Offer accepted", "Offer details changed", "Offer recorded"]


async def test_reapplying_after_a_rejection_makes_a_linked_card(flow: Pipeline) -> None:
    application_id = await flow.applied()
    path = f"/api/applications/{application_id}"
    early = await flow.do("POST", f"{path}/reapply", status=409)
    assert early["detail"]["code"] == "not_closed"
    await flow.do(
        "POST", f"{path}/move", {"to_stage": "closed", "close_reason": "rejected", "version": 1}
    )

    made = await flow.do("POST", f"{path}/reapply", status=201)
    again = await flow.do("POST", f"{path}/reapply", status=409)

    assert again["detail"]["code"] == "second_application"
    detail = await flow.detail(made["application_id"])
    assert detail["card"]["reapplied"] is True
    assert detail["linked"] == "Linked to your earlier rejected application"
    assert detail["history"][0]["text"] == "Reapplied · linked to the earlier attempt"
    assert len((await flow.me.get("/api/applications"))["cards"]) == 2


async def test_deleting_a_card_keeps_everything_for_undo(flow: Pipeline) -> None:
    application_id = await flow.to_offer("Offer Co")
    card = await flow.card(application_id)

    deleted = await flow.do(
        "DELETE", f"/api/applications/{application_id}?version={card['version']}"
    )
    await flow.do("GET", f"/api/applications/{application_id}", status=404)
    assert (await flow.me.get("/api/applications"))["cards"] == []

    await flow.do("POST", f"/api/events/{deleted['event_id']}/undo")

    back = await flow.card(application_id)
    assert (back["stage"], len(back["rounds"]), back["offer"]["fixed"]) == (
        "offer",
        1,
        1_900_000,
    )


async def test_another_persons_card_does_not_exist(flow: Pipeline, test_settings: Settings) -> None:
    application_id = await flow.applied()
    await make_user(test_settings, "other@example.com")
    other = await device(flow.me.client, "other@example.com")
    path = f"/api/applications/{application_id}"

    await flow.do("GET", path, status=404, headers=other.headers)
    await flow.do(
        "PUT", f"{path}/notes", {"notes": "x", "version": 1}, status=404, headers=other.headers
    )
    board = await flow.do("GET", "/api/applications", headers=other.headers)
    assert board["cards"] == []


async def test_search_finds_the_words_of_a_note(flow: Pipeline) -> None:
    application_id = await flow.applied(company="Notes Co")
    await flow.do(
        "PUT",
        f"/api/applications/{application_id}/notes",
        {"notes": "Meet the platform team; ask about 100% on-call_rota.", "version": 1},
    )

    found = await flow.me.get("/api/search", q="on-call_rota 100%")
    other = await flow.me.get("/api/search", q="on-callXrota")

    [note] = found["notes"]
    assert (note["source_id"], note["company"]) == (application_id, "Notes Co")
    assert note["href"] == f"/pipeline?card={application_id}"
    assert "platform team" in note["snippet"]
    assert other["notes"] == []


async def test_today_shows_the_week_and_what_needs_the_owner(flow: Pipeline) -> None:
    interview = await flow.applied(company="Interview Co")
    await flow.add_round(interview, days=0, time="11:59 PM")
    await flow.to_offer("Offer Co", reply_by=in_days(1))
    quiet = await flow.applied(company="Quiet Co")
    await flow.sent_days_ago(quiet, 9)

    today = await flow.me.get("/api/brief/today")

    assert [need["kind"] for need in today["needs"]] == ["offer", "follow_up"]
    assert today["needs_you"] == 2
    assert len(today["week"]) == 7
    texts = [item["text"] for day in today["week"] for item in day["items"]]
    assert any(text.startswith("Interview Co: round 1, 11:59 PM") for text in texts)
    assert today["next_interview"]["company"] == "Interview Co"
