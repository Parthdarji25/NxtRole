"""Search over what the owner wrote, by words and by meaning (FR-168, FR-169)."""

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import select

from app.config import Settings
from app.db.models import NoteChunk
from app.db.session import set_current_user
from app.notes import index
from tests.integration.factories import owner_session
from tests.integration.pipeline_helpers import Pipeline, in_days, pipeline
from tests.matching_helpers import WordEmbedder


@pytest.fixture
async def flow(test_settings: Settings) -> AsyncIterator[Pipeline]:
    async with pipeline(test_settings) as made:
        yield made


async def note(flow: Pipeline, application_id: str, words: str) -> None:
    card = await flow.card(application_id)
    await flow.do(
        "PUT",
        f"/api/applications/{application_id}/notes",
        {"notes": words, "version": card["version"]},
    )


async def search(flow: Pipeline, words: str, embedder: WordEmbedder) -> list[index.Found]:
    async with flow.me.sessions.begin() as db:
        await set_current_user(db, flow.me.user_id)
        return await index.search(db, embedder, flow.me.user_id, words)


async def stored(settings: Settings) -> list[str]:
    async with owner_session(settings) as db:
        return list((await db.scalars(select(NoteChunk.content))).all())


async def test_cards_and_interviews_are_found_by_words_and_meaning(flow: Pipeline) -> None:
    application_id = await flow.applied(company="Card Co")
    await note(flow, application_id, "The platform team owns the deploy pipeline.")
    await flow.do(
        "POST",
        "/api/interview-logs",
        {
            "company": "Log Co",
            "held_on": in_days(-2),
            "questions": ["How does the event loop run microtasks?"],
        },
        201,
    )
    embedder = WordEmbedder()

    by_words = await search(flow, "deploy pipeline", embedder)
    # Shares most words but not all, so only meaning finds it.
    near = await search(flow, "how does the event loop run microtasks quickly", embedder)

    assert [(f.kind, f.company) for f in by_words] == [("card", "Card Co")]
    assert by_words[0].href == f"/pipeline?card={application_id}"
    assert [(f.kind, f.company) for f in near] == [("interview", "Log Co")]
    assert near[0].href == "/progress?tab=log"


async def test_the_index_follows_the_notes(flow: Pipeline, test_settings: Settings) -> None:
    application_id = await flow.applied(company="Change Co")
    await note(flow, application_id, "First words about caching.")
    embedder = WordEmbedder()
    await search(flow, "caching", embedder)
    await search(flow, "caching", embedder)
    made = sum(embedder.calls)

    await note(flow, application_id, "Second words about queues.")
    after = await search(flow, "queues", embedder)

    # Unchanged pieces get no new vector: only the query was calculated the second time.
    assert made == 3
    assert after
    assert await stored(test_settings) == ["Second words about queues."]
    await note(flow, application_id, "")
    assert await search(flow, "queues", embedder) == []
    assert await stored(test_settings) == []


async def test_without_the_model_the_words_still_work(flow: Pipeline) -> None:
    application_id = await flow.applied(company="Offline Co")
    await note(flow, application_id, "Ask about relocation.")
    broken = WordEmbedder()
    broken.broken = True

    found = await search(flow, "relocation", broken)

    assert [f.company for f in found] == ["Offline Co"]


def test_long_notes_are_cut_between_sentences() -> None:
    words = ("A sentence about work. " * 60) + ("x" * 700)

    pieces = index.chunks(words)

    assert all(len(piece) <= index.CHUNK for piece in pieces)
    assert pieces[0].endswith("work.")
    assert "".join(pieces).count("x") == 700
