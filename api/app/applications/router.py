"""The pipeline under /api/applications."""

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.applications import board, service
from app.applications.schemas import (
    Board,
    CardDetail,
    Changed,
    Move,
    NewRound,
    RoundChange,
    SetNotes,
    SetOffer,
    Versioned,
)
from app.core.deps import CurrentUser, SignedInUser
from app.core.idempotency import IdempotencyKeyHeader
from app.core.once import once
from app.history.models import Event
from app.integrations.calendar.sync import after_change

router = APIRouter(
    prefix="/api/applications", tags=["pipeline"], dependencies=[Depends(after_change)]
)


async def _changed(
    current: SignedInUser,
    key: str | None,
    application_id: uuid.UUID,
    action: str,
    body: BaseModel | None,
    run: Callable[[], Awaitable[Event | None]],
) -> Changed:
    request: dict[str, Any] = {
        "action": action,
        "application": str(application_id),
        "body": body.model_dump(mode="json") if body else None,
    }

    async def answer() -> Changed:
        event = await run()
        return Changed(event_id=event.id if event else None, application_id=application_id)

    return await once(current, key, request, Changed, answer)


@router.get("", response_model=Board)
async def pipeline(current: CurrentUser) -> Board:
    return await board.board(current.db, current.user.id, datetime.now(UTC))


@router.get("/{application_id}", response_model=CardDetail)
async def card(application_id: uuid.UUID, current: CurrentUser) -> CardDetail:
    return await board.detail(current.db, current.user.id, application_id, datetime.now(UTC))


@router.post("/{application_id}/move", response_model=Changed)
async def move(
    application_id: uuid.UUID,
    body: Move,
    current: CurrentUser,
    key: IdempotencyKeyHeader = None,
) -> Changed:
    return await _changed(
        current,
        key,
        application_id,
        "move",
        body,
        lambda: service.move(
            current.db,
            current.user.id,
            application_id,
            body.to_stage,
            body.close_reason,
            body.version,
        ),
    )


@router.post("/{application_id}/reapply", response_model=Changed, status_code=201)
async def reapply(
    application_id: uuid.UUID, current: CurrentUser, key: IdempotencyKeyHeader = None
) -> Changed:
    request: dict[str, Any] = {"action": "reapply", "application": str(application_id)}

    async def answer() -> Changed:
        new_id = await service.reapply(current.db, current.user.id, application_id)
        return Changed(event_id=None, application_id=new_id)

    return await once(current, key, request, Changed, answer)


@router.post("/{application_id}/rounds", response_model=Changed, status_code=201)
async def add_round(
    application_id: uuid.UUID,
    body: NewRound,
    current: CurrentUser,
    key: IdempotencyKeyHeader = None,
) -> Changed:
    return await _changed(
        current,
        key,
        application_id,
        "add_round",
        body,
        lambda: service.add_round(
            current.db,
            current.user.id,
            application_id,
            body.kind,
            body.date,
            body.time,
            body.tz,
            body.version,
        ),
    )


@router.patch("/{application_id}/rounds/{round_id}", response_model=Changed)
async def change_round(
    application_id: uuid.UUID,
    round_id: uuid.UUID,
    body: RoundChange,
    current: CurrentUser,
    key: IdempotencyKeyHeader = None,
) -> Changed:
    changes = body.model_dump(exclude={"version"}, exclude_none=True)
    return await _changed(
        current,
        key,
        application_id,
        f"round:{round_id}",
        body,
        lambda: service.change_round(
            current.db, current.user.id, application_id, round_id, changes, body.version
        ),
    )


@router.put("/{application_id}/offer", response_model=Changed)
async def offer(
    application_id: uuid.UUID,
    body: SetOffer,
    current: CurrentUser,
    key: IdempotencyKeyHeader = None,
) -> Changed:
    return await _changed(
        current,
        key,
        application_id,
        "offer",
        body,
        lambda: service.record_offer(
            current.db, current.user.id, application_id, body.offer, body.version
        ),
    )


@router.put("/{application_id}/notes", response_model=Changed)
async def notes(application_id: uuid.UUID, body: SetNotes, current: CurrentUser) -> Changed:
    return await _changed(
        current,
        None,
        application_id,
        "notes",
        body,
        lambda: service.set_notes(
            current.db, current.user.id, application_id, body.notes, body.version
        ),
    )


@router.delete("/{application_id}", response_model=Changed)
async def delete(
    application_id: uuid.UUID, version: Annotated[int, Query()], current: CurrentUser
) -> Changed:
    return await _changed(
        current,
        None,
        application_id,
        "delete",
        Versioned(version=version),
        lambda: service.delete(current.db, current.user.id, application_id, version),
    )
