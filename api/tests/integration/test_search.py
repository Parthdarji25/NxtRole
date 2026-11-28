"""Search finds jobs by words and by meaning, only among the owner's jobs (FR-211)."""

from collections.abc import AsyncIterator, Sequence

import pytest

from app.config import Settings
from app.matching.embed import DIMENSIONS
from app.matching.search import MEANING_FLOOR
from tests.integration.auth_helpers import code_of
from tests.integration.matching_world import World, world

pytestmark = pytest.mark.usefixtures("quick_hashing")

# Words that mean the same to this stand-in, as the real model would find.
MEANINGS = {"frontend": 0, "ui": 0, "react": 0, "accountant": 1, "ledger": 1}


class MeaningEmbedder:
    name = "meaning-test"

    def __init__(self) -> None:
        self.broken = False

    def vector(self, text: str) -> list[float]:
        found = [0.0] * DIMENSIONS
        for word in text.casefold().split():
            if word.strip(".,") in MEANINGS:
                found[MEANINGS[word.strip(".,")]] += 1.0
        if not any(found):
            found[2] = 1.0
        length = sum(x * x for x in found) ** 0.5
        return [x / length for x in found]

    async def passages(self, texts: Sequence[str]) -> list[list[float]]:
        from app.matching.embed import EmbeddingUnavailable

        if self.broken:
            raise EmbeddingUnavailable
        return [self.vector(text) for text in texts]

    async def query(self, text: str) -> list[float]:
        [vector] = await self.passages([text])
        return vector


@pytest.fixture
def embedder() -> MeaningEmbedder:
    return MeaningEmbedder()


@pytest.fixture
async def me(test_settings: Settings, embedder: MeaningEmbedder) -> AsyncIterator[World]:
    async with world(test_settings, embedder=embedder) as made:
        yield made


async def titles(me: World, words: str) -> list[str]:
    return [job["title"] for job in (await me.get("/api/search", q=words))["jobs"]]


async def jobs_with_vectors(me: World, embedder: MeaningEmbedder) -> None:
    from app.matching.index import embed_jobs

    await me.job("UI Engineer", description_text="Build screens people tap.")
    await me.job("Accountant", description_text="Keep the ledger tidy.")
    await embed_jobs(me.sessions, embedder)


async def test_finds_by_meaning_what_words_miss(me: World, embedder: MeaningEmbedder) -> None:
    await jobs_with_vectors(me, embedder)

    found = await me.get("/api/search", q="frontend")

    assert [job["title"] for job in found["jobs"]] == ["UI Engineer"]
    assert found["by_meaning"] is True
    assert 0 < MEANING_FLOOR < 1


async def test_finds_by_words_title_first_and_company_names(me: World) -> None:
    other = await me.company("Kotlin House")
    await me.job("Developer", description_text="Some kotlin helps.")
    await me.job("Kotlin Developer", description_text="Work with us.")
    await me.job("Tester", company_id=other, description_text="Testing work.")

    found = await titles(me, "kotlin")

    assert found[0] == "Kotlin Developer"
    assert set(found) == {"Kotlin Developer", "Developer", "Tester"}
    assert await titles(me, "Kotl") == ["Kotlin Developer", "Tester"]
    assert await titles(me, "100%_") == []


async def test_without_the_model_words_still_work(me: World, embedder: MeaningEmbedder) -> None:
    await jobs_with_vectors(me, embedder)
    embedder.broken = True

    found = await me.get("/api/search", q="accountant")

    assert [job["title"] for job in found["jobs"]] == ["Accountant"]
    assert found["by_meaning"] is False


async def test_only_the_owners_open_jobs_are_searched(me: World) -> None:
    from tests.integration.auth_helpers import make_user

    stranger = (await make_user(me.settings, "other@example.com")).user.id
    unwatched = await me.company("Elsewhere", watched=False)
    await me.job("Kotlin Developer", company_id=unwatched)
    await me.job("Kotlin Writer", added_by=stranger)
    skipped = await me.job("Kotlin Intern")
    await me.call("PUT", f"/api/jobs/{skipped}/state", {"skipped": True, "skip_reason": "other"})
    await me.job("Kotlin Lead")
    # A job a rule hides can still be searched for.
    await me.call("POST", "/api/rules", {"kind": "exclude_title_word", "value": {"word": "lead"}})

    assert await titles(me, "kotlin") == ["Kotlin Lead"]


@pytest.mark.parametrize("words", ["a", " a ", "x" * 101])
async def test_a_search_needs_two_to_a_hundred_letters(me: World, words: str) -> None:
    response = await me.call("GET", "/api/search", params={"q": words})

    assert (response.status_code, code_of(response)) == (422, "validation_error")
