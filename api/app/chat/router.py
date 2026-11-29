"""Ask NxtRole under /api/chats. An answer arrives as server-sent events, so that it can
be read as it is written (FR-159). Closing the request stops it (FR-163)."""

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse

from app.ai.gateway import ai_not_set_up, privacy_not_confirmed
from app.chat import service, tools
from app.chat.schemas import ChatDetail, Chats, Decide, Decided, Made, NewMessage, Rename
from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.integrations.calendar.sync import after_change

MESSAGES_A_MINUTE = 10
# One answer at a time in a chat. Freed when it ends, or after this long.
BUSY_SECONDS = 180

router = APIRouter(prefix="/api/chats", tags=["ask"])


@router.get("", response_model=Chats)
async def chats(request: Request, current: CurrentUser) -> Chats:
    settings = request.app.state.settings
    return Chats(
        chats=await service.chats(current.db, current.user.id, datetime.now(UTC)),
        can_answer=settings.groq_api_key is not None and settings.groq_zdr_confirmed_on is not None,
        tools=[spec.label for spec in tools.TOOLS.values()],
    )


@router.post("", response_model=Made, status_code=201)
async def new_chat(current: CurrentUser) -> Made:
    return Made(chat_id=await service.create(current.db, current.user.id))


@router.get("/{chat_id}", response_model=ChatDetail)
async def chat(chat_id: uuid.UUID, current: CurrentUser) -> ChatDetail:
    return await service.detail(current.db, current.user.id, chat_id, datetime.now(UTC))


@router.patch("/{chat_id}", response_model=Made)
async def rename(chat_id: uuid.UUID, body: Rename, current: CurrentUser) -> Made:
    found = await service.one(current.db, current.user.id, chat_id)
    found.title = body.title
    return Made(chat_id=chat_id)


@router.delete("/{chat_id}", status_code=204)
async def delete(chat_id: uuid.UUID, current: CurrentUser) -> Response:
    await service.remove(current.db, current.user.id, chat_id)
    return Response(status_code=204)


@router.post("/{chat_id}/messages")
async def ask(
    chat_id: uuid.UUID, body: NewMessage, request: Request, current: CurrentUser
) -> StreamingResponse:
    state, user_id = request.app.state, current.user.id
    settings = state.settings
    if settings.groq_api_key is None:
        raise ai_not_set_up()
    if settings.groq_zdr_confirmed_on is None:
        raise privacy_not_confirmed()
    await enforce_rate_limit(state.redis, f"ask:{user_id}", MESSAGES_A_MINUTE, 60)
    busy = f"ask:busy:{chat_id}"
    if not await state.redis.set(busy, "1", nx=True, ex=BUSY_SECONDS):
        raise AppError("busy", "This chat is still answering. Wait, or stop it.", 409)
    try:
        # The request's transaction is saved before the stream starts.
        _, message_id = await service.begin(
            current.db, user_id, chat_id, body.text, datetime.now(UTC)
        )
    except BaseException:
        await state.redis.delete(busy)
        raise

    async def events() -> AsyncIterator[str]:
        try:
            yield f"data: {json.dumps({'type': 'start', 'id': str(message_id)})}\n\n"
            async for event in service.answer(state, user_id, chat_id, message_id, body.text):
                yield f"data: {json.dumps(event)}\n\n"
        finally:
            await state.redis.delete(busy)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        # "no-transform" keeps a proxy from holding the pieces back to compress them.
        headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/{chat_id}/messages/{message_id}/decide",
    response_model=Decided,
    dependencies=[Depends(after_change)],
)
async def decide(
    chat_id: uuid.UUID, message_id: uuid.UUID, body: Decide, current: CurrentUser
) -> Decided:
    event, message = await service.decide(
        current.db, current.user.id, chat_id, message_id, body, datetime.now(UTC)
    )
    return Decided(event_id=event.id if event else None, message=message)
