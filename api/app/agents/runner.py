"""Starts, resumes and finishes agent runs.

A run is made by a request, then done after the answer is sent (or by the next scheduled
run if the AI was busy). Its saved progress lets it continue after a restart (E-44).
"""

import uuid
from dataclasses import dataclass
from typing import Any, Protocol

from langgraph.types import Command
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents import framework, pack, research
from app.agents.framework import Meter, Tools
from app.ai.transport import Transport
from app.companies.detect import FetchPage
from app.config import Settings
from app.db.session import set_current_user
from app.documents.models import Document
from app.worker.run_models import AgentRun


class State(Protocol):
    """What the running app, or a scheduled run, holds."""

    @property
    def settings(self) -> Settings: ...
    @property
    def sessions(self) -> async_sessionmaker[AsyncSession]: ...
    @property
    def redis(self) -> Any: ...
    @property
    def ai_transport(self) -> Transport: ...
    @property
    def fetch_page(self) -> FetchPage: ...


@dataclass
class Parts:
    settings: Settings
    sessions: async_sessionmaker[AsyncSession]
    redis: Any
    ai_transport: Transport
    fetch_page: FetchPage


def _tools(state: State, user_id: uuid.UUID, run_id: uuid.UUID, meter: Meter) -> Tools:
    gateway = framework.gateway_for_run(
        state.settings, state.sessions, state.ai_transport, state.redis, user_id, meter
    )
    return Tools(state.settings, state.sessions, user_id, run_id, gateway, meter)


def _graph(tools: Tools, state: State, kind: str) -> Any:
    if kind == "pack":
        return pack.graph(tools, state.fetch_page)
    return research.graph(tools, state.fetch_page)


async def run(state: State, user_id: uuid.UUID, run_id: uuid.UUID) -> str | None:
    """Does a waiting run, if it is still waiting. Returns its status."""
    claimed = await framework.claim(state.sessions, user_id, run_id)
    if claimed is None:
        return None
    meter = Meter(
        tool_calls=int(claimed.counts.get("tool_calls", 0)),
        tokens=claimed.tokens,
        steps=list(claimed.steps),
    )
    tools = _tools(state, user_id, run_id, meter)
    async with framework.saver(state.settings, user_id) as saver:
        graph = _graph(tools, state, claimed.kind).compile(checkpointer=saver)
        # Carry on from the saved progress if there is any.
        saved = await saver.aget_tuple(framework.config(run_id))
        initial = None if saved is not None else dict(claimed.input)
        status, problem = await framework.execute(tools, graph, initial)
        if status in ("done", "failed"):
            await saver.adelete_thread(str(run_id))
    await framework.save(state.sessions, user_id, run_id, status, meter, problem)
    if status == "failed":
        async with state.sessions.begin() as db:
            await set_current_user(db, user_id)
            await db.execute(
                update(Document)
                .where(Document.run_id == run_id, Document.status == "making")
                .values(status="failed")
            )
    return status


async def finish_approved(state: State, user_id: uuid.UUID, run_id: uuid.UUID) -> None:
    """The owner approved what a paused run made: let it finish and forget its progress."""
    async with state.sessions.begin() as db:
        await set_current_user(db, user_id)
        found = (
            await db.scalars(
                select(AgentRun).where(AgentRun.user_id == user_id, AgentRun.id == run_id)
            )
        ).one_or_none()
        if found is None or found.status != "waiting_approval":
            return
        kind = found.kind
        meter = Meter(
            tool_calls=int(found.counts.get("tool_calls", 0)),
            tokens=found.tokens,
            steps=list(found.steps),
        )
    tools = _tools(state, user_id, run_id, meter)
    async with framework.saver(state.settings, user_id) as saver:
        graph = _graph(tools, state, kind).compile(checkpointer=saver)
        await graph.ainvoke(Command(resume=True), framework.config(run_id))
        await saver.adelete_thread(str(run_id))
    meter.note("approval", True, "You approved it")
    await framework.save(state.sessions, user_id, run_id, "done", meter)


async def waiting(
    sessions: async_sessionmaker[AsyncSession], user_id: uuid.UUID
) -> list[uuid.UUID]:
    """Runs that wait to be done, such as for the free AI limit."""
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        await framework.release_cut_off(db, user_id)
        return list(
            (
                await db.scalars(
                    select(AgentRun.id)
                    .where(
                        AgentRun.user_id == user_id,
                        AgentRun.status == "queued",
                        AgentRun.kind.in_(framework.AGENT_KINDS),
                    )
                    .order_by(AgentRun.created_at)
                )
            ).all()
        )
