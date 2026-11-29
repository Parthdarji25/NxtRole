"""`fetch-jobs`: reads the watched companies' job boards once and says what changed."""

from collections.abc import Callable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.budget import Budget
from app.ai.factory import create_transport
from app.ai.gateway import Gateway
from app.ai.transport import Transport
from app.ai.usage import UsageLog
from app.config import Settings
from app.core.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.jobs.fetch import BoardResult, Report, run_fetch
from app.jobs.ingest import Counts
from app.matching.embed import Embedder, embedder_for
from app.sources.base import JsonGetter
from app.sources.http import SourceClient
from app.trust.judge import Judged, judge_descriptions


def _changes(counts: Counts) -> str:
    return (
        f"new {counts.new}, updated {counts.updated}, merged {counts.merged}, "
        f"reposted {counts.reposted}, reopened {counts.reopened}, closed {counts.closed}"
    )


def _line(result: BoardResult) -> str:
    where = f"  {result.board.company} ({result.board.kind}): "
    if result.error:
        return where + f"FAILED. {result.error}"
    return where + (
        f"{result.listed} listed, {result.shown} in India or open to it; {_changes(result.counts)}"
    )


def describe(report: Report) -> list[str]:
    if not report.boards:
        return [
            "No watched company has a job board to read yet.",
            "Add one in the app: Settings, Sources and memory.",
        ]
    lines = [_line(result) for result in report.boards]
    lines.append(
        f"Total: {len(report.boards)} boards, {len(report.failed)} failed. "
        f"{_changes(report.totals())}."
    )
    return lines


def describe_embedding(embedded: int | None) -> str:
    if embedded is None:
        return "Search by meaning: the local model could not be used, so the jobs wait."
    return f"Search by meaning: {embedded} jobs prepared."


def describe_judging(judged: Judged) -> str:
    line = f"AI description check: {judged.judged} jobs checked, {judged.waiting} waiting."
    return f"{line} Stopped early: {judged.stopped}" if judged.stopped else line


async def _judge(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    transport: Transport,
) -> str:
    async with sessions() as db:
        user_id = await db.scalar(select(func.a_watching_user_id()))
    if user_id is None:
        return "AI description check skipped: no company is watched."
    redis = create_redis(settings.redis_url.get_secret_value())
    try:
        gateway = Gateway(transport, Budget(redis, settings), settings, UsageLog(sessions, user_id))
        return describe_judging(await judge_descriptions(sessions, gateway))
    finally:
        await redis.aclose()


async def fetch_jobs(
    settings: Settings,
    source: str | None = None,
    *,
    client: JsonGetter | None = None,
    ai_transport: Transport | None = None,
    embedder: Embedder | None = None,
    say: Callable[[str], None] = print,
) -> int:
    """Returns 1 when every board failed, so a scheduled run can notice."""
    engine = create_engine(
        settings.database_url.get_secret_value(), pooled=settings.database_pooled
    )
    own = None
    if client is None:
        client = own = SourceClient()
    sessions = create_session_factory(engine)
    try:
        embedder = embedder or embedder_for(settings)
        report = await run_fetch(sessions, client, kind=source, embedder=embedder)
        for line in describe(report):
            say(line)
        say(describe_embedding(report.embedded))
        if report.boards:
            if settings.groq_api_key is None and ai_transport is None:
                say("AI description check skipped: no Groq key in api/.env.")
            else:
                say(await _judge(settings, sessions, ai_transport or create_transport(settings)))
    finally:
        if own is not None:
            await own.close()
        await engine.dispose()
    return 1 if report.boards and len(report.failed) == len(report.boards) else 0
