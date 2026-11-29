"""The Gmail script: Settings, the emails that wait for the owner, and the webhook it
posts to (FR-184 to FR-191)."""

import json
import re
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, select, update

from app.applications import board
from app.applications import service as pipeline
from app.core.body_limit import Allowance
from app.core.client_ip import client_ip
from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.db.session import set_current_user
from app.history.models import Proposal
from app.history.snapshot import not_found
from app.integrations.calendar import sync as calendar
from app.integrations.gmail import keys, process
from app.integrations.models import InboundEmail, IntegrationKey
from app.user_settings import agents as agent_settings

WEBHOOK = "/api/webhooks/gmail"
MOST_BYTES = 300_000
MOST_EMAILS = 20
CALLS_AN_HOUR = 120
# From one address, signed or not: Google runs many people's scripts from shared addresses.
ADDRESS_CALLS_AN_HOUR = 1_000
# A Gmail search that finds nothing, while the inbox agent is switched off.
OFF_QUERY = "label:nxtrole-switched-off"
EMAILS_SHOWN = 20
UPLOADS = Allowance("POST", re.compile(WEBHOOK), MOST_BYTES, "Too much at once.")

router = APIRouter(tags=["integrations"])


class EmailIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: Annotated[str, Field(min_length=1, max_length=200)]
    from_domain: Annotated[str, Field(min_length=1, max_length=253)]
    subject: Annotated[str, Field(max_length=300)] = ""
    received_at: datetime
    text: Annotated[str, Field(max_length=20_000)] = ""


class Sent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ping: bool = False
    emails: Annotated[list[EmailIn], Field(max_length=MOST_EMAILS)] = []


class Received(BaseModel):
    ok: bool
    processed: int
    # The Gmail search the script should run next.
    query: str


class Choice(BaseModel):
    id: uuid.UUID
    company: str
    role: str


class EmailOut(BaseModel):
    id: uuid.UUID
    sender_domain: str
    subject: str
    received_at: datetime
    classification: str
    action: str
    note: str
    application_id: uuid.UUID | None
    proposal_id: uuid.UUID | None
    # "pending" while the suggestion waits.
    proposal_status: str | None
    handled: bool
    choices: list[Choice]


class Status(BaseModel):
    connected: bool
    set_up: bool
    created_at: datetime | None
    last_seen_at: datetime | None
    last_email_at: datetime | None
    last_count: int
    emails: list[EmailOut]


class Script(BaseModel):
    # Holds the key: shown this once.
    script: str
    manifest: str


class Choose(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_id: uuid.UUID


async def emails_of(
    current: CurrentUser, application_id: uuid.UUID | None = None
) -> list[EmailOut]:
    db, user_id = current.db, current.user.id
    statement = select(InboundEmail).where(InboundEmail.user_id == user_id)
    if application_id is not None:
        statement = statement.where(InboundEmail.application_id == application_id)
    rows = (
        await db.scalars(
            statement.order_by(InboundEmail.received_at.desc(), InboundEmail.id).limit(EMAILS_SHOWN)
        )
    ).all()
    proposals = {
        proposal.id: proposal.status
        for proposal in (
            await db.scalars(
                select(Proposal).where(
                    Proposal.id.in_([r.proposal_id for r in rows if r.proposal_id])
                )
            )
        ).all()
    }
    wanted = {uuid.UUID(c) for row in rows for c in row.candidates}
    cards = [c for c in await pipeline.shown(db, user_id) if c.id in wanted]
    places = await board.places(db, [c.job_id for c in cards])
    names = {
        c.id: Choice(id=c.id, company=places[c.job_id].company, role=places[c.job_id].title)
        for c in cards
        if c.job_id in places
    }
    return [
        EmailOut(
            id=row.id,
            sender_domain=row.sender_domain,
            subject=row.subject,
            received_at=row.received_at,
            classification=row.classification,
            action=row.action,
            note=row.note,
            application_id=row.application_id,
            proposal_id=row.proposal_id,
            proposal_status=proposals.get(row.proposal_id) if row.proposal_id else None,
            handled=row.handled,
            choices=[names[i] for c in row.candidates if (i := uuid.UUID(c)) in names],
        )
        for row in rows
    ]


@router.get("/api/integrations/gmail", response_model=Status)
async def status(current: CurrentUser, application_id: uuid.UUID | None = None) -> Status:
    found = await keys.live(current.db, current.user.id)
    return Status(
        connected=found is not None and found.last_seen_at is not None,
        set_up=found is not None,
        created_at=found.created_at if found else None,
        last_seen_at=found.last_seen_at if found else None,
        last_email_at=found.last_email_at if found else None,
        last_count=found.last_count if found else 0,
        emails=await emails_of(current, application_id),
    )


@router.post("/api/integrations/gmail/key", response_model=Script, status_code=201)
async def new_key(request: Request, current: CurrentUser) -> Script:
    await enforce_rate_limit(request.app.state.redis, f"gmailkey:{current.user.id}", 10, 3600)
    script = await keys.new(current.db, request.app.state.settings, current.user.id)
    return Script(script=script, manifest=keys.manifest())


@router.delete("/api/integrations/gmail", status_code=204)
async def disconnect(current: CurrentUser) -> Response:
    await keys.revoke(current.db, current.user.id)
    await current.db.execute(delete(InboundEmail).where(InboundEmail.user_id == current.user.id))
    return Response(status_code=204)


async def _row(current: CurrentUser, email_id: uuid.UUID) -> InboundEmail:
    row = await current.db.get(InboundEmail, email_id)
    if row is None or row.user_id != current.user.id:
        raise not_found()
    return row


@router.post("/api/integrations/gmail/emails/{email_id}/choose", status_code=204)
async def choose(email_id: uuid.UUID, body: Choose, current: CurrentUser) -> Response:
    """Which application an unclear email is about. It only ever makes a suggestion."""
    row = await _row(current, email_id)
    if str(body.application_id) not in row.candidates:
        raise AppError("validation_error", "Choose one of the applications listed.", 422)
    card = await pipeline.find(current.db, current.user.id, body.application_id)
    row.application_id, row.candidates = card.id, []
    await process.suggest(
        current.db, current.user.id, row.id, card, row.classification, datetime.now(UTC)
    )
    return Response(status_code=204)


@router.post("/api/integrations/gmail/emails/{email_id}/done", status_code=204)
async def done(email_id: uuid.UUID, current: CurrentUser) -> Response:
    row = await _row(current, email_id)
    row.handled = True
    return Response(status_code=204)


@router.post(WEBHOOK, response_model=Received, status_code=202)
async def webhook(request: Request, tasks: BackgroundTasks) -> Received:
    state = request.app.state
    # Before the signature is looked up, so that guessing costs the guesser, not the database.
    address = client_ip(request, state.settings.trusted_proxy_count)
    await enforce_rate_limit(state.redis, f"gmail-ip:{address}", ADDRESS_CALLS_AN_HOUR, 3600)
    body = await request.body()
    now = datetime.now(UTC)
    key_row, user_id = await keys.verify(
        state.sessions,
        state.settings,
        request.headers.get("x-nxtrole-key", ""),
        request.headers.get("x-nxtrole-time", ""),
        request.headers.get("x-nxtrole-signature", ""),
        body,
        now,
    )
    await enforce_rate_limit(state.redis, f"gmail:{key_row}", CALLS_AN_HOUR, 3600)
    try:
        sent = Sent.model_validate(json.loads(body))
    except (ValueError, ValidationError):
        raise AppError(
            "validation_error", "The request is not in the expected shape.", 422
        ) from None
    async with state.sessions.begin() as db:
        await set_current_user(db, user_id)
        inbox = (await agent_settings.current_values(db, user_id)).inbox
    processed = 0
    # While switched off, emails are left unread: nothing about them is kept.
    for email in sent.emails if inbox else []:
        outcome = await process.process(
            state.sessions,
            user_id,
            process.Email(
                email.message_id,
                email.from_domain.casefold(),
                email.subject,
                email.text,
                email.received_at,
            ),
            now,
        )
        processed += outcome != "duplicate"
    async with state.sessions.begin() as db:
        await set_current_user(db, user_id)
        values: dict[str, object] = {"last_seen_at": now}
        if sent.emails:
            values |= {"last_email_at": now, "last_count": processed}
        await db.execute(
            update(IntegrationKey).where(IntegrationKey.id == key_row).values(**values)
        )
        query = await keys.search_query(db, user_id) if inbox else OFF_QUERY
    if processed:
        tasks.add_task(calendar.sync_for, state, user_id)
    return Received(ok=True, processed=processed, query=query)
