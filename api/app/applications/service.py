"""What can be done with a pipeline card (FR-097 to FR-107).

Every action goes through history, with the version of the card the person was looking at,
so two tabs cannot overwrite each other and everything can be undone.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import target, words
from app.applications.models import Application
from app.applications.values import (
    ApplicationValues,
    CloseReason,
    FollowUpState,
    OfferTerms,
    Round,
    RoundKind,
    Zone,
)
from app.core.errors import AppError
from app.history import service as history
from app.history.models import Event
from app.history.snapshot import not_found
from app.profile.models import ProfileVersion

CHANGE = "application"

# Stage -> the reasons it can be closed with, as the screen offers them.
CLOSINGS: dict[str, tuple[CloseReason, ...]] = {
    "saved": ("withdrawn",),
    "applied": ("rejected", "ghosted", "withdrawn"),
    "interview": ("rejected", "withdrawn"),
    "offer": ("accepted", "declined"),
    "closed": (),
}


# Closing reasons that mean the company or the owner gave an answer.
ANSWERS = ("rejected", "accepted", "declined")


def not_allowed(message: str) -> AppError:
    return AppError("invalid_move", message, status_code=422)


async def card(db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID) -> Application:
    found = await target.row(db, user_id, application_id)
    if found is None or found.removed:
        raise not_found()
    return found


async def change(
    db: AsyncSession,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    values: dict[str, Any],
    version: int | None,
) -> Event | None:
    """Sets these fields of a card. `values` hold model objects or plain values."""
    wanted = ApplicationValues.model_validate(values)
    payload = wanted.model_dump(mode="json", include=set(values))
    return await history.apply_change(
        db, user_id, CHANGE, application_id, payload, expected_version=version
    )


async def _profile_version(db: AsyncSession, user_id: uuid.UUID) -> int | None:
    return await db.scalar(
        select(ProfileVersion.version_no).where(
            ProfileVersion.user_id == user_id, ProfileVersion.status == "approved"
        )
    )


async def find(db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID) -> Application:
    """A card to look at: nothing is locked. `card` is for changing one."""
    statement = select(Application).where(
        Application.user_id == user_id,
        Application.id == application_id,
        Application.removed.is_(False),
    )
    found = (await db.scalars(statement)).one_or_none()
    if found is None:
        raise not_found()
    return found


async def applied(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> Event | None:
    """The owner says they applied, on the company's own page. NxtRole never applies."""
    found = await target.of_job(db, user_id, job_id)
    now = datetime.now(UTC)
    values: dict[str, Any] = {
        "stage": "applied",
        "stage_at": now,
        "applied_at": now,
        "profile_version": await _profile_version(db, user_id),
    }
    if found is not None and found.stage == "saved":
        return await change(db, user_id, found.id, values, found.version)
    if found is not None and found.stage != "closed":
        return None
    if found is not None:
        values["reapply_of_id"] = found.id
    return await change(
        db, user_id, uuid.uuid4(), {"exists": True, "job_id": job_id, **values}, None
    )


def _allowed_closing(stage: str, reason: CloseReason | None) -> CloseReason:
    if reason is None:
        raise not_allowed("Choose why it is being closed.")
    if reason not in CLOSINGS[stage]:
        raise not_allowed("A card in this stage cannot be closed for that reason.")
    return reason


async def move(
    db: AsyncSession,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    to_stage: str,
    reason: CloseReason | None,
    version: int,
) -> Event | None:
    """Marks a saved job as applied, or closes a card. The other two stages are reached by
    adding a round and by recording an offer."""
    found = await card(db, user_id, application_id)
    now = datetime.now(UTC)
    values: dict[str, Any] = {"stage": to_stage, "stage_at": now}
    if to_stage == "closed":
        values["closed_reason"] = _allowed_closing(found.stage, reason)
        # A rejection, or an answer to an offer, means they did reply.
        if values["closed_reason"] in ANSWERS and found.replied_at is None:
            values["replied_at"] = now
    elif to_stage == "applied" and found.stage == "saved":
        values["applied_at"] = now
        values["profile_version"] = await _profile_version(db, user_id)
    elif to_stage == "interview" and found.stage == "applied":
        raise not_allowed("Add the first interview round to move this to Interview.")
    elif to_stage == "offer" and found.stage == "interview":
        raise not_allowed("Record the offer details to move this to Offer.")
    else:
        raise not_allowed(
            "Cards move forward one stage at a time: Saved, Applied, Interview, Offer."
        )
    return await change(db, user_id, application_id, values, version)


async def reapply(db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID) -> uuid.UUID:
    """A new application for a job that rejected an earlier one, linked to it (FR-100)."""
    found = await card(db, user_id, application_id)
    if found.stage != "closed" or found.closed_reason != "rejected":
        raise AppError(
            "not_closed", "Only a rejected application can be started again.", status_code=409
        )
    new_id = uuid.uuid4()
    now = datetime.now(UTC)
    await change(
        db,
        user_id,
        new_id,
        {
            "exists": True,
            "job_id": found.job_id,
            "stage": "applied",
            "stage_at": now,
            "applied_at": now,
            "profile_version": await _profile_version(db, user_id),
            "reapply_of_id": found.id,
        },
        None,
    )
    return new_id


def _rounds(found: Application) -> list[Round]:
    return [Round.model_validate(each) for each in found.rounds]


async def add_round(
    db: AsyncSession,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    kind: RoundKind,
    on: date,
    at: str,
    tz: Zone,
    version: int,
) -> Event | None:
    found = await card(db, user_id, application_id)
    if found.stage not in ("applied", "interview"):
        raise not_allowed("Rounds can be added once you have applied, until an offer.")
    added = Round(id=uuid.uuid4(), kind=kind, date=on, time=at, tz=tz)
    values: dict[str, Any] = {"rounds": [*_rounds(found), added]}
    if found.stage == "applied":
        now = datetime.now(UTC)
        values |= {"stage": "interview", "stage_at": now}
        if found.replied_at is None:
            values["replied_at"] = now
    return await change(db, user_id, application_id, values, version)


async def change_round(
    db: AsyncSession,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    round_id: uuid.UUID,
    changes: dict[str, Any],
    version: int,
) -> Event | None:
    """Reschedule (date, time, zone), mark done, cancel, or note the outcome."""
    found = await card(db, user_id, application_id)
    rounds = _rounds(found)
    index = next((i for i, each in enumerate(rounds) if each.id == round_id), None)
    if index is None:
        raise not_found()
    old = rounds[index]
    live = old.status in ("scheduled", "rescheduled")
    new = old.model_dump() | changes
    moved = any(name in changes and changes[name] != getattr(old, name) for name in MOVES)
    if (moved or "status" in changes) and not live:
        raise not_allowed("That round is finished. Add a new round instead.")
    if moved:
        new |= {"status": "rescheduled", "was": words.round_when(old)}
    if changes.get("status") == "done" and not new["outcome"]:
        new["outcome"] = "waiting"
    if "outcome" in changes and new["status"] != "done":
        raise not_allowed("Mark the round done before noting how it went.")
    rounds[index] = Round.model_validate(new)
    return await change(db, user_id, application_id, {"rounds": rounds}, version)


MOVES = ("date", "time", "tz")


async def record_offer(
    db: AsyncSession,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    terms: OfferTerms,
    version: int,
) -> Event | None:
    """Records the offer, or corrects it. Recording it moves the card to Offer."""
    found = await card(db, user_id, application_id)
    if found.stage not in ("interview", "offer"):
        raise not_allowed("An offer can be recorded once the card is in Interview.")
    values: dict[str, Any] = {"offer": terms}
    if found.stage == "interview":
        now = datetime.now(UTC)
        values |= {"stage": "offer", "stage_at": now}
        if found.replied_at is None:
            values["replied_at"] = now
    return await change(db, user_id, application_id, values, version)


async def set_notes(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID, notes: str, version: int
) -> Event | None:
    await card(db, user_id, application_id)
    return await change(db, user_id, application_id, {"notes": notes}, version)


async def delete(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID, version: int
) -> Event | None:
    """Takes the card off the board. Its history stays, and it can be undone."""
    await card(db, user_id, application_id)
    return await change(db, user_id, application_id, {"exists": False}, version)


async def follow_up(
    db: AsyncSession,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    state: FollowUpState,
    version: int,
) -> Event | None:
    await card(db, user_id, application_id)
    return await change(db, user_id, application_id, {"followup": state}, version)


async def replied(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID, version: int
) -> Event | None:
    found = await card(db, user_id, application_id)
    if found.replied_at is not None:
        return None
    return await change(db, user_id, application_id, {"replied_at": datetime.now(UTC)}, version)


async def shown(db: AsyncSession, user_id: uuid.UUID) -> Sequence[Application]:
    statement = (
        select(Application)
        .where(Application.user_id == user_id, Application.removed.is_(False))
        .order_by(Application.stage_at.desc(), Application.created_at.desc(), Application.id)
    )
    return (await db.scalars(statement)).all()
