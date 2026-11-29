"""Google's sign-in and calendar addresses (D-023, D-031). Checked against Google's
documentation on 29 Nov 2026. Only events are ever written, with no guests and no emails."""

import base64
import hashlib
from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import Settings
from app.core.errors import AppError

AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"  # noqa: S105  (an address)
REVOKE = "https://oauth2.googleapis.com/revoke"
EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
TIMEOUT_SECONDS = 8.0


class Reconnect(Exception):
    """Google no longer accepts the saved sign-in (expired or switched off)."""


class Unavailable(Exception):
    """Google could not be reached or refused for now."""


class Gone(Exception):
    """The event is no longer in the calendar."""


def set_up(settings: Settings) -> bool:
    return bool(
        settings.google_oauth_client_id
        and settings.google_oauth_client_secret
        and settings.app_encryption_key
    )


def redirect_uri(settings: Settings) -> str:
    return f"{settings.public_url}/api/integrations/calendar/callback"


def challenge(verifier: str) -> str:
    """PKCE: Google checks that whoever redeems the code started the sign-in."""
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def authorization_url(settings: Settings, state: str, verifier: str) -> str:
    query = urlencode(
        {
            "client_id": settings.google_oauth_client_id,
            "redirect_uri": redirect_uri(settings),
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            # Always gives a new long-lived token.
            "prompt": "consent",
            "state": state,
            "code_challenge": challenge(verifier),
            "code_challenge_method": "S256",
        }
    )
    return f"{AUTHORIZE}?{query}"


def _secret(settings: Settings) -> str:
    assert settings.google_oauth_client_secret is not None  # noqa: S101  (checked by set_up)
    return settings.google_oauth_client_secret.get_secret_value()


async def _send(client: httpx.AsyncClient, method: str, url: str, **options: Any) -> httpx.Response:
    try:
        return await client.request(method, url, timeout=TIMEOUT_SECONDS, **options)
    except httpx.HTTPError as error:
        raise Unavailable(type(error).__name__) from None


def _body(response: httpx.Response) -> dict[str, Any]:
    try:
        found = response.json()
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


async def exchange(client: httpx.AsyncClient, settings: Settings, code: str, verifier: str) -> str:
    """The long-lived token for the code Google sent back."""
    response = await _send(
        client,
        "POST",
        TOKEN,
        data={
            "client_id": settings.google_oauth_client_id,
            "client_secret": _secret(settings),
            "code": code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri(settings),
        },
    )
    body = _body(response)
    if response.status_code != 200 or not body.get("refresh_token"):
        raise AppError("calendar_failed", "Google did not allow the connection.", 400)
    if SCOPE not in str(body.get("scope", "")).split():
        raise AppError("scope_denied", "Calendar access was not allowed.", 400)
    return str(body["refresh_token"])


async def access_token(client: httpx.AsyncClient, settings: Settings, refresh: str) -> str:
    response = await _send(
        client,
        "POST",
        TOKEN,
        data={
            "client_id": settings.google_oauth_client_id,
            "client_secret": _secret(settings),
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        },
    )
    body = _body(response)
    if body.get("error") == "invalid_grant":
        raise Reconnect
    if response.status_code != 200 or not body.get("access_token"):
        raise Unavailable(f"token {response.status_code}")
    return str(body["access_token"])


async def revoke(client: httpx.AsyncClient, token: str) -> None:
    """Best effort: the token is deleted here whatever Google says."""
    try:
        await _send(client, "POST", REVOKE, data={"token": token})
    except Unavailable:
        return


async def event(
    client: httpx.AsyncClient,
    token: str,
    method: str,
    event_id: str = "",
    body: dict[str, Any] | None = None,
) -> str:
    """Adds, changes or removes one event. Returns its id."""
    url = f"{EVENTS}/{event_id}" if event_id else EVENTS
    response = await _send(
        client,
        method,
        url,
        params={"sendUpdates": "none"},
        json=body,
        headers={"Authorization": f"Bearer {token}"},
    )
    if response.status_code in (404, 410):
        raise Gone
    if response.status_code == 401:
        raise Reconnect
    if response.status_code >= 300:
        raise Unavailable(f"calendar {response.status_code}")
    return str(_body(response).get("id") or event_id)
