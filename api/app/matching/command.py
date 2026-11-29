"""`score`: scores the best jobs now for everyone with an approved profile."""

import uuid
from collections.abc import Callable

from sqlalchemy import func, select

from app.ai.budget import Budget
from app.ai.factory import create_transport
from app.ai.gateway import Gateway
from app.ai.transport import GroqTransport, Transport
from app.ai.usage import UsageLog
from app.config import Settings
from app.core.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.matching.embed import Embedder, embedder_for
from app.matching.score import Scored, score_jobs


def describe(result: Scored) -> str:
    line = f"Scored {result.scored} jobs, {result.cached} already scored, {result.pending} waiting."
    return f"{line} {result.stopped}" if result.stopped else line


async def score_now(
    settings: Settings,
    limit: int | None = None,
    *,
    transport: Transport | None = None,
    embedder: Embedder | None = None,
    say: Callable[[str], None] = print,
) -> int:
    """Returns 1 when scoring could not run at all."""
    if settings.groq_api_key is None and transport is None:
        say("AI scoring needs a Groq key in api/.env.")
        return 1
    engine = create_engine(
        settings.database_url.get_secret_value(), pooled=settings.database_pooled
    )
    sessions = create_session_factory(engine)
    redis = create_redis(settings.redis_url.get_secret_value())
    own = None
    if transport is None:
        transport = own = create_transport(settings)
    embedder = embedder or embedder_for(settings)
    try:
        async with sessions() as db:
            people: list[uuid.UUID] = list(
                (await db.scalars(select(func.profiled_user_ids()))).all()
            )
        if not people:
            say("Nothing to score: no approved profile yet.")
            return 0
        for user_id in people:
            gateway = Gateway(
                transport, Budget(redis, settings), settings, UsageLog(sessions, user_id)
            )
            result = await score_jobs(
                sessions,
                gateway,
                embedder,
                user_id,
                limit=limit or settings.score_limit,
            )
            say(describe(result))
    finally:
        if isinstance(own, GroqTransport):
            await own.close()
        await redis.aclose()
        await engine.dispose()
    return 0
