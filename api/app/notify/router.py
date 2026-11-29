"""Phone alerts: this device's subscription and the owner's choices (FR-088 to FR-095)."""

import uuid

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select

from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.history import service as history
from app.integrations import secrets as vault
from app.notify import settings as alert_settings
from app.notify.models import PushSubscription
from app.notify.push import allowed_endpoint
from app.notify.settings import AlertValues
from app.user_settings.models import UserSettings

router = APIRouter(tags=["alerts"])

SUBSCRIBES_A_MINUTE = 10
# One person's devices.
MOST_DEVICES = 10


class Keys(BaseModel):
    model_config = ConfigDict(extra="ignore")

    p256dh: str = Field(min_length=20, max_length=200, pattern=r"^[A-Za-z0-9_\-+/=]+$")
    auth: str = Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_\-+/=]+$")


class Subscribe(BaseModel):
    # Browsers also send "expirationTime", which is not kept.
    model_config = ConfigDict(extra="ignore")

    endpoint: str = Field(min_length=1, max_length=1_000)
    keys: Keys


class Unsubscribe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    endpoint: str = Field(min_length=1, max_length=1_000)


class PushKey(BaseModel):
    # null: alerts are not set up on the server.
    public_key: str | None


class Alerts(AlertValues):
    version: int
    # Devices that receive alerts.
    devices: int
    set_up: bool


class SaveAlerts(AlertValues):
    version: int = Field(ge=0)


class AlertsSaved(BaseModel):
    alerts: Alerts
    event_id: uuid.UUID | None


@router.get("/api/push/key", response_model=PushKey)
async def key(request: Request, current: CurrentUser) -> PushKey:
    settings = request.app.state.settings
    ready = settings.vapid_private_key is not None
    return PushKey(public_key=settings.vapid_public_key if ready else None)


@router.post("/api/push/subscribe", status_code=204)
async def subscribe(body: Subscribe, request: Request, current: CurrentUser) -> None:
    db, user_id = current.db, current.user.id
    await enforce_rate_limit(request.app.state.redis, f"push:{user_id}", SUBSCRIBES_A_MINUTE, 60)
    if not allowed_endpoint(body.endpoint):
        raise AppError("validation_error", "That is not a browser push address.", 422)
    existing = (
        await db.scalars(
            select(PushSubscription).where(
                PushSubscription.user_id == user_id, PushSubscription.endpoint == body.endpoint
            )
        )
    ).one_or_none()
    if existing is None:
        count = await db.scalar(select(func.count()).where(PushSubscription.user_id == user_id))
        if int(count or 0) >= MOST_DEVICES:
            raise AppError(
                "too_many_devices", "Alerts are already on for 10 devices.", status_code=409
            )
        existing = PushSubscription(user_id=user_id, endpoint=body.endpoint)
        db.add(existing)
    existing.p256dh = body.keys.p256dh
    existing.auth = vault.seal(request.app.state.settings, body.keys.auth)
    existing.session_family = current.session_id
    try:
        await db.flush()
    except Exception as error:
        # The same browser address held for another account.
        if "uq_push_subscriptions_endpoint" in str(getattr(error, "orig", "")):
            raise AppError(
                "conflict", "This device already gets another account's alerts.", status_code=409
            ) from None
        raise


@router.delete("/api/push/subscribe", status_code=204)
async def unsubscribe(body: Unsubscribe, current: CurrentUser) -> None:
    await current.db.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == current.user.id,
            PushSubscription.endpoint == body.endpoint,
        )
    )


async def _shown(request: Request, current: CurrentUser) -> Alerts:
    db, user_id = current.db, current.user.id
    stored = await db.get(UserSettings, user_id)
    devices = await db.scalar(select(func.count()).where(PushSubscription.user_id == user_id))
    return Alerts(
        **alert_settings.values_of(stored).model_dump(),
        version=stored.version if stored else 0,
        devices=int(devices or 0),
        set_up=request.app.state.settings.vapid_private_key is not None,
    )


@router.get("/api/settings/alerts", response_model=Alerts)
async def alerts(request: Request, current: CurrentUser) -> Alerts:
    return await _shown(request, current)


@router.put("/api/settings/alerts", response_model=AlertsSaved)
async def save(body: SaveAlerts, request: Request, current: CurrentUser) -> AlertsSaved:
    event = await history.apply_change(
        current.db,
        current.user.id,
        "alerts",
        current.user.id,
        body.model_dump(exclude={"version"}),
        expected_version=body.version,
    )
    return AlertsSaved(alerts=await _shown(request, current), event_id=event.id if event else None)
