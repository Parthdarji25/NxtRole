"""When to follow up, counted by code (FR-109, FR-111).

Day 7 after applying: the first nudge. Day 14: the second. Day 21 with no reply: likely
ghosted, and no more reminders. After "mark sent", the next check is at least a week later.
Days are calendar days in India.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from app.applications.values import FollowUpState

FIRST = 7
SECOND = 14
GHOSTED = 21
AGAIN = timedelta(days=7)
SNOOZE = timedelta(days=3)

Step = Literal["waiting", "nudge_1", "nudge_2", "sent", "snoozed", "ghosted"]
DUE: tuple[Step, ...] = ("nudge_1", "nudge_2")


@dataclass(frozen=True)
class Where:
    step: Step
    # Days since the application was sent.
    day: int
    # The next day something happens; none when nothing more will.
    next_on: date | None = None

    @property
    def due(self) -> bool:
        return self.step in DUE


def where(applied_on: date, done: FollowUpState, today: date) -> Where:
    day = max(0, (today - applied_on).days)
    sent = [each for each in (done.nudge_1_sent, done.nudge_2_sent) if each is not None]
    # A nudge just sent is given a week to be answered.
    quiet_after = max(sent) + AGAIN if sent else None
    if day >= GHOSTED and (quiet_after is None or today >= quiet_after):
        return Where("ghosted", day)

    ghosted_on = applied_on + timedelta(days=GHOSTED)
    if quiet_after is not None:
        ghosted_on = max(ghosted_on, quiet_after)

    if done.nudge_2_sent is not None:
        return Where("sent", day, ghosted_on)
    if done.nudge_1_sent is not None:
        second_on = max(applied_on + timedelta(days=SECOND), done.nudge_1_sent + AGAIN)
        if today < second_on:
            return Where("sent", day, second_on)
        step: Step = "nudge_2"
    else:
        if day < FIRST:
            return Where("waiting", day, applied_on + timedelta(days=FIRST))
        step = "nudge_1"
    if done.snoozed_until is not None and today < done.snoozed_until:
        return Where("snoozed", day, done.snoozed_until)
    return Where(step, day, today)
