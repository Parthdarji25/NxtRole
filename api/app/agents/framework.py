"""What every agent runs on (FR-131, FR-136).

- Progress is saved after every step in PostgreSQL, so a restart resumes where it stopped.
- Each run has a budget: a few tool calls, a number of steps, a time limit and AI tokens.
- An agent only reaches the tools its own code is given. Text from outside is data.
- Anything an agent wants kept waits for the owner's approval.
"""

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.errors import GraphRecursionError
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from sqlalchemy import ColumnElement, and_, or_, select, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.budget import Budget as AiBudget
from app.ai.gateway import Gateway
from app.ai.transport import Transport
from app.ai.usage import UsageLog, Used
from app.config import Settings
from app.core.errors import AppError
from app.db.session import set_current_user
from app.worker.run_models import AgentRun

MOST_TOOL_CALLS = 6
MOST_STEPS = 25
RUN_SECONDS = 180.0
TOOL_SECONDS = 12.0
MOST_TOKENS = 40_000
# A run left "running" this long was cut off; it may be started again.
STUCK_AFTER_SECONDS = 600
AGENT_KINDS = ("pack", "research")
STOPPED = "It stopped before it finished. Try again to carry on from where it was."

CUT_OFF = "The agent was stopped part way. Try again."
TOO_MANY_STEPS = "The agent used all its steps without finishing."
OUT_OF_TOKENS = "The agent used all the AI allowance one run may spend."

log = structlog.get_logger("nxtrole.agents")


@dataclass
class Meter:
    """What a run has spent, and the record of what it did."""

    tool_calls: int = 0
    tokens: int = 0
    steps: list[dict[str, Any]] = field(default_factory=list)

    def note(self, name: str, ok: bool, summary: str, seconds: float = 0.0) -> None:
        self.steps.append(
            {"name": name, "ok": ok, "summary": summary, "seconds": round(seconds, 1)}
        )

    async def tool[Result](
        self,
        name: str,
        task: Callable[[], Awaitable[Result]],
        describe: Callable[[Result], str],
    ) -> Result | None:
        """Runs one tool inside the budget. A tool that fails or is too slow gives nothing;
        the agent goes on without it and says so."""
        if self.tool_calls >= MOST_TOOL_CALLS:
            self.note(name, False, "Skipped: no tool calls left.")
            return None
        self.tool_calls += 1
        started = time.monotonic()
        try:
            async with asyncio.timeout(TOOL_SECONDS):
                result = await task()
        except AppError as error:
            self.note(name, False, error.message, time.monotonic() - started)
            return None
        except Exception as error:
            log.warning("agent_tool_failed", tool=name, error_type=type(error).__name__)
            self.note(name, False, "It could not be read.", time.monotonic() - started)
            return None
        self.note(name, True, describe(result), time.monotonic() - started)
        return result


@dataclass
class Tools:
    """What every agent is given."""

    settings: Settings
    sessions: async_sessionmaker[AsyncSession]
    user_id: uuid.UUID
    run_id: uuid.UUID
    gateway: Gateway
    meter: Meter


def gateway_for_run(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    transport: Transport,
    redis: Any,
    user_id: uuid.UUID,
    meter: Meter,
) -> Gateway:
    """The usual gateway, which also counts the run's tokens and stops at its limit."""
    usage = UsageLog(sessions, user_id)

    async def record(model: str, used: Used) -> None:
        meter.tokens += used.tokens_in + used.tokens_out
        await usage(model, used)

    class Limited(Gateway):
        async def run(self, *args: Any, **kwargs: Any) -> Any:
            if meter.tokens >= MOST_TOKENS:
                raise AppError("agent_budget", OUT_OF_TOKENS, 409)
            return await super().run(*args, **kwargs)

    return Limited(transport, AiBudget(redis, settings), settings, record)


@asynccontextmanager
async def saver(settings: Settings, user_id: uuid.UUID) -> AsyncIterator[AsyncPostgresSaver]:
    """Where progress is saved, signed in as the user so only their runs can be seen."""
    url = make_url(settings.database_url.get_secret_value()).set(drivername="postgresql")
    connection: AsyncConnection[DictRow] = await AsyncConnection.connect(
        url.render_as_string(hide_password=False),
        autocommit=True,
        # None: no prepared statements behind a transaction pooler.
        prepare_threshold=None if settings.database_pooled else 0,
        row_factory=dict_row,
        connect_timeout=5,
    )
    try:
        await connection.execute("SET search_path = langgraph")
        await connection.execute("SELECT set_config('app.user_id', %s, false)", (str(user_id),))
        yield AsyncPostgresSaver(connection)
    finally:
        await connection.close()


def config(run_id: uuid.UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": str(run_id)}, "recursion_limit": MOST_STEPS}


# ---------------------------------------------------------------- Run records


async def create(
    db: AsyncSession, user_id: uuid.UUID, kind: str, asked: dict[str, Any]
) -> AgentRun:
    run = AgentRun(user_id=user_id, kind=kind, status="queued", input=asked)
    db.add(run)
    await db.flush()
    return run


def _cut_off(now: datetime) -> ColumnElement[bool]:
    return and_(
        AgentRun.status == "running",
        AgentRun.kind.in_(AGENT_KINDS),
        AgentRun.claimed_at < now - timedelta(seconds=STUCK_AFTER_SECONDS),
    )


def shown(run: AgentRun, now: datetime) -> tuple[str, str | None]:
    """The status and problem to show. A run that was cut off, such as by a restart,
    is shown as waiting, so that it can be tried again (E-44)."""
    limit = timedelta(seconds=STUCK_AFTER_SECONDS)
    if run.status == "running" and run.claimed_at is not None and now - run.claimed_at > limit:
        return "queued", STOPPED
    return run.status, run.problem


async def ask_again(db: AsyncSession, user_id: uuid.UUID, run_id: uuid.UUID) -> None:
    """Makes a waiting or cut-off run ready to be taken, and forgets why it stopped."""
    await db.execute(
        update(AgentRun)
        .where(
            AgentRun.user_id == user_id,
            AgentRun.id == run_id,
            or_(AgentRun.status == "queued", _cut_off(datetime.now(UTC))),
        )
        .values(status="queued", problem=None)
    )


async def release_cut_off(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Puts every cut-off run of this person back in the queue."""
    await db.execute(
        update(AgentRun)
        .where(AgentRun.user_id == user_id, _cut_off(datetime.now(UTC)))
        .values(status="queued")
    )


async def claim(
    sessions: async_sessionmaker[AsyncSession], user_id: uuid.UUID, run_id: uuid.UUID
) -> AgentRun | None:
    """Takes a waiting run so that only one worker does it."""
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        run = (
            await db.scalars(
                select(AgentRun)
                .where(AgentRun.user_id == user_id, AgentRun.id == run_id)
                .with_for_update(skip_locked=True)
            )
        ).one_or_none()
        if run is None or run.status != "queued":
            return None
        run.status, run.problem = "running", None
        run.claimed_at = datetime.now(UTC)
        return run


async def save(
    sessions: async_sessionmaker[AsyncSession],
    user_id: uuid.UUID,
    run_id: uuid.UUID,
    status: str,
    meter: Meter,
    problem: str | None = None,
) -> None:
    finished = status in ("done", "failed", "cancelled")
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        await db.execute(
            update(AgentRun)
            .where(AgentRun.user_id == user_id, AgentRun.id == run_id)
            .values(
                status=status,
                steps=meter.steps,
                tokens=meter.tokens,
                counts={"tool_calls": meter.tool_calls},
                problem=problem,
                finished_at=datetime.now(UTC) if finished else None,
            )
        )


async def execute(
    tools: Tools, graph: Any, initial: dict[str, Any] | None
) -> tuple[str, str | None]:
    """Runs a compiled graph until it finishes, pauses for the owner, or fails. `initial`
    is None to carry on from the saved progress. Returns the run's status and any problem."""
    try:
        async with asyncio.timeout(RUN_SECONDS):
            result = await graph.ainvoke(initial, config(tools.run_id))
    except GraphRecursionError:
        return "failed", TOO_MANY_STEPS
    except TimeoutError:
        return "failed", CUT_OFF
    except AppError as error:
        if error.code in ("ai_limits_reached", "ai_unavailable"):
            # Nothing is lost: the saved progress is picked up by a later run.
            return "queued", error.message
        return "failed", error.message
    except Exception as error:
        # Only the kind of error: a message could hold personal text.
        log.error("agent_failed", error_type=type(error).__name__)
        return "failed", "Something went wrong while the agent was working."
    if isinstance(result, dict) and result.get("__interrupt__"):
        return "waiting_approval", None
    return "done", None
