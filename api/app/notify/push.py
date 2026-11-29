"""Sends one web push message, encrypted for the device (RFC 8291).

Only the browsers' own push services are ever contacted: a subscription pointing anywhere
else is refused, so a stored address cannot make the server call other places (SSRF).
"""

import asyncio
import base64
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import structlog
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid01
from pywebpush import WebPushException, webpush

from app.config import Settings
from app.integrations import secrets as vault

# Push services of Chrome and Android, Firefox, Edge and Safari.
PUSH_HOSTS = ("fcm.googleapis.com", "web.push.apple.com")
PUSH_HOST_ENDINGS = (".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")
LONGEST_ENDPOINT = 1_000
TIMEOUT_SECONDS = 10.0
# How long the push service keeps a message for a device that is offline.
KEEP_SECONDS = 12 * 3600
# The service says the subscription no longer exists.
GONE = (404, 410)

log = structlog.get_logger("nxtrole.push")


def allowed_endpoint(url: str) -> bool:
    if len(url) > LONGEST_ENDPOINT:
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and port in (None, 443)
        and parts.username is None
        and (host in PUSH_HOSTS or host.endswith(PUSH_HOST_ENDINGS))
    )


@dataclass(frozen=True)
class Device:
    endpoint: str
    p256dh: str
    auth: str


@dataclass(frozen=True)
class Message:
    title: str
    body: str
    # A page of the app, such as "/today/fresh".
    url: str


class Gone(Exception):
    """The device unsubscribed: forget it."""


class NotSent(Exception):
    """Worth trying again later."""


class Pusher(Protocol):
    async def send(self, device: Device, message: Message) -> None: ...


class WebPusher:
    def __init__(
        self, private_key: str, subject: str, opened: Callable[[str], str] = lambda value: value
    ) -> None:
        self._key = private_key
        self._subject = subject
        # Reads a device's stored key, which may be encrypted.
        self._opened = opened

    async def send(self, device: Device, message: Message) -> None:
        if not allowed_endpoint(device.endpoint):
            raise Gone
        payload = json.dumps(
            {"title": message.title, "body": message.body, "url": message.url},
            ensure_ascii=False,
        )
        try:
            await asyncio.to_thread(
                webpush,
                {
                    "endpoint": device.endpoint,
                    "keys": {"p256dh": device.p256dh, "auth": self._opened(device.auth)},
                },
                data=payload,
                vapid_private_key=self._key,
                # The library adds to the claims, so each call gets its own.
                vapid_claims={"sub": self._subject},
                timeout=TIMEOUT_SECONDS,
                ttl=KEEP_SECONDS,
            )
        except WebPushException as error:
            status = getattr(error.response, "status_code", None)
            if status in GONE:
                raise Gone from None
            # Only the number: the message can hold the device's address.
            log.warning("push_failed", status=status)
            raise NotSent from None
        except Exception as error:
            log.warning("push_failed", error_type=type(error).__name__)
            raise NotSent from None


def pusher_for(settings: Settings) -> Pusher | None:
    """None when alerts are not set up."""
    if settings.vapid_private_key is None or settings.vapid_public_key is None:
        return None
    return WebPusher(
        settings.vapid_private_key.get_secret_value(),
        settings.vapid_subject or "mailto:owner@localhost",
        lambda stored: vault.unseal(settings, stored),
    )


def _unpadded(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def new_keys() -> tuple[str, str]:
    """A new key pair for alerts: (public, private), in the forms browsers and the library use."""
    vapid = Vapid01()
    vapid.generate_keys()
    private = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    public = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return _unpadded(public), _unpadded(private)
