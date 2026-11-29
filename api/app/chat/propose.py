"""Changes the assistant suggests. Each becomes a proposal that waits for the owner: the
assistant has no way to change, send or delete anything (FR-160, FR-161)."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import board, words
from app.applications import service as pipeline
from app.applications.values import NOTES_LIMIT, ApplicationValues, Round
from app.core.errors import AppError
from app.core.time import IST

CHANGES = ("mark_applied", "close", "add_round", "add_note", "add_task")


@dataclass(frozen=True)
class Wanted:
    """What was asked for: the owner can edit these words before approving."""

    change: str
    application_id: uuid.UUID | None
    value: str = ""
    date: str = ""
    time: str = ""


@dataclass(frozen=True)
class Built:
    # The history change, its record and exactly what it would set.
    kind: str
    target_id: uuid.UUID
    payload: dict[str, Any]
    title: str
    lines: list[str]


def _refused(message: str) -> AppError:
    return AppError("cannot_propose", message, 422)


async def build(db: AsyncSession, user_id: uuid.UUID, wanted: Wanted, now: datetime) -> Built:
    """Works out the change from the record as it is now."""
    if wanted.change not in CHANGES:
        raise _refused("That kind of change cannot be suggested.")
    if wanted.change == "add_task":
        title = " ".join(wanted.value.split())[:300]
        if not title:
            raise _refused("Say what the to-do is.")
        day = now.astimezone(IST).date()
        due = day + timedelta(days=6 - day.weekday())
        task_id = uuid.uuid4()
        payload: dict[str, Any] = {
            "exists": True,
            "kind": "coach",
            "key": f"ask:{task_id}",
            "title": title,
            "due_on": due.isoformat(),
        }
        return Built("task", task_id, payload, "Add a to-do", [title, f"Due {due:%d %b}"])

    if wanted.application_id is None:
        raise _refused("Say which application.")
    card = await pipeline.find(db, user_id, wanted.application_id)
    place = (await board.places(db, [card.job_id])).get(card.job_id)
    name = f"{place.title} at {place.company}" if place else "this application"
    values: dict[str, Any]
    if wanted.change == "mark_applied":
        if card.stage != "saved":
            raise _refused("Only a saved job can be marked as applied.")
        values = {"stage": "applied", "stage_at": now, "applied_at": now}
        title, lines = "Mark as applied", [name]
    elif wanted.change == "close":
        reason = wanted.value.strip().lower()
        if card.stage == "closed" or reason not in pipeline.CLOSINGS[card.stage]:
            raise _refused("This application cannot be closed for that reason now.")
        values = {"stage": "closed", "stage_at": now, "closed_reason": reason}
        if reason in pipeline.ANSWERS and card.replied_at is None:
            values["replied_at"] = now
        title, lines = "Close the application", [name, f"Reason: {words.REASON_NAMES[reason]}"]
    elif wanted.change == "add_round":
        if card.stage not in ("applied", "interview"):
            raise _refused("A round can be added once you have applied, until an offer.")
        try:
            added = Round(
                id=uuid.uuid4(),
                kind=wanted.value.strip().lower(),
                date=wanted.date,
                time=wanted.time,
            )
        except ValidationError:
            raise _refused("A round needs its kind, a date and a time.") from None
        values = {"rounds": [*(Round.model_validate(r) for r in card.rounds), added]}
        if card.stage == "applied":
            values |= {"stage": "interview", "stage_at": now}
            if card.replied_at is None:
                values["replied_at"] = now
        title = "Add an interview round"
        lines = [name, f"{words.ROUND_NAMES[added.kind]}, {words.round_when(added)}"]
    else:
        note = wanted.value.strip()
        if not note:
            raise _refused("Say what the note should hold.")
        notes = f"{card.notes}\n{note}".strip()
        if len(notes) > NOTES_LIMIT:
            raise _refused("The notes of that application are full.")
        values = {"notes": notes}
        title, lines = "Add a note", [name, note[:300]]
    payload = ApplicationValues.model_validate(values).model_dump(mode="json", include=set(values))
    return Built("application", card.id, payload, title, lines)
