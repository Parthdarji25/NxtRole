"""Export and delete (ACCT-7, ACCT-9)."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Literal

import structlog
from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.auth.passwords import MAX_LENGTH
from app.auth.router import clear_refresh_cookie
from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.db.session import set_current_user
from app.integrations import secrets as vault
from app.integrations.calendar import google, sync
from app.privacy import export
from app.users import service as accounts

EXPORTS_AN_HOUR = 5
CHUNK_BYTES = 256 * 1024

router = APIRouter(prefix="/api/account", tags=["privacy"])
log = structlog.get_logger("nxtrole.privacy")


class DeleteAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=MAX_LENGTH)
    # Typed by the owner, so that it cannot happen by a stray tap.
    confirm: Literal["DELETE"]


def in_chunks(data: bytes) -> Iterator[bytes]:
    for start in range(0, len(data), CHUNK_BYTES):
        yield data[start : start + CHUNK_BYTES]


@router.post("/export", response_class=StreamingResponse)
async def export_data(request: Request, current: CurrentUser) -> StreamingResponse:
    await enforce_rate_limit(
        request.app.state.redis, f"export:{current.user.id}", EXPORTS_AN_HOUR, 3600
    )
    data = await export.build(current.db, request.app.state.storage, current.user.id)
    name = f"nxtrole-export-{datetime.now(UTC):%Y-%m-%d}.zip"
    log.info("data_exported", bytes=len(data))
    # Streamed: the production host limits an answer sent in one piece to 4.5 MB.
    return StreamingResponse(
        in_chunks(data),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post("/delete", status_code=204)
async def delete_account(
    body: DeleteAccount, request: Request, response: Response, current: CurrentUser
) -> None:
    """Removes the account and everything in it. Safe to try again if it stops part way."""
    state = request.app.state
    await accounts.confirm_password(current, state.redis, body.password)
    user_id = current.user.id
    connection = await sync.connection_of(current.db, user_id)
    if connection is not None and google.set_up(state.settings):
        try:
            token = vault.decrypt(state.settings, connection.refresh_token_encrypted)
            await google.revoke(state.google, token)
        except AppError:
            log.warning("google_not_revoked")
    # Files first: if this stops, the account is still there to try again.
    await state.storage.delete_folder(str(user_id))
    async with state.sessions.begin() as db:
        await set_current_user(db, user_id)
        removed = await db.scalar(select(func.delete_my_account()))
    if not removed:
        raise AppError("not_deleted", "Your account could not be deleted. Try again.", 500)
    log.info("account_deleted")
    clear_refresh_cookie(response)
