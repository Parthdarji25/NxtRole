"""Export, deletion, clean-up and the limits that protect them (FR-202 to FR-204, E-35,
E-36). The rows are tiny made-up ones in the test database."""

import io
import json
import uuid
import zipfile
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import func, select, text, update

from app.agents import runner
from app.config import Settings
from app.core.redis import create_redis
from app.db.base import Base
from app.db.models import (
    AgentRun,
    AiUsage,
    Chat,
    File,
    IdempotencyKey,
    Job,
    McpCall,
    McpToken,
    PushSubscription,
    User,
    UserJobState,
)
from app.db.session import create_engine, create_session_factory, set_current_user
from app.files.storage import LocalStorage, storage_path
from app.integrations import secrets as vault
from app.integrations.gmail import router as gmail
from app.privacy import export, retention
from tests.integration.auth_helpers import PASSWORD, api, device, make_user
from tests.integration.factories import one_row_in_every_table, owner_session
from tests.integration.matching_world import World, world

NOW = datetime.now(UTC)
OWNED = sorted(name for name, table in Base.metadata.tables.items() if "user_id" in table.c)


@pytest.fixture
async def me(test_settings: Settings) -> AsyncIterator[World]:
    async with world(test_settings) as made:
        yield made


async def rows_of(settings: Settings, user_id: uuid.UUID) -> dict[str, int]:
    async with owner_session(settings) as db:
        found = {}
        for name in OWNED:
            table = Base.metadata.tables[name]
            counted = await db.scalar(
                select(func.count()).select_from(table).where(table.c.user_id == user_id)
            )
            found[name] = int(counted or 0)
        return found


def unzip(data: bytes) -> dict[str, Any]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {
            name: json.loads(archive.read(name)) if name.endswith(".json") else archive.read(name)
            for name in archive.namelist()
        }


async def test_export_contains_all_user_tables_only(
    test_settings: Settings, tmp_path: Path
) -> None:
    """E-35: every module's records, and nobody else's."""
    mine = await one_row_in_every_table(test_settings, "first@example.com")
    theirs = await one_row_in_every_table(test_settings, "second@example.com")
    engine = create_engine(test_settings.database_url.get_secret_value())
    sessions = create_session_factory(engine)

    async with sessions.begin() as db:
        await set_current_user(db, mine)
        found = unzip(await export.build(db, LocalStorage(tmp_path), mine))
    await engine.dispose()

    assert set(export.LEFT_OUT) <= set(OWNED)
    for name in OWNED:
        if name not in export.LEFT_OUT:
            assert len(found[f"data/{name}.json"]) == 1, name
    assert found["data/account.json"][0]["email"] == "first@example.com"
    assert len(found["data/jobs.json"]) == 1
    everything = json.dumps({k: v for k, v in found.items() if k.endswith(".json")})
    assert str(theirs) not in everything and "second@example.com" not in everything
    keys = {key for k, v in found.items() if k.endswith(".json") for row in v for key in row}
    assert not keys & export.HIDDEN_COLUMNS


async def test_the_export_is_downloaded_with_the_owners_files(
    me: World, test_settings: Settings
) -> None:
    await me.profile()
    storage = LocalStorage(test_settings.storage_dir)
    async with owner_session(test_settings) as db:
        record = (await db.scalars(select(File).where(File.user_id == me.user_id))).one()
        record.status = "ready"
        record.storage_path = storage_path(me.user_id, record.id)
        record.original_name = "../../My résumé.pdf"
        path = record.storage_path
    await storage.create(path, b"%PDF-made-up")

    response = await me.call("POST", "/api/account/export")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert "attachment" in response.headers["content-disposition"]
    found = unzip(response.content)
    [name] = [name for name in found if name.startswith("files/")]
    assert found[name] == b"%PDF-made-up"
    assert ".." not in name and name.count("/") == 1
    assert "password_hash" not in json.dumps(found["data/account.json"])


async def test_exports_are_limited(me: World) -> None:
    codes = [(await me.call("POST", "/api/account/export")).status_code for _ in range(6)]

    assert codes == [200] * 5 + [429]


async def delete(me: World, **body: str) -> Any:
    wanted = {"password": PASSWORD, "confirm": "DELETE"} | body
    return await me.call("POST", "/api/account/delete", wanted)


async def test_delete_account_leaves_no_rows_or_files(me: World, test_settings: Settings) -> None:
    """E-36."""
    other = await one_row_in_every_table(test_settings, "other@example.com")
    await me.profile()
    private = await me.job("My own job", added_by=me.user_id)
    applied = await me.call("POST", f"/api/jobs/{private}/applied")
    assert applied.status_code == 200, applied.text
    storage = LocalStorage(test_settings.storage_dir)
    await storage.create(storage_path(me.user_id, uuid.uuid4()), b"an upload")
    async with owner_session(test_settings) as db:
        run = AgentRun(user_id=me.user_id, kind="pack")
        db.add(run)
        await db.flush()
        await db.execute(
            text(
                "INSERT INTO langgraph.checkpoints "
                "(thread_id, checkpoint_ns, checkpoint_id, checkpoint, metadata) "
                "VALUES (:thread, '', '1', '{}', '{}')"
            ),
            {"thread": str(run.id)},
        )

    response = await delete(me)

    assert response.status_code == 204, response.text
    assert "__Secure-nr_refresh" in response.headers["set-cookie"]
    assert set((await rows_of(test_settings, me.user_id)).values()) == {0}
    assert not (test_settings.storage_dir / str(me.user_id)).exists()
    async with owner_session(test_settings) as db:
        assert await db.get(User, me.user_id) is None
        assert await db.get(Job, private) is None
        steps = await db.scalar(text("SELECT count(*) FROM langgraph.checkpoints"))
    assert steps == 0
    # The sign-in is gone at once, and signing in again fails.
    assert (await me.call("GET", "/api/me")).status_code == 401
    again = await me.client.post(
        "/api/auth/login", json={"email": "owner@example.com", "password": PASSWORD}
    )
    assert again.status_code == 401
    # Nobody else lost anything.
    kept = await rows_of(test_settings, other)
    assert all(count == 1 for count in kept.values()), kept


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"password": "not the password"}, 401, "invalid_credentials"),
        ({"confirm": "delete please"}, 422, "validation_error"),
    ],
)
async def test_deleting_needs_the_password_and_the_word(
    me: World, test_settings: Settings, body: dict[str, str], status: int, code: str
) -> None:
    response = await delete(me, **body)

    assert (response.status_code, response.json()["detail"]["code"]) == (status, code)
    async with owner_session(test_settings) as db:
        assert await db.get(User, me.user_id) is not None


async def test_password_guessing_on_deletion_is_limited(me: World) -> None:
    codes = [(await delete(me, password="wrong one")).status_code for _ in range(6)]

    assert codes[-1] == 429


async def test_a_run_waiting_when_the_account_goes_does_nothing(
    me: World, test_settings: Settings
) -> None:
    async with owner_session(test_settings) as db:
        run = AgentRun(
            user_id=me.user_id,
            kind="research",
            status="queued",
            input={"company_id": str(me.company_id)},
        )
        db.add(run)
        await db.flush()
        run_id = run.id
    assert (await delete(me)).status_code == 204

    engine = create_engine(test_settings.database_url.get_secret_value())
    redis = create_redis(test_settings.redis_url.get_secret_value())
    parts = runner.Parts(
        settings=test_settings,
        sessions=create_session_factory(engine),
        redis=redis,
        ai_transport=None,  # type: ignore[arg-type]
        fetch_page=None,  # type: ignore[arg-type]
    )
    waiting = await runner.waiting(parts.sessions, me.user_id)
    ran = await runner.run(parts, me.user_id, run_id)
    await redis.aclose()
    await engine.dispose()

    assert (waiting, ran) == ([], None)


async def test_old_records_are_removed_and_recent_ones_kept(
    me: World, test_settings: Settings
) -> None:
    """FR-204: the periods of the Privacy notice."""
    storage = LocalStorage(test_settings.storage_dir)
    closed = NOW - timedelta(days=61)
    forgotten = await me.job("Closed long ago", closed_at=closed)
    saved = await me.job("Closed but saved", closed_at=closed)
    recent = await me.job("Closed last week", closed_at=NOW - timedelta(days=7))
    upload = storage_path(me.user_id, uuid.uuid4())
    await storage.create(upload, b"never finished")
    async with owner_session(test_settings) as db:
        db.add(UserJobState(user_id=me.user_id, job_id=saved, saved=True))
        token = McpToken(
            user_id=me.user_id, name="x", prefix="x", token_hash="h" * 20, scopes=["read:brief"]
        )
        db.add(token)
        await db.flush()
        for days in (91, 1):
            db.add(
                McpCall(
                    user_id=me.user_id,
                    token_id=token.id,
                    tool="get_brief",
                    status="ok",
                    created_at=NOW - timedelta(days=days),
                )
            )
            db.add(
                Chat(user_id=me.user_id, title=str(days), last_used_at=NOW - timedelta(days=days))
            )
        # A few days past the limit: the count is by date, in UTC.
        for days in (405, 1):
            day = NOW.date() - timedelta(days=days)
            db.add(AiUsage(user_id=me.user_id, day=day, provider="groq", model="m"))
        for days in (181, 1):
            db.add(
                AgentRun(user_id=me.user_id, kind="radar", created_at=NOW - timedelta(days=days))
            )
        for name, ends in (("old", NOW - timedelta(hours=1)), ("new", NOW + timedelta(hours=1))):
            db.add(
                IdempotencyKey(
                    user_id=me.user_id,
                    key=f"key-{name}",
                    request_hash="x",
                    status_code=201,
                    response={},
                    expires_at=ends,
                )
            )
        db.add(
            File(
                user_id=me.user_id,
                kind="resume",
                storage_path=upload,
                original_name="x.pdf",
                content_type="application/pdf",
                size_bytes=1,
                status="pending",
                expires_at=NOW - timedelta(hours=1),
            )
        )
    engine = create_engine(test_settings.database_url.get_secret_value())
    sessions = create_session_factory(engine)

    removed = await retention.for_user(sessions, storage, me.user_id, NOW)
    trimmed = await retention.shared(sessions, NOW)
    await engine.dispose()

    left = await rows_of(test_settings, me.user_id)
    assert removed >= 5
    assert (left["mcp_calls"], left["chats"], left["ai_usage"]) == (1, 1, 1)
    assert (left["agent_runs"], left["idempotency_keys"], left["files"]) == (1, 1, 0)
    assert await storage.read(upload) is None
    async with owner_session(test_settings) as db:
        words = {job.id: job.description_text for job in (await db.scalars(select(Job))).all()}
    assert trimmed == 1
    assert words[forgotten] == ""
    assert words[saved] and words[recent]


async def test_too_many_changes_are_slowed_with_a_time_to_retry(
    test_settings: Settings,
) -> None:
    await make_user(test_settings)
    async with api(test_settings, writes_per_minute=10) as client:
        signed = await device(client)
        answers = [
            await client.put(
                "/api/settings/agents",
                headers=signed.headers,
                json={"version": 0, "radar": False},
            )
            for _ in range(11)
        ]
        read = await client.get("/api/settings/agents", headers=signed.headers)

    assert answers[-1].status_code == 429
    assert int(answers[-1].headers["Retry-After"]) > 0
    assert answers[-1].json()["detail"]["code"] == "rate_limited"
    assert read.status_code == 200


async def test_unsigned_webhook_calls_are_limited_by_address(
    me: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gmail, "ADDRESS_CALLS_AN_HOUR", 2)

    codes = [
        (await me.client.post("/api/webhooks/gmail", content=b"{}")).status_code for _ in range(3)
    ]

    assert codes == [401, 401, 429]


async def test_the_alert_key_is_stored_encrypted(test_settings: Settings) -> None:
    keyed = test_settings.model_copy(
        update={"app_encryption_key": SecretStr(Fernet.generate_key().decode())}
    )
    async with world(keyed) as me:
        done = await me.call(
            "POST",
            "/api/push/subscribe",
            {
                "endpoint": "https://fcm.googleapis.com/send/made-up",
                "keys": {"p256dh": "p" * 40, "auth": "plain-auth-key"},
            },
        )
        assert done.status_code == 204, done.text
    async with owner_session(keyed) as db:
        [stored] = (await db.scalars(select(PushSubscription))).all()
        await db.execute(update(PushSubscription).values(auth=stored.auth))

    assert "plain-auth-key" not in stored.auth
    assert vault.unseal(keyed, stored.auth) == "plain-auth-key"
    assert vault.unseal(keyed, "older-plain-value") == "older-plain-value"
    assert vault.seal(test_settings, "no-key") == "no-key"
