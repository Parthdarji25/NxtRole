"""Watching companies (FR-028, FR-029)."""

import uuid
from datetime import datetime, time

from sqlalchemy.ext.asyncio import AsyncSession

from app.companies import repository
from app.companies.detect import BoardAddress, read_board
from app.companies.schemas import AddWatch, ChangeWatch, Watch
from app.core.errors import AppError
from app.core.time import IST
from app.history import service as history
from app.history.models import Event
from app.history.snapshot import not_found
from app.sources.base import JsonGetter, SourceError

CHANGE = "company_watch"


def start_of_today(now: datetime | None = None) -> datetime:
    now = now or datetime.now(IST)
    return datetime.combine(now.astimezone(IST).date(), time.min, IST)


async def watches(
    db: AsyncSession, user_id: uuid.UUID, company_id: uuid.UUID | None = None
) -> list[Watch]:
    rows = await repository.watched(db, user_id, company_id)
    fresh = await repository.new_since(db, [c.id for _, c in rows], start_of_today())
    return [
        Watch(
            id=watch.id,
            company_id=company.id,
            name=company.name,
            careers_url=company.careers_url,
            feed_kind=company.feed_kind,
            alerts_on=watch.alerts_on,
            paused=watch.paused,
            last_checked_at=company.feed_checked_at,
            problem=company.feed_error,
            open_jobs=company.open_jobs,
            new_today=fresh.get(company.id, 0),
        )
        for watch, company in rows
    ]


async def add(
    db: AsyncSession, client: JsonGetter, user_id: uuid.UUID, wanted: AddWatch
) -> tuple[uuid.UUID, Event | None, bool]:
    """Returns the company, the history row, and whether its board should be fetched now."""
    if (wanted.feed_kind is None) != (wanted.feed_token is None):
        raise AppError("validation_error", "Say both the job feed and its name.", 422)
    company = None
    if wanted.feed_kind and wanted.feed_token:
        # Checked here as well: what the browser says is not taken on trust.
        try:
            await read_board(client, BoardAddress(wanted.feed_kind, wanted.feed_token), wanted.name)
        except SourceError as error:
            raise AppError("feed_unreadable", error.message, 422) from None
        company = await repository.by_feed(db, wanted.feed_kind, wanted.feed_token)
    if company is None:
        company = await repository.named(db, wanted.name)
        if wanted.feed_kind:
            company.feed_kind = wanted.feed_kind
            company.feed_token = wanted.feed_token
            company.feed_error = None
    if wanted.careers_url:
        company.careers_url = wanted.careers_url
    await db.flush()
    if await repository.watch_of(db, user_id, company.id):
        raise AppError("already_watching", "You already watch that company.", 409)
    event = await history.apply_change(
        db,
        user_id,
        CHANGE,
        company.id,
        {"watched": True, "alerts_on": True, "paused": False},
        expected_version=None,
    )
    return company.id, event, company.feed_kind is not None


async def change(
    db: AsyncSession, user_id: uuid.UUID, watch_id: uuid.UUID, wanted: ChangeWatch
) -> tuple[uuid.UUID, Event | None]:
    watch = await repository.watch(db, user_id, watch_id)
    if watch is None:
        raise not_found()
    values = {
        "watched": True,
        "alerts_on": watch.alerts_on if wanted.alerts_on is None else wanted.alerts_on,
        "paused": watch.paused if wanted.paused is None else wanted.paused,
    }
    company_id = watch.company_id
    event = await history.apply_change(
        db, user_id, CHANGE, company_id, values, expected_version=None
    )
    return company_id, event


async def remove(db: AsyncSession, user_id: uuid.UUID, watch_id: uuid.UUID) -> Event | None:
    watch = await repository.watch(db, user_id, watch_id)
    if watch is None:
        raise not_found()
    # An absent watch has the default switches, so Undo can tell that nothing changed since.
    return await history.apply_change(
        db,
        user_id,
        CHANGE,
        watch.company_id,
        {"watched": False, "alerts_on": True, "paused": False},
        expected_version=None,
    )
