"""When to follow up (FR-109, FR-111), counted in India days."""

from datetime import date, timedelta

import pytest

from app.applications.values import FollowUpState
from app.followups.history import ReplyTimes, words
from app.followups.rules import where

APPLIED = date(2026, 11, 2)


def on(day: int) -> date:
    return APPLIED + timedelta(days=day)


@pytest.mark.parametrize(
    ("day", "step", "next_day"),
    [
        (0, "waiting", 7),
        (6, "waiting", 7),
        (7, "nudge_1", 7),
        (14, "nudge_1", 14),
        (20, "nudge_1", 20),
        (21, "ghosted", None),
        (60, "ghosted", None),
    ],
)
def test_nothing_sent(day: int, step: str, next_day: int | None) -> None:
    found = where(APPLIED, FollowUpState(), on(day))

    assert (found.step, found.day) == (step, day)
    assert found.next_on == (None if next_day is None else on(next_day))


@pytest.mark.parametrize(
    ("sent_on", "day", "step", "next_day"),
    [
        # Sent on day 7: the second is due on day 14.
        (7, 13, "sent", 14),
        (7, 14, "nudge_2", 14),
        # Sent late, on day 10: a full week passes first.
        (10, 16, "sent", 17),
        (10, 17, "nudge_2", 17),
        # Sent on day 19: day 21 passes, but the note gets a week.
        (19, 22, "sent", 26),
        (19, 26, "ghosted", None),
    ],
)
def test_after_the_first_nudge(sent_on: int, day: int, step: str, next_day: int | None) -> None:
    done = FollowUpState(nudge_1_sent=on(sent_on))

    found = where(APPLIED, done, on(day))

    assert found.step == step
    assert found.next_on == (None if next_day is None else on(next_day))


@pytest.mark.parametrize(
    ("day", "step", "next_day"), [(15, "sent", 21), (20, "sent", 21), (21, "ghosted", None)]
)
def test_after_both_nudges(day: int, step: str, next_day: int | None) -> None:
    done = FollowUpState(nudge_1_sent=on(7), nudge_2_sent=on(14))

    found = where(APPLIED, done, on(day))

    assert found.step == step
    assert found.next_on == (None if next_day is None else on(next_day))


def test_snoozing_waits_three_days_over_a_weekend() -> None:
    friday = date(2026, 11, 13)
    done = FollowUpState(snoozed_until=friday + timedelta(days=3))

    assert where(APPLIED, done, friday + timedelta(days=1)).step == "snoozed"
    monday = where(APPLIED, done, friday + timedelta(days=3))
    assert (monday.step, monday.due) == ("nudge_1", True)


def test_a_snooze_does_not_stop_a_card_being_ghosted() -> None:
    done = FollowUpState(snoozed_until=on(23))

    assert where(APPLIED, done, on(21)).step == "ghosted"


def test_reply_times_in_words() -> None:
    assert words(None) == "No history with this company yet"
    assert words(ReplyTimes(1, 1)) == "Usually replies in 1 day (1 past application)"
    assert words(ReplyTimes(6, 2)) == "Usually replies in 6 days (2 past applications)"
