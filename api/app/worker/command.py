"""`run morning|radar`: one scheduled run, from this computer or the scheduler."""

from collections.abc import Callable
from datetime import datetime

import httpx
from redis.exceptions import RedisError

from app.ai.factory import create_transport
from app.ai.transport import GroqTransport, Transport
from app.companies.detect import FetchPage
from app.config import Settings
from app.core.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.files.storage import storage_for
from app.matching.embed import Embedder, embedder_for
from app.notify.push import Pusher, pusher_for
from app.sources import safe_fetch
from app.sources.base import JsonGetter
from app.sources.http import SourceClient
from app.worker import pipeline, runs

NEEDS_FLAG = (
    "This computer is set to production. To run against production on purpose, add --production."
)


async def run_scheduled(
    settings: Settings,
    kind: runs.Kind,
    *,
    production: bool = False,
    boards: JsonGetter | None = None,
    transport: Transport | None = None,
    embedder: Embedder | None = None,
    pusher: Pusher | None = None,
    now: datetime | None = None,
    say: Callable[[str], None] = print,
    fetch_page: FetchPage = safe_fetch.fetch_page,
) -> int:
    if settings.app_env == "production" and not production:
        say(NEEDS_FLAG)
        return 1
    ai = settings.groq_api_key is not None or transport is not None
    engine = create_engine(
        settings.database_url.get_secret_value(), pooled=settings.database_pooled
    )
    redis = create_redis(settings.redis_url.get_secret_value())
    own_boards = SourceClient() if boards is None else None
    own_transport = create_transport(settings) if transport is None else None
    google = httpx.AsyncClient()
    try:
        parts = pipeline.Parts(
            settings=settings,
            sessions=create_session_factory(engine),
            redis=redis,
            boards=boards or own_boards,  # type: ignore[arg-type]
            transport=transport or own_transport,  # type: ignore[arg-type]
            embedder=embedder or embedder_for(settings),
            pusher=pusher or pusher_for(settings),
            ai=ai,
            say=say,
            fetch_page=fetch_page,
            google=google,
            storage=storage_for(settings),
        )
        return await pipeline.run(parts, kind, now)
    except RedisError as error:
        # Without the lock a run cannot know it is alone, so nothing starts (E-62). Only the
        # error type is shown: its message can include connection details.
        say(f"Redis could not be reached ({type(error).__name__}). Nothing was run.")
        return 1
    finally:
        await google.aclose()
        if own_boards is not None:
            await own_boards.close()
        if isinstance(own_transport, GroqTransport):
            await own_transport.close()
        await redis.aclose()
        await engine.dispose()
