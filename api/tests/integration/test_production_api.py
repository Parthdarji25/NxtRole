"""Phase 15 against the real database: the scheduled-run health, direct uploads and the
closing of a host's public roles."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from importlib import import_module

import pytest
from sqlalchemy import text

from app.config import Settings
from app.db.models import AgentRun
from app.db.session import create_engine
from tests.integration.factories import owner_session
from tests.integration.matching_world import World, world

PDF = "application/pdf"


@pytest.fixture
async def me(test_settings: Settings) -> AsyncIterator[World]:
    async with world(test_settings) as made:
        yield made


async def finished(me: World, ago: timedelta, kind: str = "radar", status: str = "done") -> None:
    async with owner_session(me.settings) as db:
        db.add(
            AgentRun(
                user_id=me.user_id,
                kind=kind,
                status=status,
                finished_at=datetime.now(UTC) - ago,
            )
        )


async def test_health_says_whether_the_runs_still_happen(me: World) -> None:
    async def asked() -> tuple[int, str]:
        response = await me.client.get("/api/health/schedule")
        body = response.json()
        return response.status_code, body.get("status") or body["detail"]["code"]

    assert await asked() == (200, "never")
    await finished(me, timedelta(hours=30))
    await finished(me, timedelta(minutes=5), status="failed")
    await finished(me, timedelta(minutes=5), kind="pack")
    assert await asked() == (503, "schedule_late")
    await finished(me, timedelta(hours=1), kind="morning")
    assert await asked() == (200, "ok")


class CloudStore:
    """Gives upload addresses as the cloud store does, and holds what arrives."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def upload_address(self, path: str) -> str | None:
        return f"https://files.example/upload/{path}?token=t"

    async def create(self, path: str, data: bytes) -> bool:
        self.files[path] = data
        return True

    async def read(self, path: str) -> bytes | None:
        return self.files.get(path)

    async def delete(self, path: str) -> None:
        self.files.pop(path, None)

    async def delete_folder(self, folder: str) -> None:
        self.files.clear()


async def test_a_file_sent_straight_to_the_store_is_still_checked(me: World) -> None:
    cloud = CloudStore()
    me.client._transport.app.state.storage = cloud  # type: ignore[attr-defined]
    asked = await me.call(
        "POST", "/api/files/uploads", {"filename": "r.pdf", "content_type": PDF, "size": 10}
    )
    assert asked.status_code == 201, asked.text
    upload = asked.json()
    assert upload["upload_url"].startswith("https://files.example/upload/")
    path = upload["upload_url"].split("/upload/")[1].split("?")[0]
    # Larger than was announced, as only the store saw it.
    await cloud.create(path, b"%PDF-" + b"x" * (5 * 1024 * 1024))

    done = await me.call("POST", f"/api/files/{upload['file_id']}/complete")

    assert (done.status_code, done.json()["detail"]["code"]) == (413, "file_too_large")
    assert cloud.files == {}


async def test_the_hosts_public_roles_lose_every_right(test_settings: Settings) -> None:
    migration = import_module("migrations.versions.0016_production")
    engine = create_engine(test_settings.require_migration_database_url())
    async with engine.connect() as connection:
        transaction = await connection.begin()
        # Made and undone inside one transaction: nothing stays behind.
        await connection.execute(text("CREATE ROLE anon NOLOGIN"))
        await connection.execute(text("GRANT SELECT ON jobs, users TO anon"))
        await connection.execute(text(migration.CLOSE_PUBLIC_ROLES))
        left = await connection.scalar(
            text(
                "SELECT has_table_privilege('anon', 'jobs', 'SELECT') "
                "OR has_table_privilege('anon', 'users', 'SELECT')"
            )
        )
        await transaction.rollback()
    await engine.dispose()

    assert left is False
