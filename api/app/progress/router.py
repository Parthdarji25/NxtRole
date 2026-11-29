"""Progress, the coach, the interview log, the learning plan and tasks, under /api."""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request

from app.ai.factory import gateway_for
from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.idempotency import IdempotencyKeyHeader
from app.core.once import once
from app.core.rate_limit import enforce_rate_limit
from app.db.session import set_current_user
from app.history import service as history
from app.progress import coach, interviews, learn
from app.progress.schemas import (
    Coach,
    Drafted,
    Learn,
    LogChange,
    Logs,
    LogSaved,
    NewLog,
    Overview,
    Planned,
    PlanSkill,
    QuestionChange,
    Saved,
    TaskDone,
)
from app.tasks import service as tasks

router = APIRouter(prefix="/api", tags=["progress"])

DRAFTS_A_MINUTE = 5
# The periods the screen offers.
Period = Literal[30, 90]


@router.get("/progress/overview", response_model=Overview)
async def overview(current: CurrentUser, days: Annotated[int, Query()] = 30) -> Overview:
    if days not in (30, 90):
        raise AppError("validation_error", "Choose 30 or 90 days.", 422)
    return await coach.overview(current.db, current.user.id, days, datetime.now(UTC))


@router.get("/progress/coach", response_model=Coach)
async def weekly(current: CurrentUser) -> Coach:
    return await coach.coach(current.db, current.user.id, datetime.now(UTC))


@router.post("/progress/coach/words", response_model=Coach)
async def word(request: Request, current: CurrentUser) -> Coach:
    """Asks the AI to word this week's advice. The numbers are code's either way."""
    state = request.app.state
    await enforce_rate_limit(state.redis, f"coach:{current.user.id}", DRAFTS_A_MINUTE, 60)
    now = datetime.now(UTC)
    await coach.word(state.sessions, gateway_for(state, current.user.id), current.user.id, now)
    async with state.sessions.begin() as db:
        await set_current_user(db, current.user.id)
        return await coach.coach(db, current.user.id, now)


@router.put("/progress/coach/plan", response_model=Planned)
async def plan(current: CurrentUser, planned: Annotated[bool, Query()] = True) -> Planned:
    event_id, task_id = await coach.plan(current.db, current.user.id, planned, datetime.now(UTC))
    return Planned(event_id=event_id, task_id=task_id, planned=planned)


@router.get("/progress/learn", response_model=Learn)
async def to_learn(current: CurrentUser) -> Learn:
    return await learn.learn(current.db, current.user.id)


@router.put("/progress/learn", response_model=Planned)
async def plan_skill(body: PlanSkill, current: CurrentUser) -> Planned:
    event, task_id = await learn.plan_skill(current.db, current.user.id, body, datetime.now(UTC))
    return Planned(event_id=event.id if event else None, task_id=task_id, planned=body.planned)


@router.put("/tasks/{task_id}", response_model=Saved)
async def task_done(task_id: uuid.UUID, body: TaskDone, current: CurrentUser) -> Saved:
    event = await tasks.set_done(current.db, current.user.id, task_id, body.done, body.version)
    return Saved(event_id=event.id if event else None)


@router.get("/interview-logs", response_model=Logs)
async def interview_logs(current: CurrentUser) -> Logs:
    return await interviews.logs(current.db, current.user.id)


@router.post("/interview-logs", response_model=LogSaved, status_code=201)
async def add_log(body: NewLog, current: CurrentUser, key: IdempotencyKeyHeader = None) -> LogSaved:
    async def answer() -> LogSaved:
        log_id, event_id = await interviews.add(
            current.db, current.user.id, body, datetime.now(UTC)
        )
        return LogSaved(log_id=log_id, event_id=event_id, drafts=None)

    return await once(current, key, body.model_dump(mode="json"), LogSaved, answer)


@router.post("/interview-logs/{log_id}/drafts", response_model=Drafted)
async def drafts(log_id: uuid.UUID, request: Request, current: CurrentUser) -> Drafted:
    state = request.app.state
    await enforce_rate_limit(state.redis, f"answers:{current.user.id}", DRAFTS_A_MINUTE, 60)
    return await interviews.draft_answers(
        state.sessions, gateway_for(state, current.user.id), current.user.id, log_id
    )


@router.patch("/interview-logs/{log_id}", response_model=Saved)
async def change_log(log_id: uuid.UUID, body: LogChange, current: CurrentUser) -> Saved:
    await interviews.log(current.db, current.user.id, log_id)
    values = body.model_dump(exclude={"version"}, exclude_none=True)
    event = await history.apply_change(
        current.db,
        current.user.id,
        "interview_log",
        log_id,
        values,
        expected_version=body.version,
    )
    return Saved(event_id=event.id if event else None)


@router.delete("/interview-logs/{log_id}", response_model=Saved)
async def delete_log(
    log_id: uuid.UUID, version: Annotated[int, Query()], current: CurrentUser
) -> Saved:
    await interviews.log(current.db, current.user.id, log_id)
    event = await history.apply_change(
        current.db,
        current.user.id,
        "interview_log",
        log_id,
        {"exists": False},
        expected_version=version,
    )
    return Saved(event_id=event.id if event else None)


@router.patch("/interview-questions/{question_id}", response_model=Saved)
async def change_question(
    question_id: uuid.UUID, body: QuestionChange, current: CurrentUser
) -> Saved:
    await interviews.question_log(current.db, current.user.id, question_id)
    values = body.model_dump(exclude={"version"}, exclude_none=True)
    event = await history.apply_change(
        current.db,
        current.user.id,
        "interview_question",
        question_id,
        values,
        expected_version=body.version,
    )
    return Saved(event_id=event.id if event else None)
