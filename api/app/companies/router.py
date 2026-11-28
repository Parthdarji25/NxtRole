"""Watched companies under /api/company-watches."""

import uuid

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel

from app.companies import repository, service
from app.companies.detect import FoundBoard, detect
from app.companies.schemas import AddWatch, ChangeWatch, FindCompany, Watches, WatchSaved
from app.core.deps import CurrentUser
from app.core.rate_limit import enforce_rate_limit
from app.jobs.fetch import run_fetch

router = APIRouter(prefix="/api/company-watches", tags=["companies"])

SEARCHES_A_MINUTE = 10


class Found(BaseModel):
    name: str
    # The board is already listed under this name, which adding it again keeps.
    name_fixed: bool
    careers_url: str | None
    # What was done, in words.
    steps: list[str]
    # null: no public job feed.
    feed: FoundBoard | None


@router.get("", response_model=Watches)
async def watches(current: CurrentUser) -> Watches:
    return Watches(items=await service.watches(current.db, current.user.id))


@router.post("/find", response_model=Found)
async def find(body: FindCompany, request: Request, current: CurrentUser) -> Found:
    """Looks for the company's public job board. Nothing is saved (FR-028)."""
    app = request.app.state
    await enforce_rate_limit(app.redis, f"find-company:{current.user.id}", SEARCHES_A_MINUTE, 60)
    result = await detect(app.source_client, body.name_or_url, fetch_page=app.fetch_page)
    board = result.found
    known = await repository.by_feed(current.db, board.kind, board.token) if board else None
    return Found(
        name=known.name if known else result.name,
        name_fixed=known is not None,
        careers_url=result.careers_url,
        steps=result.steps,
        feed=result.found,
    )


@router.post("", response_model=WatchSaved, status_code=201)
async def add(
    body: AddWatch, request: Request, tasks: BackgroundTasks, current: CurrentUser
) -> WatchSaved:
    app = request.app.state
    # Adding reads the board to check it, so it is limited like looking is.
    await enforce_rate_limit(app.redis, f"add-company:{current.user.id}", SEARCHES_A_MINUTE, 60)
    company_id, event, readable = await service.add(
        current.db, app.source_client, current.user.id, body
    )
    if readable:
        # Its jobs are read once the watch is saved, after this answer is sent.
        tasks.add_task(
            run_fetch,
            app.sessions,
            app.source_client,
            company_id=company_id,
            embedder=app.embedder,
        )
    [watch] = await service.watches(current.db, current.user.id, company_id)
    return WatchSaved(watch=watch, event_id=event.id if event else None)


@router.patch("/{watch_id}", response_model=WatchSaved)
async def change(watch_id: uuid.UUID, body: ChangeWatch, current: CurrentUser) -> WatchSaved:
    company_id, event = await service.change(current.db, current.user.id, watch_id, body)
    [watch] = await service.watches(current.db, current.user.id, company_id)
    return WatchSaved(watch=watch, event_id=event.id if event else None)


@router.delete("/{watch_id}", response_model=WatchSaved)
async def remove(watch_id: uuid.UUID, current: CurrentUser) -> WatchSaved:
    """Stops watching. The company's jobs stay, and the removal can be undone."""
    event = await service.remove(current.db, current.user.id, watch_id)
    return WatchSaved(watch=None, event_id=event.id if event else None)
