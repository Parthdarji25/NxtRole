"""The scheduled work (J1 and J2, D-030, D-040).

morning: read the watched boards, check trust, score, make today's brief, queue alerts,
         draft follow-ups that are due, remind about interviews and offers, and draft
         packs for the best matches.
radar:   read the boards, score only what is new, queue alerts for strong fresh jobs.

Only one run at a time (a lock in Redis). Every step can be run again without making
anything twice. One person's failure never stops another's, and a failing AI leaves scores
"pending" for the next run.
"""

import asyncio
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import structlog
from redis.asyncio import Redis
from sqlalchemy import delete, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents import runner, signals
from app.ai.budget import Budget
from app.ai.gateway import Gateway
from app.ai.transport import Transport
from app.ai.usage import UsageLog
from app.brief import build as brief
from app.chat import service as chats
from app.companies.detect import FetchPage
from app.companies.models import CompanyWatch
from app.config import Settings
from app.core.time import IST
from app.db.session import set_current_user
from app.integrations.calendar import sync as calendar
from app.integrations.models import InboundEmail
from app.jobs import listing
from app.jobs.fetch import Report, run_fetch
from app.jobs.models import Job
from app.matching.embed import Embedder
from app.matching.models import JobScore
from app.matching.score import Scored, score_jobs
from app.notify import service as alerts
from app.notify.push import Message, Pusher
from app.profile import reading
from app.rules import filter as rule_filter
from app.rules import repository as rules
from app.sources import safe_fetch
from app.sources.base import JsonGetter
from app.trust.judge import judge_descriptions
from app.trust.models import TrustCheck
from app.user_settings import agents as agent_settings
from app.user_settings import safety
from app.worker import agents, reminders, runs
from app.worker.locks import run_lock
from app.worker.models import BackgroundJob

# A strong fresh job (D-013).
ALERT_SCORE = 80
# "Fresh": first seen within this time.
FRESH = timedelta(hours=24)
# How far back the radar looks for new jobs when it has never run.
FIRST_LOOK = timedelta(hours=24)
# A free database may take a moment to wake (E-21).
DATABASE_TRIES = 3
DATABASE_WAIT_SECONDS = 5.0
MORNING_PUSH_HOUR = 7

log = structlog.get_logger("nxtrole.worker")


@dataclass
class Parts:
    """What a run works with. Tests give stand-ins."""

    settings: Settings
    sessions: async_sessionmaker[AsyncSession]
    redis: Redis
    boards: JsonGetter
    transport: Transport
    embedder: Embedder
    pusher: Pusher | None
    # Whether AI may be called at all (a key is set, or a test stands in).
    ai: bool
    say: Callable[[str], None] = print
    sleep: Callable[[float], Any] = asyncio.sleep
    # How agents read public web pages.
    fetch_page: FetchPage = safe_fetch.fetch_page
    # Google Calendar; none in a test that does not need it.
    google: httpx.AsyncClient | None = None


def _gateway(parts: Parts, user_id: uuid.UUID) -> Gateway:
    return Gateway(
        parts.transport,
        Budget(parts.redis, parts.settings),
        parts.settings,
        UsageLog(parts.sessions, user_id),
    )


async def _discovers(parts: Parts, people: Sequence[uuid.UUID]) -> bool:
    """Whether anyone wants the job boards read."""
    for user_id in people:
        async with parts.sessions.begin() as db:
            await set_current_user(db, user_id)
            if (await agent_settings.current_values(db, user_id)).discovery:
                return True
    return False


async def _people(parts: Parts) -> list[uuid.UUID]:
    for attempt in range(1, DATABASE_TRIES + 1):
        try:
            async with parts.sessions() as db:
                return list((await db.scalars(select(func.active_user_ids()))).all())
        except (OperationalError, OSError):
            if attempt == DATABASE_TRIES:
                raise
            parts.say("The database did not answer yet; trying again.")
            await parts.sleep(DATABASE_WAIT_SECONDS * attempt)
    return []


async def _queued_reading(parts: Parts, user_id: uuid.UUID, now: datetime) -> int:
    """Resume reading that is waiting, such as for the free limit (J12)."""
    async with parts.sessions.begin() as db:
        await set_current_user(db, user_id)
        waiting = (
            await db.scalars(
                select(BackgroundJob.id).where(
                    BackgroundJob.user_id == user_id,
                    BackgroundJob.kind == reading.KIND,
                    BackgroundJob.state == "queued",
                    BackgroundJob.run_after <= now,
                )
            )
        ).all()
    state = SimpleNamespace(
        settings=parts.settings,
        sessions=parts.sessions,
        redis=parts.redis,
        ai_transport=parts.transport,
    )
    for job_id in waiting:
        await reading.run(state, user_id, job_id)  # type: ignore[arg-type]
    return len(waiting)


async def _new_jobs(
    db: AsyncSession, user_id: uuid.UUID, since: datetime, limit: int
) -> list[uuid.UUID]:
    """Jobs to score now: new since the last run, allowed by rules and safety, plus any
    score still waiting."""
    hidden = await safety.hidden_rules(db, user_id)
    active = await rules.active(db, user_id)
    rule_hidden = rule_filter.hidden(user_id, active) if active else None
    statement = listing.scope(listing.base(user_id), listing.Filters(), hidden, rule_hidden).where(
        TrustCheck.level.in_(("high", "check")), Job.description_text != ""
    )
    fresh = statement.where(Job.first_seen_at > since)
    found = (
        await db.scalars(
            fresh.with_only_columns(Job.id, maintain_column_froms=True)
            .order_by(listing.APPEARED.desc(), Job.id)
            .limit(limit)
        )
    ).all()
    waiting = (
        await db.scalars(
            select(JobScore.job_id).where(JobScore.user_id == user_id, JobScore.score.is_(None))
        )
    ).all()
    allowed = set(
        (
            await db.scalars(
                statement.with_only_columns(Job.id, maintain_column_froms=True).where(
                    Job.id.in_(list(waiting))
                )
            )
        ).all()
    )
    pending = [job_id for job_id in waiting if job_id in allowed and job_id not in found]
    return [*found, *pending][:limit]


async def _last_run(db: AsyncSession, user_id: uuid.UUID, before: uuid.UUID) -> datetime | None:
    for run in await runs.latest(db, user_id):
        scheduled = run.kind in ("morning", "radar")
        if scheduled and run.id != before and run.status == "done":
            return run.created_at
    return None


async def _score(
    parts: Parts, user_id: uuid.UUID, kind: runs.Kind, run_id: uuid.UUID, now: datetime
) -> Scored:
    if not parts.ai:
        return Scored(stopped="AI scoring needs a Groq key in api/.env.")
    only = None
    if kind == "radar":
        async with parts.sessions.begin() as db:
            await set_current_user(db, user_id)
            if not (await agent_settings.current_values(db, user_id)).discovery:
                return Scored()
        async with parts.sessions.begin() as db:
            await set_current_user(db, user_id)
            since = await _last_run(db, user_id, run_id) or now - FIRST_LOOK
            only = await _new_jobs(db, user_id, since, parts.settings.score_limit)
        if not only:
            return Scored()
    return await score_jobs(
        parts.sessions,
        _gateway(parts, user_id),
        parts.embedder,
        user_id,
        limit=parts.settings.score_limit,
        only=only,
        now=now,
    )


async def _strong_fresh(
    db: AsyncSession, user_id: uuid.UUID, scored: Sequence[uuid.UUID], now: datetime
) -> list[listing.Row]:
    """Jobs scored in this run that deserve a push: 80 or more, High trust, new, and from a
    company whose alerts are on (D-013, FR-094)."""
    if not scored:
        return []
    hidden = await safety.hidden_rules(db, user_id)
    active = await rules.active(db, user_id)
    rule_hidden = rule_filter.hidden(user_id, active) if active else None
    statement = listing.scope(listing.base(user_id), listing.Filters(), hidden, rule_hidden)
    muted = select(CompanyWatch.company_id).where(
        CompanyWatch.user_id == user_id, CompanyWatch.alerts_on.is_(False)
    )
    statement = statement.where(
        Job.id.in_(list(scored)),
        statement.selected_columns.score >= ALERT_SCORE,
        TrustCheck.level == "high",
        Job.first_seen_at >= now - FRESH,
        Job.company_id.not_in(muted),
    ).order_by(statement.selected_columns.score.desc(), Job.id)
    return [listing.Row(*found) for found in (await db.execute(statement)).all()]


async def _for_user(
    parts: Parts,
    user_id: uuid.UUID,
    kind: runs.Kind,
    run_id: uuid.UUID,
    report: Report,
    now: datetime,
) -> tuple[dict[str, Any], str | None]:
    counts: dict[str, Any] = {
        "boards": len(report.boards),
        "boards_failed": len(report.failed),
        "new_jobs": report.totals().new,
    }
    await _queued_reading(parts, user_id, now)
    scored = await _score(parts, user_id, kind, run_id, now)
    counts |= {"scored": scored.scored, "scores_waiting": scored.pending}
    queued = 0
    async with parts.sessions.begin() as db:
        await set_current_user(db, user_id)
        day = brief.today(now)
        if kind == "morning" or await brief.of_day(db, user_id, day) is not None:
            made = await brief.build(db, user_id, now)
            counts["strong"] = made.stats["strong"]
            local = now.astimezone(IST)
            if kind == "morning" or local.hour >= MORNING_PUSH_HOUR:
                strong = made.stats["strong"]
                body = (
                    f"{strong} strong {'match' if strong == 1 else 'matches'} for you today."
                    if strong
                    else "No strong matches today. See what NxtRole checked."
                )
                queued += await alerts.queue(
                    db,
                    user_id,
                    "brief",
                    f"brief:{day.isoformat()}",
                    Message("Your morning brief is ready", body, "/today"),
                    now,
                )
        wanted = await agent_settings.current_values(db, user_id)
        fresh = await _strong_fresh(db, user_id, scored.jobs, now) if wanted.discovery else []
        for row in fresh:
            queued += await alerts.queue(
                db,
                user_id,
                "new_job",
                f"job:{row.job.id}",
                Message(
                    f"New match {row.score}: {row.job.title}",
                    f"{row.company}. High trust.",
                    "/today/fresh",
                ),
                now,
            )
        if scored.pending and scored.stopped:
            queued += await alerts.queue(
                db,
                user_id,
                "ai_limits",
                f"ai:{day.isoformat()}",
                Message(
                    "AI scoring is waiting",
                    f"{scored.pending} scores will finish on a later run.",
                    "/settings?section=ai",
                ),
                now,
            )
    if kind == "morning":
        # Chats are kept for 30 days (FR-162).
        async with parts.sessions.begin() as db:
            await set_current_user(db, user_id)
            await chats.forget_old(db, user_id, now)
            # Email facts are kept for 30 days.
            await db.execute(
                delete(InboundEmail).where(
                    InboundEmail.user_id == user_id, InboundEmail.expires_at < now
                )
            )
        if parts.google is not None:
            await calendar.sync(parts.sessions, parts.settings, parts.google, user_id, now)
        gateway = _gateway(parts, user_id) if parts.ai else None
        pipeline = await reminders.run(parts.sessions, gateway, user_id, now)
        counts["drafts"] = pipeline.drafts
        queued += pipeline.queued
        if wanted.radar:
            counts["signals"] = await signals.run(parts.sessions, parts.fetch_page, user_id, now)
    if parts.ai:
        counts["packs"] = await agents.run(
            runner.Parts(
                settings=parts.settings,
                sessions=parts.sessions,
                redis=parts.redis,
                ai_transport=parts.transport,
                fetch_page=parts.fetch_page,
            ),
            user_id,
            kind == "morning",
            now,
        )
    counts["alerts_queued"] = queued
    return counts, scored.stopped


async def _report_failure(parts: Parts, user_id: uuid.UUID, kind: runs.Kind, now: datetime) -> None:
    """One alert when the morning run fails, so a stale brief does not surprise (E-22)."""
    if kind != "morning":
        return
    async with parts.sessions.begin() as db:
        await set_current_user(db, user_id)
        await alerts.queue(
            db,
            user_id,
            "run_failed",
            f"failed:{brief.today(now).isoformat()}",
            Message(
                "This morning’s run did not finish",
                "Today shows your last brief. NxtRole tries again at the next run.",
                "/today",
            ),
            now,
        )
    await alerts.dispatch(parts.sessions, parts.pusher, user_id, now)


async def run(parts: Parts, kind: runs.Kind, now: datetime | None = None) -> int:
    """Returns 1 when the run failed for everyone, so the scheduler can notice."""
    now = now or datetime.now(UTC)
    async with run_lock(parts.redis) as alone:
        if not alone:
            parts.say("Another run is in progress; this one is skipped.")
            return 0
        people = await _people(parts)
        if not people:
            parts.say("Nothing to do yet: watch a company or approve your profile first.")
            return 0
        started: dict[uuid.UUID, uuid.UUID] = {}
        for user_id in people:
            async with parts.sessions.begin() as db:
                await set_current_user(db, user_id)
                started[user_id] = await runs.start(db, user_id, kind, now)
        try:
            report = (
                await run_fetch(parts.sessions, parts.boards, embedder=parts.embedder, now=now)
                if await _discovers(parts, people)
                else Report()
            )
            if parts.ai and report.boards:
                async with parts.sessions() as db:
                    watcher = await db.scalar(select(func.a_watching_user_id()))
                if watcher is not None:
                    await judge_descriptions(parts.sessions, _gateway(parts, watcher))
        except Exception as error:
            log.error("run_fetch_failed", error_type=type(error).__name__)
            for user_id, run_id in started.items():
                async with parts.sessions.begin() as db:
                    await set_current_user(db, user_id)
                    await runs.finish(
                        db, user_id, run_id, {}, "The job boards could not be read.", failed=True
                    )
                await _report_failure(parts, user_id, kind, now)
            parts.say("The run failed while reading the job boards.")
            return 1

        failed = 0
        for user_id, run_id in started.items():
            try:
                counts, problem = await _for_user(parts, user_id, kind, run_id, report, now)
            except Exception as error:
                # Only the kind of error: a message could hold personal text.
                log.error("run_for_user_failed", error_type=type(error).__name__)
                failed += 1
                counts, problem = {}, "Something went wrong during this run."
                async with parts.sessions.begin() as db:
                    await set_current_user(db, user_id)
                    await runs.finish(db, user_id, run_id, counts, problem, failed=True)
                await _report_failure(parts, user_id, kind, now)
                continue
            async with parts.sessions.begin() as db:
                await set_current_user(db, user_id)
                await runs.finish(db, user_id, run_id, counts, problem)
            sent = await alerts.dispatch(parts.sessions, parts.pusher, user_id, now)
            parts.say(
                f"{kind}: {counts.get('new_jobs', 0)} new jobs, {counts.get('scored', 0)} "
                f"scored, {counts.get('scores_waiting', 0)} waiting, {sent.sent} alerts sent."
                + (f" {problem}" if problem else "")
            )
        return 1 if failed == len(started) else 0
