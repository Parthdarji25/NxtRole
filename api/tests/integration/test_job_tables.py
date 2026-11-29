"""Shared jobs, private jobs and what the app's database user may do with them (D-028)."""

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import Job, Source
from app.db.session import create_engine, create_session_factory, set_current_user
from tests.integration.factories import add_job, one_row_in_every_table, owner_session

OF_A_JOB = ["jobs", "job_sightings", "job_contact_keys", "trust_checks"]


@pytest.fixture
async def app_sessions(test_settings: Settings) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_engine(test_settings.database_url.get_secret_value())
    yield create_session_factory(engine)
    await engine.dispose()


async def two_people_and_a_private_job(settings: Settings) -> tuple[uuid.UUID, uuid.UUID]:
    """Each person also owns a shared job from the factory: two shared, one private."""
    owner = await one_row_in_every_table(settings, "first@example.com")
    other = await one_row_in_every_table(settings, "second@example.com")
    async with owner_session(settings) as session:
        await add_job(session, added_by=owner)
    return owner, other


async def seen(
    sessions: async_sessionmaker[AsyncSession], user_id: uuid.UUID | None, table: str
) -> int:
    async with sessions.begin() as session:
        if user_id:
            await set_current_user(session, user_id)
        # The table name comes from the list above, not from any input.
        return int(await session.scalar(text(f"SELECT count(*) FROM {table}")) or 0)  # noqa: S608


@pytest.mark.parametrize("table", OF_A_JOB)
async def test_a_job_added_by_hand_is_seen_only_by_its_owner(
    table: str, test_settings: Settings, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    owner, other = await two_people_and_a_private_job(test_settings)

    # The scheduled fetch signs in as nobody, so it can never touch a private job.
    assert await seen(app_sessions, None, table) == 2
    assert await seen(app_sessions, other, table) == 2
    assert await seen(app_sessions, owner, table) == 3


async def test_nobody_can_add_a_private_job_for_someone_else(
    test_settings: Settings, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    owner, other = await two_people_and_a_private_job(test_settings)

    with pytest.raises(ProgrammingError, match="row-level security"):
        async with app_sessions.begin() as session:
            await set_current_user(session, other)
            await add_job_as_app(session, added_by=owner)


async def add_job_as_app(session: AsyncSession, added_by: uuid.UUID) -> None:
    shared = (await session.scalars(select(Job).where(Job.added_by_user_id.is_(None)))).first()
    assert shared is not None
    session.add(
        Job(
            company_id=shared.company_id,
            source_id=shared.source_id,
            external_id="mine",
            added_by_user_id=added_by,
            title="x",
            normalized_title="x",
            content_hash="x",
            fingerprint="x",
        )
    )
    await session.flush()


@pytest.mark.parametrize(
    "statement",
    [
        # Sources are configuration, and a closed job is kept, never deleted.
        "INSERT INTO sources (kind, name) VALUES ('email_alert', 'x')",
        "DELETE FROM sources",
        "DELETE FROM jobs",
        "DELETE FROM companies",
        "DELETE FROM trust_checks",
        "DELETE FROM user_job_states",
    ],
)
async def test_the_app_cannot_remove_jobs_or_change_the_sources(
    statement: str, app_sessions: async_sessionmaker[AsyncSession]
) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with app_sessions.begin() as session:
            await session.execute(text(statement))


async def test_only_the_agreed_sources_exist(
    app_sessions: async_sessionmaker[AsyncSession],
) -> None:
    """FR-025: nothing reads LinkedIn, Naukri or Indeed. "email_alert" is the owner's own
    alert emails, sent by their script (D-019)."""
    async with app_sessions.begin() as session:
        kinds = (await session.scalars(select(Source.kind).order_by(Source.kind))).all()

    assert kinds == ["ashby", "email_alert", "greenhouse", "lever", "manual"]


@pytest.mark.parametrize(
    "values",
    [
        {"salary_min_inr": 20, "salary_max_inr": 10},
        {"experience_min": 5, "experience_max": 2},
        {"remote_type": "sometimes"},
    ],
)
async def test_the_database_refuses_impossible_values(
    values: dict[str, Any], test_settings: Settings
) -> None:
    with pytest.raises(IntegrityError):
        async with owner_session(test_settings) as session:
            await add_job(session, **values)
