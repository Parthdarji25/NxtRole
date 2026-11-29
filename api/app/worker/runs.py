"""Records of scheduled runs, shown in the agent log. A run that died is closed by the next
one, so nothing stays "running" for ever (E-21)."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.worker.run_models import AgentRun

Kind = Literal["morning", "radar"]
# A run still "running" after this long was cut off.
CUT_OFF_AFTER = timedelta(hours=1)
CUT_OFF = "The run was cut off before it finished."
SHOWN = 20


async def start(db: AsyncSession, user_id: uuid.UUID, kind: Kind, now: datetime) -> uuid.UUID:
    """The session must be signed in as the user."""
    await db.execute(
        update(AgentRun)
        .where(
            AgentRun.user_id == user_id,
            AgentRun.status == "running",
            AgentRun.created_at < now - CUT_OFF_AFTER,
        )
        .values(status="failed", problem=CUT_OFF, finished_at=now)
    )
    run = AgentRun(user_id=user_id, kind=kind, created_at=now)
    db.add(run)
    await db.flush()
    return run.id


async def finish(
    db: AsyncSession,
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    counts: dict[str, Any],
    problem: str | None = None,
    *,
    failed: bool = False,
) -> None:
    await db.execute(
        update(AgentRun)
        .where(AgentRun.user_id == user_id, AgentRun.id == run_id)
        .values(
            status="failed" if failed else "done",
            counts=counts,
            problem=problem,
            finished_at=datetime.now(UTC),
        )
    )


async def latest(db: AsyncSession, user_id: uuid.UUID) -> Sequence[AgentRun]:
    statement = (
        select(AgentRun)
        .where(AgentRun.user_id == user_id)
        .order_by(AgentRun.created_at.desc(), AgentRun.id)
        .limit(SHOWN)
    )
    return (await db.scalars(statement)).all()


async def one(db: AsyncSession, user_id: uuid.UUID, run_id: uuid.UUID) -> AgentRun | None:
    statement = select(AgentRun).where(AgentRun.user_id == user_id, AgentRun.id == run_id)
    return (await db.scalars(statement)).one_or_none()
