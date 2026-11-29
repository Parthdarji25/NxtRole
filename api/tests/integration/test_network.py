"""Network (FR-171 to FR-177): import, matching, referral drafts and privacy."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from app.config import Settings
from app.db.models import Contact
from tests.ai_helpers import ByPrompt
from tests.integration.auth_helpers import device, make_user
from tests.integration.factories import owner_session
from tests.integration.pipeline_helpers import Pipeline, pipeline, with_ai
from tests.integration.test_today import scored

# Made up for this test: these people do not exist.
CSV = (
    b"Notes:\n"
    b'"When exporting your connection data, some emails may be missing."\n'
    b"\n"
    b"First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
    b"Test,Alpha,https://www.linkedin.com/in/test-alpha,alpha@example.com,Acme Labs Pvt Ltd,"
    b"Engineer,12 Mar 2024\n"
    b"Test,Beta,https://www.linkedin.com/in/test-beta,,Elsewhere,Designer,01 Jan 2025\n"
    b"Test,Alpha,https://www.linkedin.com/in/test-alpha,alpha@example.com,Acme Labs Pvt Ltd,"
    b"Engineer,12 Mar 2024\n"
    b",,,,Nameless,,\n"
)
REFERRAL = {
    "message": "Hi {name},\n\nI have 4 years with React and saw the Frontend Developer role. "
    "Would you be open to referring me?\n\n[Your name]"
}


@pytest.fixture
def ai() -> ByPrompt:
    return ByPrompt(referral=REFERRAL)


@pytest.fixture
async def flow(test_settings: Settings, ai: ByPrompt) -> AsyncIterator[Pipeline]:
    async with pipeline(with_ai(test_settings), ai) as made:
        await made.me.profile()
        yield made


async def load(
    flow: Pipeline, raw: bytes = CSV, status: int = 200, query: str = ""
) -> dict[str, Any]:
    response = await flow.me.client.put(
        f"/api/contacts/import{query}", content=raw, headers=flow.me.device.headers
    )
    assert response.status_code == status, response.text
    return dict(response.json())


async def test_import_keeps_names_and_companies_but_no_email(
    flow: Pipeline, test_settings: Settings
) -> None:
    done = await load(flow)

    assert done == {"imported": 2, "skipped": 1, "duplicates": 1}
    async with owner_session(test_settings) as db:
        rows = (await db.scalars(select(Contact))).all()
    assert {row.full_name for row in rows} == {"Test Alpha", "Test Beta"}
    stored = " ".join(str(vars(row)) for row in rows)
    assert "alpha@example.com" not in stored


async def test_people_at_top_matches_and_the_companies_with_nobody(flow: Pipeline) -> None:
    acme = await scored(flow.me, "Frontend Developer", 88)
    other = await flow.me.company("Nobody Works")
    await scored(flow.me, "React Developer", 85, company_id=other)
    await scored(flow.me, "Low Match", 40)
    await load(flow)

    found = await flow.me.get("/api/contacts")

    [match] = found["matches"]
    assert (match["job_id"], match["company"]) == (acme, "Acme Labs")
    assert [p["name"] for p in match["people"]] == ["Test Alpha"]
    assert found["no_one_at"] == ["Nobody Works"]
    assert (found["total"], found["days_old"], found["stale"]) == (2, 0, False)
    today = await flow.me.get("/api/brief/today")
    assert "referral" in [need["kind"] for need in today["needs"]]


async def test_a_referral_never_tells_the_ai_who_it_is_for(flow: Pipeline, ai: ByPrompt) -> None:
    job_id = await scored(flow.me, "Frontend Developer", 88)
    await load(flow)
    [match] = (await flow.me.get("/api/contacts"))["matches"]
    [person] = match["people"]

    drafted = await flow.do("POST", f"/api/contacts/{person['id']}/draft", {"job_id": job_id})

    assert drafted["draft"].startswith("Hi Test,")
    sent = ai.everything_sent()
    assert "{name}" in sent
    for secret in ("Alpha", "test-alpha", "alpha@example.com", "Meera"):
        assert secret not in sent
    asked = await flow.do(
        "POST", f"/api/contacts/{person['id']}/asked", {"version": drafted["version"]}
    )
    [match] = (await flow.me.get("/api/contacts"))["matches"]
    assert match["people"][0]["asked_at"] is not None
    # A later import keeps who was asked.
    await load(flow, query="?replace=true")
    [match] = (await flow.me.get("/api/contacts"))["matches"]
    assert match["people"][0]["asked_at"] is not None
    assert asked["event_id"] is not None


async def test_asking_can_be_undone(flow: Pipeline) -> None:
    await scored(flow.me, "Frontend Developer", 88)
    await load(flow)
    [match] = (await flow.me.get("/api/contacts"))["matches"]
    [person] = match["people"]

    asked = await flow.do(
        "POST", f"/api/contacts/{person['id']}/asked", {"version": person["version"]}
    )
    await flow.do("POST", f"/api/events/{asked['event_id']}/undo")

    [match] = (await flow.me.get("/api/contacts"))["matches"]
    assert match["people"][0]["asked_at"] is None


async def test_a_message_with_an_unknown_number_is_not_saved(flow: Pipeline, ai: ByPrompt) -> None:
    job_id = await scored(flow.me, "Frontend Developer", 88)
    await load(flow)
    [match] = (await flow.me.get("/api/contacts"))["matches"]
    ai.answers["referral"] = [{"message": "Hi {name}, I led 30 engineers."}]

    refused = await flow.do(
        "POST", f"/api/contacts/{match['people'][0]['id']}/draft", {"job_id": job_id}, 502
    )

    assert refused["detail"]["code"] == "claims_unchecked"


async def test_replacing_and_deleting_need_confirming(
    flow: Pipeline, test_settings: Settings
) -> None:
    await load(flow)

    again = await load(flow, status=409)
    assert again["detail"]["code"] == "confirm_replace"
    await load(flow, query="?replace=true")
    await flow.do("DELETE", "/api/contacts", status=422)
    removed = await flow.do("DELETE", "/api/contacts?confirm=true")

    assert removed == {"removed": 2}
    assert (await flow.me.get("/api/contacts"))["total"] == 0


@pytest.mark.parametrize(
    ("raw", "status", "code"),
    [
        (b"", 422, "bad_csv"),
        (b"PK\x03\x04zip", 422, "bad_csv"),
        (b"a,b\n1,2\n", 422, "bad_csv"),
        (b"x" * (2 * 1024 * 1024 + 2_000), 413, "too_large"),
    ],
)
async def test_a_bad_file_is_explained(flow: Pipeline, raw: bytes, status: int, code: str) -> None:
    refused = await load(flow, raw, status)

    assert refused["detail"]["code"] == code


async def test_an_old_export_is_pointed_out_and_contacts_are_private(
    flow: Pipeline, test_settings: Settings
) -> None:
    await load(flow)
    async with owner_session(test_settings) as db:
        await db.execute(update(Contact).values(created_at=datetime.now(UTC) - timedelta(days=100)))
        first = (await db.scalars(select(Contact.id))).first()

    found = await flow.me.get("/api/contacts")
    today = await flow.me.get("/api/brief/today")
    await make_user(test_settings, "other@example.com")
    other = await device(flow.me.client, "other@example.com")

    assert (found["stale"], found["days_old"]) == (True, 100)
    assert "network" in [need["kind"] for need in today["needs"]]
    theirs = await flow.do("GET", "/api/contacts", headers=other.headers)
    assert theirs["total"] == 0
    await flow.do(
        "POST", f"/api/contacts/{first}/asked", {"version": 1}, 404, headers=other.headers
    )
