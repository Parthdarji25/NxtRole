"""Keeps the calendar like the pipeline (J13, FR-192, FR-193).

Every sync compares the interview rounds with the events made for them, and adds, changes
or removes only what differs. Undoing a change in NxtRole therefore undoes it in the
calendar at the next sync. Google being down never affects the pipeline.
"""

import contextlib
import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import structlog
from fastapi import BackgroundTasks, Request
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.datastructures import State

from app.applications import board, words
from app.applications import service as pipeline
from app.applications.values import Round
from app.config import Settings
from app.core.deps import CurrentUser
from app.db.session import set_current_user
from app.history.models import Event
from app.integrations import secrets
from app.integrations.calendar import google
from app.integrations.models import CalendarEvent, OauthConnection
from app.observability.breaker import Breaker

PROVIDER = "google_calendar"
LENGTH = timedelta(hours=1)
# Rounds older than this are history and are left as they are.
PAST = timedelta(days=1)
RECONNECT = "Google asked to connect again. Your pipeline is unaffected."

log = structlog.get_logger("nxtrole.calendar")
breaker = Breaker()


@dataclass(frozen=True)
class Wanted:
    application_id: uuid.UUID
    round_id: uuid.UUID
    body: dict[str, Any]

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(self.body, sort_keys=True).encode()).hexdigest()


def event_body(company: str, role: str, each: Round) -> dict[str, Any]:
    start = datetime.combine(each.date, datetime.strptime(each.time, "%H:%M").time())
    end = start + LENGTH
    return {
        "summary": f"Interview: {company} ({words.ROUND_NAMES[each.kind]})",
        "description": f"{role}. Added by NxtRole.",
        "start": {"dateTime": start.isoformat(), "timeZone": each.tz},
        "end": {"dateTime": end.isoformat(), "timeZone": each.tz},
    }


async def _plan(
    db: AsyncSession, user_id: uuid.UUID, now: datetime
) -> tuple[dict[uuid.UUID, Wanted], set[uuid.UUID]]:
    """The events there should be, and the rounds that are finished and keep theirs."""
    cards = await pipeline.shown(db, user_id)
    places = await board.places(db, [c.job_id for c in cards])
    wanted: dict[uuid.UUID, Wanted] = {}
    finished: set[uuid.UUID] = set()
    for card in cards:
        place = places.get(card.job_id)
        for raw in card.rounds:
            each = Round.model_validate(raw)
            if each.status == "done":
                finished.add(each.id)
                continue
            if (
                place is None
                or card.stage == "closed"
                or each.status not in board.LIVE
                or words.starts_at(each) < now - PAST
            ):
                continue
            wanted[each.id] = Wanted(card.id, each.id, event_body(place.company, place.title, each))
    return wanted, finished


def _history(user_id: uuid.UUID, application_id: uuid.UUID, what: str) -> Event:
    return Event(
        user_id=user_id,
        actor="calendar",
        action=f"calendar.{what}",
        target_type="calendar",
        target_id=application_id,
    )


async def connection_of(db: AsyncSession, user_id: uuid.UUID) -> OauthConnection | None:
    statement = select(OauthConnection).where(
        OauthConnection.user_id == user_id, OauthConnection.provider == PROVIDER
    )
    return (await db.scalars(statement)).first()


async def sync(
    sessions: async_sessionmaker[AsyncSession],
    settings: Settings,
    client: httpx.AsyncClient,
    user_id: uuid.UUID,
    now: datetime | None = None,
) -> int:
    """How many events were added, changed or removed."""
    now = now or datetime.now(UTC)
    if not google.set_up(settings) or not breaker.allows():
        return 0
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        connection = await connection_of(db, user_id)
        if connection is None or connection.status != "connected":
            return 0
        refresh = secrets.decrypt(settings, connection.refresh_token_encrypted)
        wanted, finished = await _plan(db, user_id, now)
        made = {
            row.round_id: row
            for row in (
                await db.scalars(select(CalendarEvent).where(CalendarEvent.user_id == user_id))
            ).all()
        }
    changes = 0
    problem = ""
    status = "connected"
    try:
        token = await google.access_token(client, settings, refresh)
        for round_id, want in wanted.items():
            row = made.get(round_id)
            if row is not None and row.fingerprint == want.fingerprint:
                continue
            what = "added"
            if row is None:
                event_id = await google.event(client, token, "POST", body=want.body)
            else:
                try:
                    event_id = await google.event(client, token, "PATCH", row.event_id, want.body)
                    what = "changed"
                except google.Gone:
                    event_id = await google.event(client, token, "POST", body=want.body)
            async with sessions.begin() as db:
                await set_current_user(db, user_id)
                await db.execute(
                    delete(CalendarEvent).where(
                        CalendarEvent.user_id == user_id, CalendarEvent.round_id == round_id
                    )
                )
                db.add(
                    CalendarEvent(
                        user_id=user_id,
                        application_id=want.application_id,
                        round_id=round_id,
                        event_id=event_id,
                        fingerprint=want.fingerprint,
                    )
                )
                db.add(_history(user_id, want.application_id, what))
            changes += 1
        for round_id, row in made.items():
            if round_id in wanted or round_id in finished:
                continue
            with contextlib.suppress(google.Gone):
                await google.event(client, token, "DELETE", row.event_id)
            async with sessions.begin() as db:
                await set_current_user(db, user_id)
                await db.execute(
                    delete(CalendarEvent).where(
                        CalendarEvent.user_id == user_id, CalendarEvent.round_id == round_id
                    )
                )
                db.add(_history(user_id, row.application_id, "removed"))
            changes += 1
        breaker.succeeded()
    except google.Reconnect:
        status, problem = "needs_reconnect", RECONNECT
    except google.Unavailable as error:
        breaker.failed()
        problem = "Google Calendar could not be reached. It is tried again later."
        log.warning("calendar_unavailable", reason=str(error))
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        connection = await connection_of(db, user_id)
        if connection is not None:
            connection.status, connection.problem = status, problem
            if not problem:
                connection.synced_at = now
    return changes


async def sync_for(state: State, user_id: uuid.UUID) -> None:
    """After a change: never fails what came before it."""
    try:
        await sync(state.sessions, state.settings, state.google, user_id)
    except Exception as error:
        log.error("calendar_sync_failed", error_type=type(error).__name__)


async def after_change(request: Request, tasks: BackgroundTasks, current: CurrentUser) -> None:
    """For routes that may change an interview: the calendar follows, after the answer."""
    if request.method != "GET":
        tasks.add_task(sync_for, request.app.state, current.user.id)
