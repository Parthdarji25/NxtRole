"""Chats: kept for 30 days, one answer at a time, paused while a change waits (FR-162)."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import State

from app.ai import about, prompts
from app.ai.factory import gateway_for
from app.ai.gateway import Gateway
from app.ai.models import ASK_SUMMARY
from app.ai.privacy import Identity
from app.chat import agent, propose, tools
from app.chat.models import Chat, ChatMessage
from app.chat.schemas import Card, ChatDetail, ChatOut, Decide, Message, SourceOut, Step, dump
from app.core.errors import AppError
from app.db.session import set_current_user
from app.history import service as history
from app.history.models import Event, Proposal
from app.history.snapshot import not_found

KEPT_FOR = timedelta(days=30)
MOST_CHATS = 50
# Messages given to the AI as they are; older ones are summarised.
RECENT = 4
LINE = 400
# Summarise once this much older text has not been summarised yet.
SUMMARISE_FROM = 1_500
# An answer cannot be written for longer than this; after it, "writing" means cut off.
WRITING_LIMIT = timedelta(minutes=3)
CUT_OFF = "This answer was cut off. Ask again."
TITLE = 60
SUMMARY_PROMPT = ("ask_summary", 1)

log = structlog.get_logger("nxtrole.ask")


class Summary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str


async def forget_old(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> None:
    await db.execute(
        delete(Chat).where(Chat.user_id == user_id, Chat.last_used_at < now - KEPT_FOR)
    )


async def chats(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> list[ChatOut]:
    await forget_old(db, user_id, now)
    rows = (
        await db.scalars(
            select(Chat)
            .where(Chat.user_id == user_id)
            .order_by(Chat.last_used_at.desc(), Chat.id)
            .limit(MOST_CHATS)
        )
    ).all()
    return [out(chat) for chat in rows]


def out(chat: Chat) -> ChatOut:
    return ChatOut(id=chat.id, title=chat.title or "New chat", last_used_at=chat.last_used_at)


async def one(db: AsyncSession, user_id: uuid.UUID, chat_id: uuid.UUID) -> Chat:
    statement = select(Chat).where(
        Chat.user_id == user_id,
        Chat.id == chat_id,
        Chat.last_used_at >= datetime.now(UTC) - KEPT_FOR,
    )
    found = (await db.scalars(statement)).one_or_none()
    if found is None:
        raise not_found()
    return found


async def create(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    chat = Chat(id=uuid.uuid4(), user_id=user_id)
    db.add(chat)
    await db.flush()
    return chat.id


async def remove(db: AsyncSession, user_id: uuid.UUID, chat_id: uuid.UUID) -> None:
    chat = await one(db, user_id, chat_id)
    await db.execute(delete(Chat).where(Chat.user_id == user_id, Chat.id == chat.id))


async def _messages(
    db: AsyncSession, user_id: uuid.UUID, chat_id: uuid.UUID
) -> Sequence[ChatMessage]:
    statement = (
        select(ChatMessage)
        .where(ChatMessage.user_id == user_id, ChatMessage.chat_id == chat_id)
        .order_by(ChatMessage.position)
    )
    return (await db.scalars(statement)).all()


async def _proposals(db: AsyncSession, rows: Sequence[ChatMessage]) -> dict[uuid.UUID, Proposal]:
    wanted = [row.proposal_id for row in rows if row.proposal_id]
    if not wanted:
        return {}
    found = (await db.scalars(select(Proposal).where(Proposal.id.in_(wanted)))).all()
    return {proposal.id: proposal for proposal in found}


def _card(row: ChatMessage, proposal: Proposal | None) -> Card | None:
    if proposal is None or not row.card:
        return None
    status = {"pending": "pending", "applied": "approved", "rejected": "rejected"}.get(
        proposal.status, "stale"
    )
    wanted = row.card.get("wanted", {})
    return Card(
        status=status,
        change=wanted.get("change", ""),
        title=row.card.get("title", ""),
        lines=row.card.get("lines", []),
        value=wanted.get("value", ""),
        date=wanted.get("date", ""),
        time=wanted.get("time", ""),
        event_id=row.card.get("event_id"),
    )


def message_out(row: ChatMessage, proposal: Proposal | None, now: datetime) -> Message:
    status, problem = row.status, row.problem
    if status == "writing" and now - row.created_at > WRITING_LIMIT:
        status, problem = "failed", CUT_OFF
    return Message(
        id=row.id,
        role=row.role,
        text=row.content,
        status=status,
        steps=[Step.model_validate(step) for step in row.steps],
        sources=[SourceOut.model_validate(source) for source in row.sources],
        card=_card(row, proposal),
        problem=problem,
        created_at=row.created_at,
    )


async def detail(
    db: AsyncSession, user_id: uuid.UUID, chat_id: uuid.UUID, now: datetime
) -> ChatDetail:
    chat = await one(db, user_id, chat_id)
    rows = await _messages(db, user_id, chat_id)
    made = await _proposals(db, rows)
    return ChatDetail(
        chat=out(chat),
        messages=[message_out(row, made.get(row.proposal_id or row.id), now) for row in rows],
    )


def _line(row: ChatMessage) -> str:
    who = "Me" if row.role == "user" else "NxtRole"
    words = agent.CITED.sub("", row.content)
    return f"{who}: {' '.join(words.split())[:LINE]}"


async def _history(
    state: State,
    gateway: Gateway,
    identity: Identity,
    user_id: uuid.UUID,
    chat_id: uuid.UUID,
) -> str:
    """The earlier messages in few words, so that a long chat still fits the limit."""
    async with state.sessions.begin() as db:
        await set_current_user(db, user_id)
        chat = await one(db, user_id, chat_id)
        rows = [row for row in await _messages(db, user_id, chat_id) if row.content]
        summary, covered = chat.summary, chat.summarised
    recent, older = rows[-RECENT:], rows[:-RECENT]
    waiting = [row for row in older if row.position > covered]
    if sum(len(row.content) for row in waiting) >= SUMMARISE_FROM:
        try:
            answer = await gateway.run(
                ASK_SUMMARY,
                prompts.load(*SUMMARY_PROMPT),
                {
                    "summary": summary or "None.",
                    "messages": "\n".join(_line(row) for row in waiting[-12:]),
                },
                Summary,
                identity=identity,
            )
        except AppError:
            # The chat goes on with what it has.
            waiting = waiting[-RECENT:]
        else:
            value = answer.value
            if answer.redaction is not None:
                value = Summary.model_validate(answer.redaction.restore(value.model_dump()))
            summary, covered, waiting = value.summary[:800], waiting[-1].position, []
            async with state.sessions.begin() as db:
                await set_current_user(db, user_id)
                chat = await one(db, user_id, chat_id)
                chat.summary, chat.summarised = summary, covered
    lines = [f"Summary: {summary}"] if summary else []
    lines += [_line(row) for row in [*waiting[-RECENT:], *recent]]
    return "\n".join(lines)


async def begin(
    db: AsyncSession, user_id: uuid.UUID, chat_id: uuid.UUID, text: str, now: datetime
) -> tuple[uuid.UUID, uuid.UUID]:
    """Saves the question and an empty answer. Refused while a change waits."""
    chat = await one(db, user_id, chat_id)
    rows = await _messages(db, user_id, chat_id)
    made = await _proposals(db, rows)
    if any(proposal.status == "pending" for proposal in made.values()):
        raise AppError(
            "waiting_for_you",
            "A suggested change is waiting. Approve or reject it, then carry on.",
            409,
        )
    question = ChatMessage(
        id=uuid.uuid4(), user_id=user_id, chat_id=chat_id, role="user", content=text
    )
    db.add(question)
    await db.flush()
    answer = ChatMessage(
        id=uuid.uuid4(), user_id=user_id, chat_id=chat_id, role="assistant", status="writing"
    )
    db.add(answer)
    chat.last_used_at = now
    if not chat.title:
        chat.title = " ".join(text.split())[:TITLE]
    await db.flush()
    return question.id, answer.id


async def _finish(
    state: State, user_id: uuid.UUID, message_id: uuid.UUID, values: dict[str, Any]
) -> Message | None:
    async with state.sessions.begin() as db:
        await set_current_user(db, user_id)
        row = await db.get(ChatMessage, message_id)
        if row is None:
            return None
        for name, value in values.items():
            setattr(row, name, value)
        await db.flush()
        made = await _proposals(db, [row])
        return message_out(row, made.get(row.proposal_id or row.id), datetime.now(UTC))


async def answer(
    state: State, user_id: uuid.UUID, chat_id: uuid.UUID, message_id: uuid.UUID, text: str
) -> AsyncIterator[dict[str, Any]]:
    """Events as the answer is made: "step", "text" and then "done" or "error". What was
    written is saved even when the reader stops it."""
    events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    written: list[str] = []
    turn: agent.Turn | None = None
    saved = False

    def values(status: str, problem: str = "") -> dict[str, Any]:
        words = agent.tidy("".join(written).strip())
        found: dict[str, Any] = {"content": words, "status": status, "problem": problem}
        if turn is not None:
            found |= {
                "steps": turn.steps,
                "sources": agent.cited(words, turn),
                "proposal_id": turn.proposal_id,
                "card": turn.card,
            }
        return found

    async def work() -> None:
        nonlocal turn
        gateway = gateway_for(state, user_id)
        async with state.sessions.begin() as db:
            await set_current_user(db, user_id)
            profile = await about.approved_profile(db, user_id)
            identity = await about.identity_of(db, user_id, profile)
        history_words = await _history(state, gateway, identity, user_id, chat_id)
        now = datetime.now(UTC)
        turn = agent.Turn(
            sessions=state.sessions,
            gateway=gateway,
            embedder=state.embedder,
            user_id=user_id,
            identity=identity,
            question=text,
            history=history_words,
            now=now,
            context=tools.Context(db, user_id, state.embedder, now),
        )
        await agent.gather(turn, events.put)
        async for piece in agent.write(turn):
            written.append(piece)
            await events.put({"type": "text", "delta": piece})

    task = asyncio.create_task(work())
    task.add_done_callback(lambda _: events.put_nowait(None))
    try:
        while (event := await events.get()) is not None:
            yield event
        error = task.exception()
        if error is None:
            assert turn is not None  # noqa: S101  (the work finished)
            extra = agent.unproven(agent.tidy("".join(written)), turn)
            problem = (
                f"Check these numbers, which NxtRole’s records do not state: {', '.join(extra)}."
                if extra
                else ""
            )
            message = await _finish(state, user_id, message_id, values("done", problem))
            saved = True
            if message is not None:
                yield {"type": "done", "message": dump(message)}
            return
        if isinstance(error, AppError):
            problem = error.message
        else:
            # Only the kind of error: a message could hold personal text.
            log.error("ask_failed", error_type=type(error).__name__)
            problem = "Something went wrong while answering. Please try again."
        message = await _finish(state, user_id, message_id, values("failed", problem))
        saved = True
        if message is not None:
            yield {"type": "error", "message": dump(message)}
    finally:
        if not saved:
            task.cancel()
            # The reader stopped it: keep what was written. Shielded, so that the stop
            # itself does not interrupt the saving.
            await asyncio.shield(_finish(state, user_id, message_id, values("stopped")))


async def decide(
    db: AsyncSession,
    user_id: uuid.UUID,
    chat_id: uuid.UUID,
    message_id: uuid.UUID,
    body: Decide,
    now: datetime,
) -> tuple[Event | None, Message]:
    """Approves (perhaps edited) or rejects the change on a message."""
    await one(db, user_id, chat_id)
    row = (
        await db.scalars(
            select(ChatMessage).where(
                ChatMessage.user_id == user_id,
                ChatMessage.chat_id == chat_id,
                ChatMessage.id == message_id,
            )
        )
    ).one_or_none()
    if row is None or row.proposal_id is None:
        raise not_found()
    event = None
    if body.decision == "reject":
        proposal = await history.reject(db, user_id, row.proposal_id)
    else:
        edits = body.model_dump(include={"value", "date", "time"}, exclude_none=True)
        payload = None
        if edits:
            wanted = dict(row.card.get("wanted", {})) | edits
            application_id = wanted.get("application_id")
            built = await propose.build(
                db,
                user_id,
                propose.Wanted(
                    **{
                        **wanted,
                        "application_id": uuid.UUID(application_id) if application_id else None,
                    }
                ),
                now,
            )
            # A new to-do gets a new id each time it is built: keep the one proposed.
            payload = built.payload
            row.card = {**row.card, "wanted": wanted, "title": built.title, "lines": built.lines}
        proposal, event = await history.approve(db, user_id, row.proposal_id, payload)
        row.card = {**row.card, "event_id": str(event.id) if event else None}
    await db.flush()
    return event, message_out(row, proposal, now)
