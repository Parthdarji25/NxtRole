"""Google Calendar (J13, FR-192, FR-193, E-32). Google is a stand-in that behaves as its
documentation says."""

import json
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import select

from app.config import Settings
from app.db.models import CalendarEvent, OauthConnection
from app.integrations.calendar import google, sync
from tests.integration.factories import owner_session
from tests.integration.pipeline_helpers import Pipeline, pipeline, with_integrations


class Google:
    def __init__(self) -> None:
        self.events: dict[str, dict[str, Any]] = {}
        self.calls: list[tuple[str, str]] = []
        self.queries: list[str] = []
        self.revoked: list[str] = []
        self.expired = False
        self.down = False
        self.scope = google.SCOPE

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        url = str(request.url)
        self.calls.append((request.method, url.split("?")[0]))
        if url.startswith(google.TOKEN):
            form = parse_qs(request.content.decode())
            if form["grant_type"] == ["authorization_code"]:
                assert len(form["code_verifier"][0]) >= 43
                return httpx.Response(200, json={"refresh_token": "refresh-1", "scope": self.scope})
            if self.expired:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "access-1"})
        if url.startswith(google.REVOKE):
            self.revoked.append(parse_qs(request.content.decode())["token"][0])
            return httpx.Response(200)
        assert request.headers["authorization"] == "Bearer access-1"
        self.queries.append(request.url.query.decode())
        last = request.url.path.rsplit("/", 1)[-1]
        if request.method == "POST":
            event_id = f"event-{len(self.events) + 1}"
            self.events[event_id] = json.loads(request.content)
            return httpx.Response(200, json={"id": event_id})
        if last not in self.events:
            return httpx.Response(404)
        if request.method == "PATCH":
            self.events[last] = json.loads(request.content)
            return httpx.Response(200, json={"id": last})
        del self.events[last]
        return httpx.Response(204)


@pytest.fixture
def fake() -> Google:
    return Google()


@pytest.fixture
async def flow(test_settings: Settings, fake: Google) -> AsyncIterator[Pipeline]:
    sync.breaker.succeeded()
    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(fake)) as client,
        pipeline(with_integrations(test_settings), google=client) as made,
    ):
        yield made
    sync.breaker.succeeded()


async def connect(flow: Pipeline) -> str:
    """Signs in to Google as the browser would, and returns where it is sent back to."""
    started = await flow.me.call("POST", "/api/integrations/calendar/connect")
    assert started.status_code == 200, started.text
    query = parse_qs(urlsplit(started.json()["url"]).query)
    assert query["scope"] == [google.SCOPE]
    assert query["access_type"] == ["offline"]
    assert query["redirect_uri"] == ["https://nxtrole.example/api/integrations/calendar/callback"]
    assert query["code_challenge_method"] == ["S256"]
    state = query["state"][0]
    response = await flow.me.client.get(
        "/api/integrations/calendar/callback",
        params={"state": state, "code": "code-1"},
        headers={"cookie": f"nxtrole_google={state}"},
    )
    assert response.status_code == 303, response.text
    return str(response.headers["location"])


async def calendar(flow: Pipeline) -> dict[str, Any]:
    return await flow.me.get("/api/integrations/calendar")


async def test_a_round_is_added_changed_and_removed(flow: Pipeline, fake: Google) -> None:
    application_id = await flow.applied(company="Cal Co")
    location = await connect(flow)
    assert location.endswith("calendar=connected")

    await flow.add_round(application_id, days=5)
    [event] = fake.events.values()
    assert event["summary"].startswith("Interview: Cal Co (")
    assert event["start"]["timeZone"] == "Asia/Kolkata"
    assert "attendees" not in event
    assert all("sendUpdates=none" in query for query in fake.queries)

    card = await flow.card(application_id)
    round_id = card["rounds"][0]["id"]
    changed = await flow.do(
        "PATCH",
        f"/api/applications/{application_id}/rounds/{round_id}",
        {"time": "5:00 PM", "version": card["version"]},
    )
    [event] = fake.events.values()
    assert event["start"]["dateTime"].endswith("17:00:00")
    # Undo in NxtRole is undone in the calendar.
    await flow.do("POST", f"/api/events/{changed['event_id']}/undo")
    [event] = fake.events.values()
    assert event["start"]["dateTime"].endswith("15:00:00")

    card = await flow.card(application_id)
    await flow.do(
        "PATCH",
        f"/api/applications/{application_id}/rounds/{round_id}",
        {"status": "cancelled", "version": card["version"]},
    )
    assert fake.events == {}
    history = [line["text"] for line in (await flow.detail(application_id))["history"]]
    assert "Added to your Google Calendar" in history
    assert "Removed from your Google Calendar" in history
    assert (await calendar(flow))["status"] == "connected"


async def test_the_saved_sign_in_is_encrypted_and_deleted_on_disconnect(
    flow: Pipeline, fake: Google, test_settings: Settings
) -> None:
    await connect(flow)
    async with owner_session(test_settings) as db:
        [row] = (await db.scalars(select(OauthConnection))).all()
    assert "refresh-1" not in row.refresh_token_encrypted
    assert "refresh-1" not in json.dumps(await calendar(flow))

    await flow.do("DELETE", "/api/integrations/calendar", status=204)

    assert fake.revoked == ["refresh-1"]
    assert (await calendar(flow))["status"] == "disconnected"
    async with owner_session(test_settings) as db:
        assert (await db.scalars(select(OauthConnection))).all() == []
        assert (await db.scalars(select(CalendarEvent))).all() == []


async def test_an_expired_sign_in_asks_to_reconnect(flow: Pipeline, fake: Google) -> None:
    """E-32."""
    application_id = await flow.applied(company="Old Co")
    await connect(flow)
    fake.expired = True

    await flow.add_round(application_id)

    shown = await calendar(flow)
    assert (shown["status"], shown["problem"]) == ("needs_reconnect", sync.RECONNECT)
    assert (await flow.card(application_id))["stage"] == "interview"
    today = await flow.me.get("/api/brief/today")
    assert "calendar" in [need["kind"] for need in today["needs"]]


async def test_google_being_down_never_stops_the_pipeline(flow: Pipeline, fake: Google) -> None:
    application_id = await flow.applied(company="Down Co")
    await connect(flow)
    fake.down = True

    await flow.add_round(application_id)

    assert (await flow.card(application_id))["stage"] == "interview"
    assert "could not be reached" in (await calendar(flow))["problem"]
    fake.down = False
    await flow.do("POST", "/api/integrations/calendar/sync", status=202)
    assert len(fake.events) == 1


@pytest.mark.parametrize("problem", ["no cookie", "other cookie", "used state", "no scope"])
async def test_a_sign_in_that_cannot_be_trusted_is_refused(
    flow: Pipeline, fake: Google, problem: str
) -> None:
    if problem == "no scope":
        fake.scope = "https://www.googleapis.com/auth/userinfo.email"
    started = await flow.me.call("POST", "/api/integrations/calendar/connect")
    state = parse_qs(urlsplit(started.json()["url"]).query)["state"][0]
    cookie = {"no cookie": "", "other cookie": "nxtrole_google=else"}.get(
        problem, f"nxtrole_google={state}"
    )

    async def back() -> str:
        response = await flow.me.client.get(
            "/api/integrations/calendar/callback",
            params={"state": state, "code": "code-1"},
            headers={"cookie": cookie},
        )
        return str(response.headers["location"])

    first = await back()
    location = await back() if problem == "used state" else first

    assert location.endswith("calendar=failed")
    if problem != "used state":
        assert (await calendar(flow))["status"] == "disconnected"


async def test_without_google_settings_it_says_so(test_settings: Settings) -> None:
    async with pipeline(test_settings) as flow:
        shown = await flow.me.get("/api/integrations/calendar")
        refused = await flow.do("POST", "/api/integrations/calendar/connect", status=503)

    assert shown["set_up"] is False
    assert refused["detail"]["code"] == "not_set_up"
