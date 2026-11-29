"""The agent log: recent runs and when the next one is due (FR-032, FR-086)."""

import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import func, select

from app.ai.budget import Budget
from app.ai.usage import Status, ai_status
from app.core.deps import CurrentUser
from app.core.time import IST
from app.history.snapshot import not_found
from app.matching.models import JobScore
from app.worker import runs
from app.worker.run_models import AgentRun

router = APIRouter(tags=["runs"])

# The schedule (D-030, D-040): the morning run, then hourly from 07:00 to 21:00 IST.
MORNING = time(5, 30)
HOURLY = [time(hour, 0) for hour in range(7, 22)]


class Run(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    counts: dict[str, Any]
    problem: str | None


class Next(BaseModel):
    kind: str
    at: datetime


class Runs(BaseModel):
    items: list[Run]
    next: Next


class AiNow(BaseModel):
    status: Status
    # Scores waiting for the AI.
    waiting: int


def next_run(now: datetime) -> Next:
    local = now.astimezone(IST)
    slots = [("morning", MORNING), *(("radar", slot) for slot in HOURLY)]
    for day in (local.date(), local.date() + timedelta(days=1)):
        for kind, slot in slots:
            at = datetime.combine(day, slot, IST)
            if at > local:
                return Next(kind=kind, at=at)
    raise AssertionError("tomorrow always has a run")


def _out(run: AgentRun) -> Run:
    return Run(
        id=run.id,
        kind=run.kind,
        status=run.status,
        started_at=run.created_at,
        finished_at=run.finished_at,
        counts=run.counts,
        problem=run.problem,
    )


@router.get("/api/runs", response_model=Runs)
async def latest(current: CurrentUser) -> Runs:
    found = await runs.latest(current.db, current.user.id)
    return Runs(items=[_out(run) for run in found], next=next_run(datetime.now(UTC)))


@router.get("/api/runs/{run_id}", response_model=Run)
async def one(run_id: uuid.UUID, current: CurrentUser) -> Run:
    found = await runs.one(current.db, current.user.id, run_id)
    if found is None:
        raise not_found()
    return _out(found)


@router.get("/api/settings/ai-status", response_model=AiNow)
async def ai_now(request: Request, current: CurrentUser) -> AiNow:
    settings = request.app.state.settings
    waiting = await current.db.scalar(
        select(func.count()).where(JobScore.user_id == current.user.id, JobScore.score.is_(None))
    )
    return AiNow(
        status=await ai_status(Budget(request.app.state.redis, settings), settings),
        waiting=int(waiting or 0),
    )
