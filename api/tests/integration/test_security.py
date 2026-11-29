"""Attacks from the penetration checklist (docs/security/pentest-2026-11-30.md) that no
other test covers."""

import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import func, select

from app.config import Settings
from app.db.models import Company, Job
from tests.integration.factories import owner_session
from tests.integration.matching_world import World, world

HOSTILE = (
    "'; DROP TABLE jobs; --",
    '" OR 1=1 --',
    r"100% _ \ %s %(x)s",
    "<script>alert(1)</script>",
    "$(rm -rf /) `id`",
    "../../../../etc/passwd",
)


@pytest.fixture
async def me(test_settings: Settings) -> AsyncIterator[World]:
    async with world(test_settings) as made:
        yield made


@pytest.mark.parametrize("text", HOSTILE)
async def test_hostile_words_in_search_and_fields_are_only_words(
    me: World, test_settings: Settings, text: str
) -> None:
    await me.job("Frontend Developer")

    search = await me.call("GET", "/api/search", params={"q": text})
    listed = await me.call("GET", "/api/jobs", params={"company": str(uuid.uuid4()), "q": text})
    added = await me.call(
        "POST", "/api/jobs", {"title": text, "company": f"Co {text}", "add_anyway": True}
    )

    assert search.status_code == 200, search.text
    assert listed.status_code in (200, 422), listed.text
    assert added.status_code in (201, 422), added.text
    async with owner_session(test_settings) as db:
        assert int(await db.scalar(select(func.count()).select_from(Job)) or 0) >= 1
        assert await db.scalar(select(func.count()).select_from(Company))


@pytest.mark.parametrize(
    "address",
    [
        "/api/files/..%2F..%2F.env",
        "/api/files/%2e%2e%2f%2e%2e%2fetc%2fpasswd",
        "/api/documents/..%5C..%5Cwin.ini",
        "/api/resume/..%2F..%2Fsecrets/tex",
    ],
)
async def test_a_path_in_an_id_leads_nowhere(me: World, address: str) -> None:
    response = await me.call("GET", address)

    assert response.status_code in (404, 422)
    assert "root:" not in response.text and "SECRET" not in response.text


async def test_another_website_gets_no_permission_to_read_answers(me: World) -> None:
    preflight = await me.client.options(
        "/api/me",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    answer = await me.call("GET", "/api/me", headers={"Origin": "https://evil.example"})

    for response in (preflight, answer):
        assert "access-control-allow-origin" not in response.headers
        assert "access-control-allow-credentials" not in response.headers


async def test_every_answer_carries_the_security_headers(me: World) -> None:
    for path in ("/api/me", "/api/health/ready", "/api/nothing-here"):
        headers = (await me.call("GET", path)).headers

        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["referrer-policy"] == "no-referrer"
        assert headers["strict-transport-security"].startswith("max-age=")
        assert headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
        assert headers["cache-control"] == "no-store"
