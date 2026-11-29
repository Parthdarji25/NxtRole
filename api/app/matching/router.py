"""Search, one job's score, and how the scoring test went."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.evals import scoring
from app.jobs import listing, service
from app.jobs.models import Job
from app.jobs.schemas import Fit, Trust
from app.matching.models import EvalLabel, EvalRun, JobScore
from app.matching.score import example_labels
from app.matching.search import companies_named
from app.matching.search import search as find_jobs
from app.notes import index as notes

SEARCHES_A_MINUTE = 60

router = APIRouter(tags=["matching"])


class SearchJob(BaseModel):
    id: uuid.UUID
    title: str
    company: str
    city: str | None
    remote_type: str
    salary_text: str | None
    trust: Trust | None
    score: int | None


class SearchNote(BaseModel):
    # "card" (notes on a pipeline card) or "interview" (the interview log).
    kind: str
    source_id: uuid.UUID
    company: str
    role: str
    snippet: str
    href: str


class SearchCompany(BaseModel):
    id: uuid.UUID
    name: str
    open_jobs: int


class SearchResults(BaseModel):
    jobs: list[SearchJob]
    companies: list[SearchCompany]
    notes: list[SearchNote]
    # False while the local model cannot be used: only the words were searched.
    by_meaning: bool


class LastRun(BaseModel):
    ran_at: datetime
    compared: int
    agreed: int
    passed: bool | None


class Evals(BaseModel):
    labels: int
    # Shown to the AI as examples, so not counted by the test.
    examples: int
    needed: int
    passing_percent: int
    last: LastRun | None
    # Jobs scored in total.
    scored: int
    waiting: int


@router.get("/api/search", response_model=SearchResults)
async def search(
    request: Request,
    current: CurrentUser,
    q: Annotated[str, Query(min_length=2, max_length=100)],
) -> SearchResults:
    words = " ".join(q.split())
    if len(words) < 2:
        raise AppError("validation_error", "Type at least two letters to search.", 422)
    app = request.app.state
    await enforce_rate_limit(app.redis, f"search:{current.user.id}", SEARCHES_A_MINUTE, 60)
    found = await find_jobs(current.db, app.embedder, current.user.id, words)
    rows = {}
    if found.ids:
        statement = listing.base(current.user.id).where(Job.id.in_(found.ids))
        for result in (await current.db.execute(statement)).all():
            read = listing.Row(*result)
            rows[read.job.id] = read
    return SearchResults(
        jobs=[
            SearchJob(
                id=row.job.id,
                title=row.job.title,
                company=row.company,
                city=row.job.city,
                remote_type=row.job.remote_type,
                salary_text=row.job.salary_text,
                trust=service.trust_of(row.check),
                score=row.score,
            )
            for job_id in found.ids
            if (row := rows.get(job_id)) is not None
        ],
        companies=[
            SearchCompany(id=company_id, name=name, open_jobs=count)
            for company_id, name, count in await companies_named(current.db, current.user.id, words)
        ],
        notes=[
            SearchNote(**note.__dict__, href=note.href)
            for note in await notes.search(current.db, app.embedder, current.user.id, words)
        ],
        by_meaning=found.by_meaning,
    )


@router.get("/api/jobs/{job_id}/score", response_model=Fit)
async def score(job_id: uuid.UUID, current: CurrentUser) -> Fit:
    return (await service.detail(current.db, current.user.id, job_id)).fit


@router.get("/api/settings/evals", response_model=Evals)
async def evals(current: CurrentUser) -> Evals:
    db, user_id = current.db, current.user.id
    labels = await db.scalar(
        select(func.count()).select_from(EvalLabel).where(EvalLabel.user_id == user_id)
    )
    examples = len(await example_labels(db, user_id))
    last = (
        await db.scalars(
            select(EvalRun)
            .where(EvalRun.user_id == user_id, EvalRun.kind == scoring.KIND)
            .order_by(EvalRun.created_at.desc())
            .limit(1)
        )
    ).first()
    scored, waiting = (
        await db.execute(
            select(
                func.count(JobScore.score),
                func.count().filter(JobScore.score.is_(None)),
            ).where(JobScore.user_id == user_id)
        )
    ).one()
    counted = (labels or 0) - examples
    return Evals(
        labels=labels or 0,
        examples=examples,
        needed=max(0, scoring.LABELS_NEEDED - counted),
        passing_percent=round(scoring.PASSING * 100),
        last=LastRun(
            ran_at=last.created_at,
            compared=last.compared,
            agreed=last.agreed,
            passed=last.passed,
        )
        if last
        else None,
        scored=scored,
        waiting=waiting,
    )
