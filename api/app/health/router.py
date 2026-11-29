"""Public health routes (D-043). They reveal no internal details."""

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.errors import error_response
from app.health.service import CheckResult, check_services

router = APIRouter(tags=["health"])
# More than the longest planned gap between runs.
LATE_AFTER = timedelta(hours=11)


class Alive(BaseModel):
    status: str = "ok"


class Ready(BaseModel):
    database: CheckResult
    redis: CheckResult


class Schedule(BaseModel):
    # "never": no scheduled run has finished yet.
    status: Literal["ok", "late", "never"]
    last_run: datetime | None


@router.get("/health", response_model=Alive)
@router.get("/api/health", response_model=Alive)
async def alive() -> Alive:
    """The program is running. Does not touch the database or Redis."""
    return Alive()


@router.get(
    "/api/health/ready", response_model=Ready, responses={503: {"description": "A service is down"}}
)
async def ready(request: Request) -> Ready | JSONResponse:
    """The database and Redis answer. Returns 503 and says which part failed otherwise."""
    checks = await check_services(request.app.state.engine, request.app.state.redis)
    failed = [name for name, result in checks.items() if result != "ok"]
    if failed:
        return error_response(
            503,
            "not_ready",
            f"NxtRole cannot reach: {', '.join(failed)}. "
            "Check that the local containers are running.",
            checks=checks,
        )
    return Ready(**checks)


@router.get(
    "/api/health/schedule",
    response_model=Schedule,
    responses={503: {"description": "No run for too long"}},
)
async def schedule(request: Request) -> Schedule | JSONResponse:
    """Whether the scheduled runs are still happening. The longest planned gap is the night,
    from 21:00 to 05:30 in India."""
    try:
        async with request.app.state.sessions() as db:
            last = await db.scalar(select(func.last_scheduled_run()))
    except (SQLAlchemyError, OSError):
        return error_response(503, "not_ready", "NxtRole cannot reach: database.")
    if last is None:
        return Schedule(status="never", last_run=None)
    if datetime.now(UTC) - last > LATE_AFTER:
        return error_response(
            503, "schedule_late", "No scheduled run has finished for too long.", last_run=str(last)
        )
    return Schedule(status="ok", last_run=last)
