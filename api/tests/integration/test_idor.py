"""Every address that names a record, tried by another signed-in person with the owner's
real ids (T-IDOR-1, E-70). Each must answer "not found" and change nothing.

The list of addresses comes from the API's own description, so a new address cannot be
forgotten: the test fails until it knows which record it names.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

import pytest
from sqlalchemy import select

from app.config import Settings
from app.db.base import Base
from app.main import create_app
from app.privacy import export
from tests.ai_helpers import ByPrompt
from tests.integration.factories import add_job, one_row_in_every_table, owner_session
from tests.integration.matching_world import World, world
from tests.integration.pipeline_helpers import with_ai, with_integrations

# Records everyone shares: public company information and the job sources.
SHARED = {
    "/api/companies/{company_id}/brief",
    "/api/companies/{company_id}/research",
    "/api/sources/{source_id}/retry",
}
# The path's name for a record, and the table its id lives in.
TABLE_OF = {
    "application_id": "applications",
    "chat_id": "chats",
    "message_id": "chat_messages",
    "watch_id": "company_watches",
    "contact_id": "contacts",
    "document_id": "documents",
    "resume_id": "documents",
    "event_id": "events",
    "file_id": "files",
    "email_id": "inbound_emails",
    "log_id": "interview_logs",
    "question_id": "interview_questions",
    "token_id": "mcp_tokens",
    "mock_id": "mock_interviews",
    "version_id": "profile_versions",
    "proposal_id": "proposals",
    "rule_id": "rules",
    "run_id": "agent_runs",
    "task_id": "tasks",
}


@pytest.fixture
async def attacker(test_settings: Settings) -> AsyncIterator[World]:
    async with world(with_integrations(with_ai(test_settings)), transport=ByPrompt()) as made:
        await made.profile()
        yield made


async def victim_records(settings: Settings) -> tuple[uuid.UUID, dict[str, str]]:
    owner = await one_row_in_every_table(settings, "victim@example.com")
    async with owner_session(settings) as db:
        private = await add_job(db, added_by=owner)
        found = {}
        for name, table in TABLE_OF.items():
            rows = Base.metadata.tables[table]
            found[name] = str(
                await db.scalar(select(rows.c.id).where(rows.c.user_id == owner).limit(1))
            )
        sessions = Base.metadata.tables["refresh_tokens"]
        found["family_id"] = str(
            await db.scalar(select(sessions.c.family_id).where(sessions.c.user_id == owner))
        )
        jobs = Base.metadata.tables["background_jobs"]
        parse = str(await db.scalar(select(jobs.c.id).where(jobs.c.user_id == owner)))
    found |= {"job_id": str(private.id), "parse_job_id": parse}
    found |= {"round_id": str(uuid.uuid4()), "day": date(2026, 11, 29).isoformat()}
    return owner, found


def sample(schema: dict[str, Any], parts: dict[str, Any], ids: dict[str, str]) -> Any:
    """A value the schema accepts, so that the request reaches the ownership check."""
    if "$ref" in schema:
        return sample(parts[schema["$ref"].rsplit("/", 1)[1]], parts, ids)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema:
        options = [each for each in schema["anyOf"] if each.get("type") != "null"]
        return sample(options[0], parts, ids)
    kind = schema.get("type")
    if kind == "object":
        wanted = schema.get("required", [])
        return {
            name: ids[name]
            if name in ids and schema["properties"][name].get("format") == "uuid"
            else sample(schema["properties"][name], parts, ids)
            for name in wanted
        }
    if kind == "array":
        item = schema.get("items", {})
        return [sample(item, parts, ids) for _ in range(schema.get("minItems", 0))]
    if kind == "integer" or kind == "number":
        return max(1, schema.get("minimum", 1))
    if kind == "boolean":
        return True
    if schema.get("format") == "uuid":
        return str(uuid.uuid4())
    if schema.get("format") == "date":
        return date(2026, 11, 28).isoformat()
    return "x" * max(1, schema.get("minLength", 1))


# Bodies whose rules a schema cannot say.
BODIES: dict[tuple[str, str], dict[str, Any]] = {
    ("post", "/api/applications/{application_id}/move"): {
        "to_stage": "closed",
        "close_reason": "rejected",
        "version": 1,
    },
    ("post", "/api/applications/{application_id}/rounds"): {
        "kind": "technical",
        "date": "2026-12-10",
        "time": "3:00 PM",
        "version": 1,
    },
    ("patch", "/api/applications/{application_id}/rounds/{round_id}"): {
        "status": "done",
        "version": 1,
    },
    ("put", "/api/applications/{application_id}/offer"): {
        "offer": {"fixed": 1_000_000, "reply_by": "2026-12-20"},
        "version": 1,
    },
    ("patch", "/api/company-watches/{watch_id}"): {"alerts_on": False},
    ("put", "/api/jobs/{job_id}/state"): {"saved": True},
    ("patch", "/api/rules/{rule_id}"): {"version": 1, "status": "active"},
}


def addresses(settings: Settings) -> list[tuple[str, str, dict[str, Any], dict[str, Any]]]:
    spec = create_app(settings).openapi()
    parts = spec.get("components", {}).get("schemas", {})
    return [
        (method, path, operation, parts)
        for path, operations in sorted(spec["paths"].items())
        if "{" in path and path not in SHARED
        for method, operation in operations.items()
    ]


async def everything_of(settings: Settings, owner: uuid.UUID) -> dict[str, Any]:
    async with owner_session(settings) as db:
        return await export.tables(db, owner)


async def test_another_persons_ids_are_never_found(
    attacker: World, test_settings: Settings
) -> None:
    owner, ids = await victim_records(test_settings)
    before = await everything_of(test_settings, owner)
    wrong: list[str] = []
    tried = 0
    for method, path, operation, parts in addresses(attacker.settings):
        values = dict(ids)
        if path.startswith("/api/profile/parse/"):
            values["job_id"] = ids["parse_job_id"]
        names = [p["name"] for p in operation.get("parameters", []) if p["in"] == "path"]
        missing = [name for name in names if name not in values]
        assert missing == [], f"{method} {path}: say which record {missing} names"
        address = path.format(**values)
        query = {
            p["name"]: values.get(p["name"], "1")
            for p in operation.get("parameters", [])
            if p["in"] == "query" and p.get("required")
        }
        content = operation.get("requestBody", {}).get("content", {})
        body = None
        if "application/json" in content:
            body = BODIES.get((method, path)) or sample(
                content["application/json"]["schema"], parts, values
            )
        # An upload's lock is the one-time pass in the address, not the sign-in.
        upload = path == "/api/files/{file_id}/content"
        expected = {401, 403, 404} if upload else {404}
        response = await attacker.call(method.upper(), address, body, params=query)
        tried += 1
        if response.status_code not in expected:
            wrong.append(f"{method.upper()} {path}: {response.status_code} {response.text[:200]}")

    assert tried > 60
    assert wrong == [], "\n".join(wrong)
    assert await everything_of(test_settings, owner) == before
