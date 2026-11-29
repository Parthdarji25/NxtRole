"""The health of the job sources under /api/sources (FR-031, FR-032)."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.history.snapshot import not_found
from app.jobs.fetch import ADAPTERS, run_fetch
from app.sources.models import Source

router = APIRouter(prefix="/api/sources", tags=["sources"])

# A source just read is not read again at once.
RETRY_GAP = timedelta(seconds=60)


class SourceOut(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    status: str
    last_run_at: datetime | None
    last_ok_at: datetime | None
    # Why it is paused, in words.
    problem: str | None
    next_retry_at: datetime | None
    # Jobs read and boards that failed at the last run.
    last_run_jobs: int | None
    last_run_errors: int | None


class Sources(BaseModel):
    items: list[SourceOut]


@router.get("", response_model=Sources)
async def sources(current: CurrentUser) -> Sources:
    statement = select(Source).where(Source.kind.in_(list(ADAPTERS))).order_by(Source.name)
    return Sources(
        items=[
            SourceOut(
                id=source.id,
                kind=source.kind,
                name=source.name,
                status=source.status,
                last_run_at=source.last_run_at,
                last_ok_at=source.last_ok_at,
                problem=source.last_error,
                next_retry_at=source.next_retry_at,
                last_run_jobs=source.last_run_jobs,
                last_run_errors=source.last_run_errors,
            )
            for source in await current.db.scalars(statement)
        ]
    )


@router.post("/{source_id}/retry", status_code=204)
async def retry(
    source_id: uuid.UUID, request: Request, tasks: BackgroundTasks, current: CurrentUser
) -> None:
    """ "Retry now": reads this source's watched boards after the answer is sent."""
    source = await current.db.get(Source, source_id)
    if source is None or source.kind not in ADAPTERS:
        raise not_found()
    if source.last_run_at and datetime.now(UTC) - source.last_run_at < RETRY_GAP:
        raise AppError("rate_limited", "That was just tried. Wait a minute.", status_code=429)
    app = request.app.state
    # A run takes a while to record itself, so presses are also counted.
    await enforce_rate_limit(app.redis, f"source-retry:{source.id}", 1, 60)
    tasks.add_task(
        run_fetch, app.sessions, app.source_client, kind=source.kind, embedder=app.embedder
    )
