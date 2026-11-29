"""The words of the pipeline: time zones, money, history lines and the shapes accepted.
E-30."""

import uuid
from datetime import date

import pytest
from pydantic import ValidationError

from app.applications import words
from app.applications.values import OfferTerms, Round, clock_time


def a_round(**values: object) -> Round:
    given: dict[str, object] = {
        "id": uuid.uuid4(),
        "kind": "technical",
        "date": date(2026, 10, 28),
        "time": "12:00",
        "tz": "Asia/Kolkata",
    }
    return Round.model_validate(given | values)


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        ("3:00 PM", "15:00"),
        ("3 pm", "15:00"),
        ("12 AM", "00:00"),
        ("12:30 p.m.", "12:30"),
        ("09:05", "09:05"),
        ("15:00", "15:00"),
    ],
)
def test_times_are_read_as_people_write_them(written: str, kept: str) -> None:
    assert clock_time(written) == kept


@pytest.mark.parametrize("written", ["3", "25:00", "13 PM", "10:75", "noon", "", "0 pm"])
def test_unclear_times_are_refused(written: str) -> None:
    with pytest.raises(ValueError, match="3:00 PM"):
        clock_time(written)


def test_a_new_york_time_is_shown_in_india_time_with_theirs_beside_it() -> None:
    # 28 October: New York is still on summer time, 9 hours 30 minutes behind India.
    each = a_round(tz="America/New_York")

    assert words.round_when(each) == "Wed 28 Oct · 9:30 PM IST"
    assert words.round_for_them(each) == "Wed 28 Oct · 12:00 PM EDT for the interviewer"


def test_after_the_clocks_change_the_same_zone_shifts_by_an_hour() -> None:
    each = a_round(tz="America/New_York", date=date(2026, 11, 4))

    assert words.round_when(each) == "Wed 4 Nov · 10:30 PM IST"
    assert words.round_for_them(each).endswith("12:00 PM EST for the interviewer")


def test_a_time_that_falls_on_the_next_day_in_india_shows_that_day() -> None:
    each = a_round(tz="America/Los_Angeles", time="17:00")

    assert words.round_when(each) == "Thu 29 Oct · 5:30 AM IST"


def test_an_india_time_needs_no_second_line() -> None:
    assert words.round_for_them(a_round()) == ""
    assert (
        words.round_for_them(a_round(tz="Asia/Singapore"))
        .split(" · ")[1]
        .startswith("12:00 PM SGT")
    )


def test_money_in_lakh_and_in_indian_grouping() -> None:
    assert words.lakh(1_900_000) == "₹19 L"
    assert words.lakh(1_950_000) == "₹19.5 L"
    assert words.lakh(0) == "₹0 L"
    assert words.rupees(134_325) == "₹1,34,325"
    assert words.rupees(12_345_678) == "₹1,23,45,678"
    assert words.rupees(999) == "₹999"
    assert words.rupees(-1_800) == "-₹1,800"


@pytest.mark.parametrize(
    "values",
    [
        {"reply_by": "2026-11-30"},
        {"fixed": 0, "reply_by": "2026-11-30"},
        {"fixed": -5, "reply_by": "2026-11-30"},
        {"fixed": 1_900_000},
        {"fixed": 1_900_000, "reply_by": "30 Nov"},
        {"fixed": 1_900_000, "reply_by": "2026-11-30", "variable": -1},
        {"fixed": 10**12, "reply_by": "2026-11-30"},
        {"fixed": 1_900_000, "reply_by": "2026-11-30", "notice_days": 999},
    ],
)
def test_an_offer_needs_fixed_pay_and_a_reply_by_date(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        OfferTerms.model_validate(values)


ROUND = {
    "id": "8f0d0d55-1111-4222-8333-944445555666",
    "kind": "technical",
    "date": "2026-10-28",
    "time": "15:00",
    "tz": "Asia/Kolkata",
    "status": "scheduled",
    "outcome": "",
    "was": "",
}


@pytest.mark.parametrize(
    ("before", "after", "line"),
    [
        ({}, {"exists": True, "job_id": "x"}, "Marked as applied"),
        (
            {},
            {"exists": True, "job_id": "x", "reapply_of_id": "y"},
            "Reapplied · linked to the earlier attempt",
        ),
        ({"exists": True}, {"exists": False}, "Card deleted"),
        ({"exists": False}, {"exists": True}, "Card restored"),
        ({"stage": "saved"}, {"stage": "applied"}, "Marked as applied"),
        (
            {"rounds": []},
            {"stage": "interview", "rounds": [ROUND]},
            "Added Technical on Wed 28 Oct · moved to Interview",
        ),
        ({"rounds": [ROUND]}, {"rounds": [ROUND | {"status": "cancelled"}]}, "Cancelled Technical"),
        (
            {"rounds": [ROUND]},
            {"rounds": [ROUND | {"status": "done", "outcome": "waiting"}]},
            "Technical done",
        ),
        (
            {"rounds": [ROUND | {"status": "done", "outcome": "waiting"}]},
            {"rounds": [ROUND | {"status": "done", "outcome": "cleared"}]},
            "Technical: cleared",
        ),
        (
            {"rounds": [ROUND]},
            {"rounds": [ROUND | {"date": "2026-10-30", "status": "rescheduled"}]},
            "Rescheduled Technical to Fri 30 Oct · 3:00 PM IST",
        ),
        ({"stage": "applied"}, {"stage": "closed", "closed_reason": "ghosted"}, "Closed · Ghosted"),
        ({"stage": "offer"}, {"stage": "closed", "closed_reason": "accepted"}, "Offer accepted"),
        ({}, {"stage": "offer", "offer": {}}, "Offer recorded"),
        (
            {"followup": {}},
            {"followup": {"nudge_1_sent": "2026-10-20"}},
            "First follow-up marked as sent",
        ),
        (
            {"followup": {}},
            {"followup": {"snoozed_until": "2026-10-23"}},
            "Follow-up snoozed to Fri 23 Oct",
        ),
        ({"replied_at": None}, {"replied_at": "2026-10-20T10:00:00Z"}, "Marked: they replied"),
        ({"notes": ""}, {"notes": "x"}, "Notes changed"),
    ],
)
def test_history_says_what_changed(
    before: dict[str, object], after: dict[str, object], line: str
) -> None:
    assert words.describe(before, after) == line
