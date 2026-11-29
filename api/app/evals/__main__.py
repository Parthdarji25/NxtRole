"""`uv run python -m app.evals scoring`: compares the scores with your labels.

Exits with 1 when there are enough labels and the agreement is under 85%.
"""

import argparse
import asyncio
import sys
from collections.abc import Callable

from sqlalchemy import func, select

from app.ai.budget import Budget
from app.ai.factory import create_transport
from app.ai.gateway import Gateway
from app.ai.transport import GroqTransport, Transport
from app.ai.usage import UsageLog
from app.config import ConfigError, Settings, load_settings
from app.core.loop import new_event_loop
from app.core.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.evals.scoring import describe, run_scoring_eval
from app.matching.embed import Embedder, embedder_for


async def scoring(
    settings: Settings,
    *,
    transport: Transport | None = None,
    embedder: Embedder | None = None,
    say: Callable[[str], None] = print,
) -> int:
    if settings.groq_api_key is None and transport is None:
        say("The scoring test needs a Groq key in api/.env.")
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
    failed = False
    try:
        async with sessions() as db:
            people = list((await db.scalars(select(func.profiled_user_ids()))).all())
        if not people:
            say("Nothing to test: no approved profile yet.")
        for user_id in people:
            gateway = Gateway(
                transport, Budget(redis, settings), settings, UsageLog(sessions, user_id)
            )
            outcome = await run_scoring_eval(sessions, gateway, embedder, user_id)
            for line in describe(outcome):
                say(line)
            failed = failed or outcome.passed is False
    finally:
        if isinstance(own, GroqTransport):
            await own.close()
        await redis.aclose()
        await engine.dispose()
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.evals", description="NxtRole AI tests.")
    parser.add_argument("test", choices=["scoring"])
    parser.parse_args(argv)
    try:
        settings = load_settings()
    except ConfigError as error:
        print(error)
        return 1
    return asyncio.run(scoring(settings), loop_factory=new_event_loop)


if __name__ == "__main__":
    sys.exit(main())
