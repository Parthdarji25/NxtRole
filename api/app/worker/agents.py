"""The agents' share of a scheduled run: runs that were waiting for the AI, and in the
morning a draft pack for the three best trusted matches (FR-135, J7)."""

import uuid
from datetime import datetime

import structlog
from sqlalchemy import select

from app.agents import runner
from app.brief import build as brief
from app.core.errors import AppError
from app.db.session import set_current_user
from app.documents import service as documents
from app.documents.models import Document
from app.user_settings import agents as agent_settings

OVERNIGHT_PACKS = 3
# Runs that were waiting, done in one scheduled run at most.
MOST_WAITING = 5

log = structlog.get_logger("nxtrole.worker")


async def _overnight(parts: runner.State, user_id: uuid.UUID, now: datetime) -> list[uuid.UUID]:
    """Starts packs for the best High-trust matches that have none. The jobs come from the
    same list as the morning brief; a Risky job is never offered."""
    async with parts.sessions.begin() as db:
        await set_current_user(db, user_id)
        if not (await agent_settings.current_values(db, user_id)).overnight_packs:
            return []
        rows = [
            row
            for row in await brief.matches(db, user_id, now)
            if row.check is not None and row.check.level == "high"
        ][:OVERNIGHT_PACKS]
        had = set(
            (
                await db.scalars(
                    select(Document.job_id).where(
                        Document.user_id == user_id, Document.kind == "pack"
                    )
                )
            ).all()
        )
        started = []
        for row in rows:
            # A pack the owner deleted is not made again.
            if row.job.id in had:
                continue
            try:
                _, run_id, new = await documents.start_pack(db, user_id, row.job.id, "warm")
            except AppError:
                continue
            if new and run_id is not None:
                started.append(run_id)
    return started


async def run(parts: runner.State, user_id: uuid.UUID, morning: bool, now: datetime) -> int:
    """Returns how many packs now wait for the owner."""
    waiting = (await runner.waiting(parts.sessions, user_id))[:MOST_WAITING]
    if morning:
        waiting += await _overnight(parts, user_id, now)
    ready = 0
    for run_id in dict.fromkeys(waiting):
        try:
            status = await runner.run(parts, user_id, run_id)
        except Exception as error:
            log.error("agent_run_failed", error_type=type(error).__name__)
            continue
        ready += status == "waiting_approval"
    return ready
