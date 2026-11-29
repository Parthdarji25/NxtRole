"""Builds the FastAPI application."""

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from app.ai.factory import create_transport
from app.ai.router import router as ai_router
from app.ai.transport import GroqTransport, Transport
from app.applications.router import router as applications_router
from app.auth.router import router as auth_router
from app.brief.router import counts_router
from app.brief.router import router as brief_router
from app.chat.router import router as chat_router
from app.companies.detect import FetchPage
from app.companies.router import router as companies_router
from app.config import Settings, get_settings
from app.connections import server as connections
from app.connections.router import router as connections_router
from app.core.body_limit import Allowance, BodyLimitMiddleware
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.redis import create_redis
from app.db.session import create_engine, create_session_factory
from app.documents.router import router as documents_router
from app.files.router import router as files_router
from app.files.storage import storage_for
from app.files.text import MAX_BYTES
from app.followups.router import router as follow_ups_router
from app.health.router import router as health_router
from app.history.router import router as history_router
from app.integrations.calendar.router import router as calendar_router
from app.integrations.gmail.router import UPLOADS as GMAIL_UPLOADS
from app.integrations.gmail.router import router as gmail_router
from app.jobs.router import router as jobs_router
from app.matching.embed import Embedder, embedder_for
from app.matching.router import router as matching_router
from app.network.router import UPLOADS as CONTACT_UPLOADS
from app.network.router import router as network_router
from app.notify.router import router as notify_router
from app.observability import errors
from app.offers.router import UPLOADS as LETTER_UPLOADS
from app.offers.router import router as offers_router
from app.preferences.router import router as preferences_router
from app.prepare.router import router as prepare_router
from app.privacy.router import router as privacy_router
from app.profile.router import router as profile_router
from app.progress.router import router as progress_router
from app.resume.router import UPLOADS as PARSE_UPLOADS
from app.resume.router import router as resume_router
from app.rules.router import router as rules_router
from app.sources import safe_fetch
from app.sources.base import JsonGetter
from app.sources.http import SourceClient
from app.sources.router import router as sources_router
from app.user_settings.agents import router as agent_settings_router
from app.user_settings.router import router as safety_router
from app.users.router import router as account_router
from app.worker.router import router as runs_router

# The one address that receives files. A little room is left so that an oversized file is
# explained by the file rules.
UPLOADS = Allowance(
    "PUT",
    re.compile(r"/api/files/[0-9a-fA-F-]{36}/content"),
    MAX_BYTES + 1_000,
    "That file is over 5 MB.",
)


class _NotStarted:
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await PlainTextResponse("NxtRole is starting.", 503)(scope, receive, send)


def create_app(
    settings: Settings | None = None,
    ai_transport: Transport | None = None,
    *,
    source_client: JsonGetter | None = None,
    fetch_page: FetchPage | None = None,
    embedder: Embedder | None = None,
    google: httpx.AsyncClient | None = None,
) -> FastAPI:
    """`ai_transport`, `source_client`, `fetch_page` and `embedder` let tests supply what the
    AI, the job boards, web pages and the local model answer."""
    settings = settings or get_settings()
    errors.start(settings)
    # Fail at start-up, with a clear message, when tokens could not be signed.
    settings.require_jwt_secret()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Nothing connects here, so the API still starts when the database is not ready yet;
        # /api/health/ready reports the problem instead of the program crashing.
        engine = create_engine(
            settings.database_url.get_secret_value(), pooled=settings.database_pooled
        )
        redis = create_redis(settings.redis_url.get_secret_value())
        app.state.settings = settings
        app.state.engine = engine
        app.state.sessions = create_session_factory(engine)
        app.state.redis = redis
        app.state.storage = storage_for(settings)
        transport = ai_transport or create_transport(settings)
        app.state.ai_transport = transport
        boards = SourceClient() if source_client is None else None
        app.state.source_client = source_client or boards
        app.state.fetch_page = fetch_page or safe_fetch.fetch_page
        own_google = httpx.AsyncClient() if google is None else None
        app.state.google = google or own_google
        # Loads its model only when first needed.
        app.state.embedder = embedder or embedder_for(settings)
        # Built here, because an MCP server can only be started once.
        mcp = connections.build(app.state)
        mcp_route.endpoint = connections.Guard(app.state, connections.http_app(mcp))
        mcp_route.app = mcp_route.endpoint
        try:
            async with connections.running(mcp):
                yield
        finally:
            if boards is not None:
                await boards.close()
            if own_google is not None:
                await own_google.aclose()
            if isinstance(transport, GroqTransport):
                await transport.close()
            await redis.aclose()
            await engine.dispose()

    # The interactive API description is available in local development only.
    show_docs = settings.app_env == "local"
    app = FastAPI(
        title="NxtRole API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs" if show_docs else None,
        openapi_url="/api/openapi.json" if show_docs else None,
        redoc_url=None,
    )
    # The last one added runs first, so the size check sits inside the request log.
    app.add_middleware(
        BodyLimitMiddleware,
        larger=(UPLOADS, LETTER_UPLOADS, PARSE_UPLOADS, CONTACT_UPLOADS, GMAIL_UPLOADS),
    )
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    # Filled in when the app starts, because the MCP server can only be started once.
    mcp_route = Route(connections.PATH, endpoint=_NotStarted())
    app.router.routes.append(mcp_route)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(account_router)
    app.include_router(history_router)
    app.include_router(files_router)
    app.include_router(profile_router)
    app.include_router(preferences_router)
    app.include_router(rules_router)
    app.include_router(ai_router)
    app.include_router(jobs_router)
    app.include_router(matching_router)
    app.include_router(brief_router)
    app.include_router(notify_router)
    app.include_router(runs_router)
    app.include_router(companies_router)
    app.include_router(sources_router)
    app.include_router(applications_router)
    app.include_router(follow_ups_router)
    app.include_router(offers_router)
    app.include_router(progress_router)
    app.include_router(documents_router)
    app.include_router(resume_router)
    app.include_router(prepare_router)
    app.include_router(agent_settings_router)
    app.include_router(counts_router)
    app.include_router(privacy_router)
    app.include_router(chat_router)
    app.include_router(network_router)
    app.include_router(connections_router)
    app.include_router(gmail_router)
    app.include_router(calendar_router)
    app.include_router(safety_router)
    return app
