"""Connecting Google Calendar (INTEG-4 to INTEG-7)."""

import secrets as random
import uuid
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select

from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.db.session import set_current_user
from app.integrations import secrets as vault
from app.integrations.calendar import google, sync
from app.integrations.models import CalendarEvent, OauthConnection

# A sign-in to Google must come back within this time, in the same browser.
STATE_SECONDS = 600
COOKIE = "nxtrole_google"
PATH = "/api/integrations/calendar"

router = APIRouter(prefix=PATH, tags=["integrations"])


class Calendar(BaseModel):
    set_up: bool
    status: str
    problem: str
    synced_at: datetime | None
    events: int


class Connect(BaseModel):
    url: str


def _key(state: str) -> str:
    return f"google:state:{state}"


@router.get("", response_model=Calendar)
async def calendar(request: Request, current: CurrentUser) -> Calendar:
    db, user_id = current.db, current.user.id
    connection = await sync.connection_of(db, user_id)
    events = await db.scalar(
        select(func.count()).select_from(CalendarEvent).where(CalendarEvent.user_id == user_id)
    )
    return Calendar(
        set_up=google.set_up(request.app.state.settings),
        status=connection.status if connection else "disconnected",
        problem=connection.problem if connection else "",
        synced_at=connection.synced_at if connection else None,
        events=events or 0,
    )


@router.post("/connect", response_model=Connect)
async def connect(request: Request, response: Response, current: CurrentUser) -> Connect:
    settings = request.app.state.settings
    if not google.set_up(settings):
        raise AppError(
            "not_set_up",
            "Google Calendar needs GOOGLE_OAUTH_CLIENT_ID and "
            "GOOGLE_OAUTH_CLIENT_SECRET in api/.env.",
            503,
        )
    await enforce_rate_limit(request.app.state.redis, f"google:{current.user.id}", 10, 3600)
    state, verifier = random.token_urlsafe(32), random.token_urlsafe(48)
    await request.app.state.redis.set(
        _key(state), f"{current.user.id} {verifier}", ex=STATE_SECONDS
    )
    # Tied to this browser, so that a link made by someone else cannot connect their account.
    response.set_cookie(
        COOKIE,
        state,
        max_age=STATE_SECONDS,
        path=PATH,
        httponly=True,
        samesite="lax",
        secure=settings.public_url.startswith("https://"),
    )
    return Connect(url=google.authorization_url(settings, state, verifier))


def _back(request: Request, result: str) -> RedirectResponse:
    address = request.app.state.settings.public_url
    response = RedirectResponse(
        f"{address}/settings?section=connections&calendar={result}", status_code=303
    )
    response.delete_cookie(COOKIE, path=PATH)
    return response


@router.get("/callback")
async def callback(
    request: Request,
    tasks: BackgroundTasks,
    state: str = Query(default="", max_length=100),
    code: str = Query(default="", max_length=2_000),
) -> RedirectResponse:
    """Google sends the browser back here. There is no sign-in token: the one-time state,
    which must match this browser's cookie, says who asked."""
    app = request.app.state
    if not state or request.cookies.get(COOKIE) != state or not google.set_up(app.settings):
        return _back(request, "failed")
    owner = await app.redis.getdel(_key(state))
    if owner is None or not code:
        return _back(request, "failed")
    owner_id, verifier = (owner.decode() if isinstance(owner, bytes) else owner).split(" ", 1)
    user_id = uuid.UUID(owner_id)
    try:
        refresh = await google.exchange(app.google, app.settings, code, verifier)
    except (AppError, google.Unavailable):
        return _back(request, "failed")
    async with app.sessions.begin() as db:
        await set_current_user(db, user_id)
        await db.execute(delete(OauthConnection).where(OauthConnection.user_id == user_id))
        db.add(
            OauthConnection(
                user_id=user_id,
                provider=sync.PROVIDER,
                scopes=[google.SCOPE],
                refresh_token_encrypted=vault.encrypt(app.settings, refresh),
            )
        )
    tasks.add_task(sync.sync_for, app, user_id)
    return _back(request, "connected")


@router.post("/sync", status_code=202)
async def sync_now(request: Request, tasks: BackgroundTasks, current: CurrentUser) -> Response:
    await enforce_rate_limit(request.app.state.redis, f"gsync:{current.user.id}", 10, 600)
    tasks.add_task(sync.sync_for, request.app.state, current.user.id)
    return Response(status_code=202)


@router.delete("", status_code=204)
async def disconnect(request: Request, current: CurrentUser) -> Response:
    """The saved sign-in is deleted and switched off at Google. Events stay in the calendar."""
    app = request.app.state
    connection = await sync.connection_of(current.db, current.user.id)
    if connection is not None:
        if google.set_up(app.settings):
            try:
                token = vault.decrypt(app.settings, connection.refresh_token_encrypted)
                await google.revoke(app.google, token)
            except AppError:
                pass
        await current.db.delete(connection)
    await current.db.execute(delete(CalendarEvent).where(CalendarEvent.user_id == current.user.id))
    return Response(status_code=204)
