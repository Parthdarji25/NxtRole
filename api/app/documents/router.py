"""Studio under /api/documents. Nothing is ever sent from here."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Query, Request

from app.agents import framework, pack, runner
from app.agents.framework import Meter, Tools
from app.ai.factory import gateway_for
from app.applications import service as pipeline
from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.idempotency import IdempotencyKeyHeader
from app.core.once import once
from app.core.rate_limit import enforce_rate_limit
from app.db.session import set_current_user
from app.documents import drafts, service
from app.documents.models import Document
from app.documents.schemas import (
    Detail,
    Documents,
    Edit,
    NewDraft,
    NewPack,
    Rewrite,
    Saved,
    Started,
    Versioned,
)

router = APIRouter(prefix="/api/documents", tags=["studio"])

DRAFTS_A_MINUTE = 10
PACKS_A_MINUTE = 5


async def _limit(request: Request, user_id: uuid.UUID, kind: str, most: int) -> None:
    await enforce_rate_limit(request.app.state.redis, f"{kind}:{user_id}", most, 60)


@router.get("", response_model=Documents)
async def documents(current: CurrentUser) -> Documents:
    return await service.documents(current.db, current.user.id)


@router.get("/{document_id}", response_model=Detail)
async def detail(document_id: uuid.UUID, current: CurrentUser) -> Detail:
    return await service.detail(current.db, current.user.id, document_id)


@router.post("/pack", response_model=Started, status_code=202)
async def start_pack(
    body: NewPack, request: Request, tasks: BackgroundTasks, current: CurrentUser
) -> Started:
    """Starts the application pack of a job. It is made after this answer is sent."""
    await _limit(request, current.user.id, "packs", PACKS_A_MINUTE)
    state = request.app.state
    document_id, run_id, new = await service.start_pack(
        current.db, current.user.id, body.job_id, body.tone
    )
    if new and run_id is not None:
        tasks.add_task(runner.run, state, current.user.id, run_id)
    return Started(document_id=document_id, run_id=run_id)


@router.post("/{document_id}/retry", response_model=Started, status_code=202)
async def retry(
    document_id: uuid.UUID, request: Request, tasks: BackgroundTasks, current: CurrentUser
) -> Started:
    """Tries a run that is waiting again ("Retry now")."""
    await _limit(request, current.user.id, "packs", PACKS_A_MINUTE)
    found = await service.document(current.db, current.user.id, document_id)
    if found.run_id is None:
        raise AppError("not_ready", "There is nothing to retry.", 409)
    await framework.ask_again(current.db, current.user.id, found.run_id)
    tasks.add_task(runner.run, request.app.state, current.user.id, found.run_id)
    return Started(document_id=found.id, run_id=found.run_id)


@router.post("", response_model=Started, status_code=201)
async def new_draft(
    body: NewDraft,
    request: Request,
    current: CurrentUser,
    key: IdempotencyKeyHeader = None,
) -> Started:
    """A cover note, referral ask, reply, note to a manager or negotiation email."""
    await _limit(request, current.user.id, "drafts", DRAFTS_A_MINUTE)
    state, user_id = request.app.state, current.user.id

    async def answer() -> Started:
        card = await pipeline.find(current.db, user_id, body.application_id)
        text, model = await drafts.write(
            state.sessions,
            gateway_for(state, user_id),
            user_id,
            body.kind,
            card.id,
            body.tone,
            body.context,
        )
        found = Document(
            id=uuid.uuid4(),
            user_id=user_id,
            kind=body.kind,
            job_id=card.job_id,
            application_id=card.id,
            title=drafts.TITLES[body.kind],
            tone=body.tone,
        )
        current.db.add(found)
        await current.db.flush()
        stored: dict[str, Any] = text.model_dump() | {"context": body.context}
        await service.add_version(current.db, user_id, found, stored, {}, "ai", model)
        return Started(document_id=found.id, run_id=None)

    return await once(current, key, body.model_dump(mode="json"), Started, answer)


@router.put("/{document_id}", response_model=Saved)
async def edit(document_id: uuid.UUID, body: Edit, current: CurrentUser) -> Saved:
    event = await service.edit(current.db, current.user.id, document_id, body.version, body.body)
    return Saved(event_id=event.id if event else None)


@router.post("/{document_id}/rewrite", response_model=Saved)
async def rewrite(
    document_id: uuid.UUID, body: Rewrite, request: Request, current: CurrentUser
) -> Saved:
    """Writes the draft again in another tone, as a new version (FR-129)."""
    await _limit(request, current.user.id, "drafts", DRAFTS_A_MINUTE)
    state, user_id = request.app.state, current.user.id
    found = await service.document(current.db, user_id, document_id)
    shown = await service.version_of(current.db, found)
    if shown is None or found.kind in ("resume", "note"):
        raise AppError("not_ready", "This draft cannot be rewritten.", 409)
    if shown.made_by == "you" and not body.replace_edits:
        raise AppError(
            "edited_by_you",
            "You changed this draft. Rewriting replaces your changes; earlier versions "
            "stay in history.",
            409,
        )
    if found.version != body.version:
        raise AppError(
            "conflict",
            "This was changed somewhere else. Reload to see the latest, then try again.",
            409,
        )
    if found.kind == "pack":
        assert found.job_id is not None  # noqa: S101  (a pack has a job)
        meter = Meter()
        tools = Tools(
            state.settings,
            state.sessions,
            user_id,
            found.run_id or found.id,
            gateway_for(state, user_id),
            meter,
        )
        known = await pack.load(tools, found.job_id)
        new_body, checks, model = await pack.make(tools, known, body.tone)
    else:
        assert found.application_id is not None  # noqa: S101  (a message has a card)
        context = str(shown.body.get("context", ""))
        text, model = await drafts.write(
            state.sessions,
            gateway_for(state, user_id),
            user_id,
            found.kind,
            found.application_id,
            body.tone,
            context,
        )
        new_body, checks = text.model_dump() | {"context": context}, {}
    async with state.sessions.begin() as db:
        await set_current_user(db, user_id)
        fresh = await service.target_row(db, user_id, document_id)
        number = await service.add_version(db, user_id, fresh, new_body, checks, "ai", model)
        event = await service.change(
            db,
            user_id,
            document_id,
            {"current": number, "status": "draft", "tone": body.tone},
            body.version,
        )
        return Saved(event_id=event.id if event else None)


@router.post("/{document_id}/approve", response_model=Saved)
async def approve(
    document_id: uuid.UUID,
    body: Versioned,
    request: Request,
    tasks: BackgroundTasks,
    current: CurrentUser,
) -> Saved:
    event, run_id = await service.approve(current.db, current.user.id, document_id, body.version)
    if run_id is not None:
        tasks.add_task(runner.finish_approved, request.app.state, current.user.id, run_id)
    return Saved(event_id=event.id if event else None)


@router.post("/{document_id}/sent", response_model=Saved)
async def sent(document_id: uuid.UUID, body: Versioned, current: CurrentUser) -> Saved:
    event = await service.mark_sent(current.db, current.user.id, document_id, body.version)
    return Saved(event_id=event.id if event else None)


@router.delete("/{document_id}", response_model=Saved)
async def delete(
    document_id: uuid.UUID, version: Annotated[int, Query()], current: CurrentUser
) -> Saved:
    event = await service.remove(current.db, current.user.id, document_id, version)
    return Saved(event_id=event.id if event else None)
