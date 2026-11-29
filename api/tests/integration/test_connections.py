"""Tokens and the MCP server (FR-178 to FR-183, D-035). E-49."""

import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import select

from app.config import Settings
from app.connections import server, tokens
from app.db.models import Document, McpCall, McpToken
from tests.integration.factories import owner_session
from tests.integration.pipeline_helpers import Pipeline, pipeline

NOTE = "Ask about on-call"


@pytest.fixture
async def flow(test_settings: Settings) -> AsyncIterator[Pipeline]:
    async with pipeline(test_settings) as made:
        yield made


async def token(flow: Pipeline, *scopes: str) -> dict[str, Any]:
    body = {"name": "Claude on my laptop", "scopes": list(scopes) or list(tokens.SCOPES)}
    return await flow.do("POST", "/api/mcp/tokens", body, 201)


async def rpc(
    flow: Pipeline, secret: str, method: str, params: dict[str, Any] | None = None
) -> tuple[int, dict[str, Any]]:
    response = await flow.me.client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
        headers={
            "authorization": f"Bearer {secret}",
            "accept": "application/json, text/event-stream",
            "mcp-protocol-version": "2025-06-18",
        },
    )
    return response.status_code, json.loads(response.text) if response.text else {}


async def use(
    flow: Pipeline, secret: str, name: str, arguments: dict[str, Any] | None = None
) -> tuple[bool, str]:
    status, answer = await rpc(
        flow, secret, "tools/call", {"name": name, "arguments": arguments or {}}
    )
    assert status == 200, answer
    result = answer["result"]
    text = " ".join(part["text"] for part in result["content"])
    return bool(result.get("isError")), text


async def test_a_token_is_shown_once_and_only_its_hash_is_kept(
    flow: Pipeline, test_settings: Settings
) -> None:
    made = await token(flow, "read:brief")

    listed = await flow.me.get("/api/mcp")
    async with owner_session(test_settings) as db:
        [row] = (await db.scalars(select(McpToken))).all()

    secret = made["token"]
    assert secret.startswith("nxr_live_")
    assert secret not in json.dumps(listed)
    assert listed["tokens"][0]["prefix"] == secret[:14]
    assert row.token_hash == tokens.digest(secret)
    assert secret not in str(vars(row))
    assert {t["name"] for t in listed["tools"]} == {o.name for o in server.OFFERED}


async def test_a_client_reads_the_brief_and_the_call_is_logged(
    flow: Pipeline, test_settings: Settings
) -> None:
    application_id = await flow.applied(company="Brief Co")
    card = await flow.card(application_id)
    await flow.do(
        "PUT",
        f"/api/applications/{application_id}/notes",
        {"notes": NOTE, "version": card["version"]},
    )
    secret = (await token(flow))["token"]

    status, listed = await rpc(flow, secret, "tools/list")
    failed, brief = await use(flow, secret, "get_brief")
    _, applications = await use(flow, secret, "list_applications")
    _, found = await use(flow, secret, "search_notes", {"query": "on-call"})

    assert status == 200
    assert {t["name"] for t in listed["result"]["tools"]} == {o.name for o in server.OFFERED}
    assert (failed, "Today is" in brief) == (False, True)
    # Real ids, and no source marks.
    assert application_id in applications
    assert "[S" not in applications
    assert "Ask about on-call" in found
    calls = (await flow.me.get("/api/mcp"))["calls"]
    assert [c["tool"] for c in calls] == ["search_notes", "list_applications", "get_brief"]
    assert {c["status"] for c in calls} == {"ok"}
    async with owner_session(test_settings) as db:
        rows = (await db.scalars(select(McpCall))).all()
    assert "on-call" not in " ".join(str(vars(row)) for row in rows)


async def test_every_read_tool_answers(flow: Pipeline) -> None:
    job_id = str(await flow.me.job("React Developer"))
    await flow.applied(company="Tool Co")
    secret = (await token(flow))["token"]

    for name, arguments in (
        ("list_jobs", {}),
        ("list_jobs", {"query": "React"}),
        ("get_job", {"job_id": job_id}),
        ("get_prep_brief", {"company": "Tool Co"}),
        ("follow_ups_due", {}),
        ("get_interview_log", {}),
    ):
        failed, text = await use(flow, secret, name, arguments)
        assert not failed, f"{name}: {text}"
    _, listed = await use(flow, secret, "list_jobs")
    assert job_id in listed
    failed, text = await use(flow, secret, "get_job", {"job_id": "nonsense"})
    assert failed
    assert "not_found" in text


async def test_a_scope_is_enforced(flow: Pipeline) -> None:
    secret = (await token(flow, "read:brief"))["token"]

    failed, text = await use(flow, secret, "search_notes", {"query": "anything"})

    assert failed
    assert "forbidden_scope" in text
    [call] = (await flow.me.get("/api/mcp"))["calls"]
    assert call["status"] == "denied"


async def test_a_note_is_saved_as_a_draft_only(flow: Pipeline, test_settings: Settings) -> None:
    secret = (await token(flow, "write:draft"))["token"]

    failed, text = await use(
        flow, secret, "save_draft_note", {"title": "Idea", "text": "Try referrals."}
    )

    assert not failed, text
    async with owner_session(test_settings) as db:
        [document] = (await db.scalars(select(Document))).all()
    assert (document.kind, document.status) == ("note", "draft")
    listed = await flow.me.get("/api/documents")
    assert [d["kind"] for d in listed["documents"]] == ["note"]
    # A note was not written from the owner's facts, so there is nothing to rewrite.
    await flow.do(
        "POST",
        f"/api/documents/{document.id}/rewrite",
        {"version": 1, "tone": "brief"},
        409,
    )


async def test_mcp_revoked_token_rejected(flow: Pipeline) -> None:
    """E-49: switched off, it stops at once."""
    made = await token(flow)
    secret = made["token"]
    assert (await rpc(flow, secret, "tools/list"))[0] == 200

    await flow.do("DELETE", f"/api/mcp/tokens/{made['details']['id']}", status=204)

    status, answer = await rpc(flow, secret, "tools/list")
    assert (status, answer["detail"]["code"]) == (401, "unauthorized")


@pytest.mark.parametrize("secret", ["", "nxr_live_wrong", "something-else"])
async def test_a_missing_or_wrong_token_is_refused(flow: Pipeline, secret: str) -> None:
    status, answer = await rpc(flow, secret, "tools/list")

    assert (status, answer["detail"]["code"]) == (401, "unauthorized")


async def test_a_token_may_not_ask_too_often(
    flow: Pipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server, "CALLS_A_MINUTE", 1)
    secret = (await token(flow))["token"]

    results = [(await rpc(flow, secret, "tools/list"))[0] for _ in range(4)]

    assert results == [200, 200, 200, 429]
    failed, text = await use(flow, (await token(flow))["token"], "get_brief")
    assert (failed, "Today is" in text) == (False, True)
