"""Network under /api/contacts (FR-171 to FR-177)."""

import asyncio
import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Query, Request

from app.ai.factory import gateway_for
from app.core.body_limit import Allowance
from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.history import service as history
from app.network import csv_import, drafts, service
from app.network.schemas import (
    Asked,
    AskedSaved,
    DraftFor,
    Imported,
    Network,
    Person,
    Removed,
)

IMPORTS_A_MINUTE = 5
DRAFTS_A_MINUTE = 10
# The one address that receives the export. A little room is left so that an oversized file
# is explained by the file rules.
UPLOADS = Allowance(
    "PUT",
    re.compile(r"/api/contacts/import"),
    csv_import.MAX_BYTES + 1_000,
    "That file is over 2 MB.",
)

router = APIRouter(prefix="/api/contacts", tags=["network"])


@router.get("", response_model=Network)
async def network(current: CurrentUser) -> Network:
    return await service.network(current.db, current.user.id, datetime.now(UTC))


@router.put("/import", response_model=Imported)
async def import_file(
    request: Request, current: CurrentUser, replace: bool = Query(default=False)
) -> Imported:
    await enforce_rate_limit(
        request.app.state.redis, f"contacts:{current.user.id}", IMPORTS_A_MINUTE, 60
    )
    raw = await request.body()
    found = await asyncio.to_thread(csv_import.read, raw)
    return await service.read_import(current.db, current.user.id, found, replace)


@router.delete("", response_model=Removed)
async def remove_all(current: CurrentUser, confirm: bool = Query(default=False)) -> Removed:
    if not confirm:
        raise AppError("confirm_required", "Confirm that all contacts should be deleted.", 422)
    return Removed(removed=await service.remove_all(current.db, current.user.id))


@router.post("/{contact_id}/draft", response_model=Person)
async def draft(
    contact_id: uuid.UUID, body: DraftFor, request: Request, current: CurrentUser
) -> Person:
    state, user_id = request.app.state, current.user.id
    await enforce_rate_limit(state.redis, f"referral:{user_id}", DRAFTS_A_MINUTE, 60)
    await drafts.write(
        state.sessions, gateway_for(state, user_id), user_id, contact_id, body.job_id, body.tone
    )
    return service.person(await service.one(current.db, user_id, contact_id))


@router.post("/{contact_id}/asked", response_model=AskedSaved)
async def asked(contact_id: uuid.UUID, body: Asked, current: CurrentUser) -> AskedSaved:
    event = await history.apply_change(
        current.db,
        current.user.id,
        "contact_asked",
        contact_id,
        {"asked_at": datetime.now(UTC).isoformat(), "asked_note": body.note},
        expected_version=body.version,
    )
    return AskedSaved(event_id=event.id if event else None)
