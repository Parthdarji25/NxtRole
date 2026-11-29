"""Interview preparation, company briefs and the mock interview, under /api."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel

from app.agents import runner
from app.ai.factory import gateway_for
from app.applications import service as pipeline
from app.core.deps import CurrentUser
from app.core.idempotency import IdempotencyKeyHeader
from app.core.once import once
from app.core.rate_limit import enforce_rate_limit
from app.db.session import set_current_user
from app.prepare import service
from app.prepare.schemas import (
    Answer,
    CompanyView,
    Interviews,
    Mock,
    Plan,
    Prepare,
    StartMock,
)

router = APIRouter(prefix="/api", tags=["prepare"])

RESEARCH_A_HOUR = 10
AI_A_MINUTE = 10


class Started(BaseModel):
    run_id: uuid.UUID


class Predicted(BaseModel):
    questions: int


class MockStarted(BaseModel):
    mock_id: uuid.UUID


@router.get("/prepare", response_model=Interviews)
async def interviews(current: CurrentUser) -> Interviews:
    return await service.upcoming(current.db, current.user.id, datetime.now(UTC))


@router.get("/prepare/{application_id}", response_model=Prepare)
async def prepare(application_id: uuid.UUID, current: CurrentUser) -> Prepare:
    return await service.prepare(current.db, current.user.id, application_id, datetime.now(UTC))


@router.put("/prepare/{application_id}/plan", response_model=Plan)
async def plan(application_id: uuid.UUID, body: Plan, current: CurrentUser) -> Plan:
    """Which sections the owner has read."""
    await pipeline.find(current.db, current.user.id, application_id)
    found = await service.ensure_plan(current.db, current.user.id, application_id)
    found.done = list(dict.fromkeys(body.done))
    return Plan(done=found.done)


@router.post("/prepare/{application_id}/predict", response_model=Predicted)
async def predict(application_id: uuid.UUID, request: Request, current: CurrentUser) -> Predicted:
    state = request.app.state
    await enforce_rate_limit(state.redis, f"predict:{current.user.id}", AI_A_MINUTE, 60)
    count = await service.predict(
        state.sessions, gateway_for(state, current.user.id), current.user.id, application_id
    )
    return Predicted(questions=count)


@router.get("/companies/{company_id}/brief", response_model=CompanyView)
async def company(company_id: uuid.UUID, current: CurrentUser) -> CompanyView:
    return await service.company_view(current.db, current.user.id, company_id, datetime.now(UTC))


@router.post("/companies/{company_id}/research", response_model=Started, status_code=202)
async def research(
    company_id: uuid.UUID, request: Request, tasks: BackgroundTasks, current: CurrentUser
) -> Started:
    """Reads the company's public pages, after this answer is sent."""
    state = request.app.state
    await enforce_rate_limit(state.redis, f"research:{current.user.id}", RESEARCH_A_HOUR, 3600)
    run_id = await service.start_research(current.db, current.user.id, company_id)
    tasks.add_task(runner.run, state, current.user.id, run_id)
    return Started(run_id=run_id)


@router.post("/mock-interviews", response_model=MockStarted, status_code=201)
async def start_mock(
    body: StartMock, current: CurrentUser, key: IdempotencyKeyHeader = None
) -> MockStarted:
    async def answer() -> MockStarted:
        mock_id = await service.start_mock(
            current.db, current.user.id, body.application_id, body.question
        )
        return MockStarted(mock_id=mock_id)

    return await once(current, key, body.model_dump(mode="json"), MockStarted, answer)


@router.get("/mock-interviews/{mock_id}", response_model=Mock)
async def mock(mock_id: uuid.UUID, current: CurrentUser) -> Mock:
    return await service.mock(current.db, current.user.id, mock_id)


@router.post("/mock-interviews/{mock_id}/answer", response_model=Mock)
async def answer(mock_id: uuid.UUID, body: Answer, request: Request, current: CurrentUser) -> Mock:
    state, user_id = request.app.state, current.user.id
    await enforce_rate_limit(state.redis, f"mock:{user_id}", AI_A_MINUTE, 60)
    await service.mock(current.db, user_id, mock_id)
    await service.answer(
        state.sessions,
        gateway_for(state, user_id),
        user_id,
        mock_id,
        body.index,
        body.answer,
        body.version,
    )
    async with state.sessions.begin() as db:
        await set_current_user(db, user_id)
        return await service.mock(db, user_id, mock_id)
