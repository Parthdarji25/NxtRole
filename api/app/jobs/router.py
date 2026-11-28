"""Jobs under /api/jobs."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.core.deps import CurrentUser
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit
from app.core.rate_limit import enforce_rate_limit
from app.jobs import listing, manual, service, state
from app.jobs.schemas import (
    AddedJob,
    AddJob,
    ChangeState,
    FromLink,
    HiddenSimilar,
    JobDetail,
    JobList,
    Link,
    StateSaved,
    TrustReportIn,
)

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

LINKS_A_MINUTE = 10


@router.get("", response_model=JobList)
async def jobs(
    current: CurrentUser,
    segment: listing.Segment = "all",
    sort: listing.Sort = "newest",
    posted_within: Annotated[int | None, Query()] = None,
    remote: bool = False,
    company_id: uuid.UUID | None = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> JobList:
    # Only the periods the screen offers.
    within = posted_within if posted_within in (1, 3, 7, 30) else None
    filters = listing.Filters(segment, sort, within, remote, company_id)
    return await service.jobs(current.db, current.user.id, filters, limit, cursor)


@router.post("", response_model=AddedJob, status_code=201)
async def add(body: AddJob, current: CurrentUser) -> AddedJob:
    """A job the owner adds by hand: only they see it."""
    job = await manual.add(current.db, current.user.id, body)
    return AddedJob(job_id=job.id)


@router.post("/from-link", response_model=FromLink)
async def from_link(body: Link, request: Request, current: CurrentUser) -> FromLink:
    """Reads a public careers or job board link. Nothing is saved."""
    app = request.app.state
    await enforce_rate_limit(app.redis, f"from-link:{current.user.id}", LINKS_A_MINUTE, 60)
    fields, filled_from = await manual.read_link(
        app.source_client, body.url, fetch_page=app.fetch_page
    )
    return FromLink(fields=fields, filled_from=filled_from)


@router.get("/{job_id}", response_model=JobDetail)
async def job(job_id: uuid.UUID, current: CurrentUser) -> JobDetail:
    return await service.detail(current.db, current.user.id, job_id)


@router.put("/{job_id}/state", response_model=StateSaved)
async def change_state(job_id: uuid.UUID, body: ChangeState, current: CurrentUser) -> StateSaved:
    event = await service.change_state(current.db, current.user.id, job_id, body)
    return StateSaved(
        state=await state.of(current.db, current.user.id, job_id),
        event_id=event.id if event else None,
    )


@router.post("/{job_id}/keep", response_model=StateSaved)
async def keep(job_id: uuid.UUID, current: CurrentUser) -> StateSaved:
    event = await service.keep(current.db, current.user.id, job_id)
    return StateSaved(
        state=await state.of(current.db, current.user.id, job_id),
        event_id=event.id if event else None,
    )


@router.post("/{job_id}/hide-similar", response_model=HiddenSimilar)
async def hide_similar(job_id: uuid.UUID, current: CurrentUser) -> HiddenSimilar:
    return await service.hide_similar(current.db, current.user.id, job_id)


@router.post("/{job_id}/trust-report", status_code=204)
async def trust_report(job_id: uuid.UUID, body: TrustReportIn, current: CurrentUser) -> None:
    await service.report(current.db, current.user.id, job_id, body)
