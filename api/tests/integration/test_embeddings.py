"""Stored vectors of jobs and profiles, with a real database and a stand-in model."""

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.session import create_engine, create_session_factory, set_current_user
from app.jobs.models import Job
from app.matching.index import JOBS_AT_A_TIME, embed_jobs, profile_vector, stored_as
from app.matching.models import ProfileEmbedding
from app.profile.models import ProfileVersion
from tests.integration.auth_helpers import make_user
from tests.integration.factories import add_job, owner_session
from tests.matching_helpers import WordEmbedder

pytestmark = pytest.mark.usefixtures("quick_hashing")


@pytest.fixture
async def sessions(test_settings: Settings) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Connections as the limited user the API uses."""
    engine = create_engine(test_settings.database_url.get_secret_value())
    yield create_session_factory(engine)
    await engine.dispose()


async def stored(settings: Settings) -> dict[uuid.UUID, tuple[bool, str | None]]:
    """Job id -> whether it has a vector, and what it was made with."""
    async with owner_session(settings) as session:
        rows = await session.execute(select(Job.id, Job.embedding.is_not(None), Job.embedded_with))
        return {row[0]: (row[1], row[2]) for row in rows}


async def job(settings: Settings, **values: Any) -> uuid.UUID:
    async with owner_session(settings) as session:
        return (await add_job(session, **values)).id


async def test_open_jobs_get_a_vector_once(
    test_settings: Settings, sessions: async_sessionmaker[AsyncSession]
) -> None:
    ids = [await job(test_settings) for _ in range(JOBS_AT_A_TIME + 1)]
    embedder = WordEmbedder()

    first = await embed_jobs(sessions, embedder)
    calls = len(embedder.calls)
    second = await embed_jobs(sessions, embedder)

    assert (first.done, first.unavailable, second.done) == (len(ids), False, 0)
    assert len(embedder.calls) == calls
    assert set((await stored(test_settings)).values()) == {(True, stored_as(embedder))}


async def test_changed_words_or_a_changed_model_make_a_new_vector(
    test_settings: Settings, sessions: async_sessionmaker[AsyncSession]
) -> None:
    changed = await job(test_settings)
    await job(test_settings)
    await embed_jobs(sessions, WordEmbedder())

    async with owner_session(test_settings) as session:
        await session.execute(update(Job).where(Job.id == changed).values(content_hash="new words"))
    after_edit = await embed_jobs(sessions, WordEmbedder())
    after_new_model = await embed_jobs(sessions, WordEmbedder("another-model"))

    assert (after_edit.done, after_new_model.done) == (1, 2)


async def test_closed_jobs_are_left_alone(
    test_settings: Settings, sessions: async_sessionmaker[AsyncSession]
) -> None:
    closed = await job(test_settings)
    async with owner_session(test_settings) as session:
        await session.execute(update(Job).where(Job.id == closed).values(closed_at=text("now()")))

    assert (await embed_jobs(sessions, WordEmbedder())).done == 0


async def test_jobs_added_by_hand_get_a_vector_and_stay_private(
    test_settings: Settings, sessions: async_sessionmaker[AsyncSession]
) -> None:
    owner = (await make_user(test_settings)).user.id
    private = await job(test_settings, added_by=owner)

    result = await embed_jobs(sessions, WordEmbedder())

    assert result.done == 1
    assert (await stored(test_settings))[private][0] is True
    async with sessions() as db:
        assert (await db.scalars(select(Job.id))).all() == []


async def test_without_the_model_the_jobs_wait(
    test_settings: Settings, sessions: async_sessionmaker[AsyncSession]
) -> None:
    waiting = await job(test_settings)
    embedder = WordEmbedder()
    embedder.broken = True

    result = await embed_jobs(sessions, embedder)

    assert (result.done, result.unavailable) == (0, True)
    assert (await stored(test_settings))[waiting] == (False, None)


async def test_search_by_words_weighs_the_title_and_follows_edits(
    test_settings: Settings,
) -> None:
    in_title = await job(test_settings, title="Kotlin Developer", description_text="Work with us")
    in_words = await job(test_settings, title="Developer", description_text="Some kotlin helps")
    query = text(
        "SELECT id FROM jobs WHERE search @@ websearch_to_tsquery('english', :words) "
        "ORDER BY ts_rank(search, websearch_to_tsquery('english', :words)) DESC"
    )

    async with owner_session(test_settings) as session:
        found = (await session.scalars(query, {"words": "kotlin"})).all()
        await session.execute(update(Job).where(Job.id == in_title).values(title="Tester"))
        after = (await session.scalars(query, {"words": "kotlin"})).all()

    assert list(found) == [in_title, in_words]
    assert list(after) == [in_words]


async def test_a_profile_gets_one_vector_per_version(
    test_settings: Settings, sessions: async_sessionmaker[AsyncSession]
) -> None:
    owner = (await make_user(test_settings)).user.id
    async with owner_session(test_settings) as session:
        version = ProfileVersion(
            user_id=owner,
            version_no=1,
            status="approved",
            facts=[{"kind": "skill", "value": "React"}],
        )
        session.add(version)
    embedder = WordEmbedder()

    async with sessions.begin() as db:
        await set_current_user(db, owner)
        first = await profile_vector(db, embedder, version)
    async with sessions.begin() as db:
        await set_current_user(db, owner)
        again = await profile_vector(db, embedder, version)

    assert first is not None
    assert again == pytest.approx(first)
    assert len(embedder.calls) == 1
    async with sessions() as db:
        assert (await db.scalars(select(ProfileEmbedding.user_id))).all() == []


async def test_a_profile_with_no_skills_or_roles_has_no_vector(
    test_settings: Settings, sessions: async_sessionmaker[AsyncSession]
) -> None:
    owner = (await make_user(test_settings)).user.id
    version = ProfileVersion(id=uuid.uuid4(), user_id=owner, version_no=1, facts=[])

    async with sessions.begin() as db:
        await set_current_user(db, owner)
        assert await profile_vector(db, WordEmbedder(), version) is None
