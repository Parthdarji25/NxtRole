"""Building the words that are compared, and using the local model (D-034)."""

import asyncio
import math
import threading
from pathlib import Path
from typing import Any

import pytest

from app.config import DEFAULT_EMBEDDING_CACHE_DIR
from app.matching import text
from app.matching.embed import (
    DIMENSIONS,
    QUERY_INSTRUCTION,
    RETRY_AFTER_SECONDS,
    EmbeddingUnavailable,
    LocalEmbedder,
)


def test_long_text_is_read_in_pieces_cut_between_words() -> None:
    words = " ".join(f"word{n}" for n in range(2_000))

    found = text.pieces(words, size=100, most=3)

    assert len(found) == 3
    assert all(len(piece) <= 100 for piece in found)
    assert " ".join(found) == words[: len(" ".join(found))]
    assert words.split()[len(" ".join(found).split()) - 1] == found[-1].split()[-1]


def test_a_word_longer_than_a_piece_is_cut() -> None:
    assert text.pieces("a" * 50, size=10) == ["a" * 10]


def test_every_piece_of_a_job_starts_with_what_the_job_is() -> None:
    passages = text.job_passages("React Developer", "Acme", "Pune", "word " * 900)

    assert len(passages) == 3
    assert all(p.startswith("React Developer · Acme · Pune\n") for p in passages)
    assert text.job_passages("Tester", "Acme", None, "") == ["Tester · Acme"]


def test_a_profile_is_compared_by_what_the_person_can_do() -> None:
    facts = [
        {"kind": "skill", "value": "React"},
        {"kind": "location", "value": "Pune"},
        {"kind": "role", "value": "Frontend Developer"},
        {"kind": "notice_period", "value": "30 days"},
        {"kind": "skill", "value": "TypeScript"},
    ]

    [passage] = text.profile_passages(facts)

    assert passage == "Roles: Frontend Developer Skills: React; TypeScript"
    assert text.profile_passages([{"kind": "location", "value": "Pune"}]) == []


def test_the_average_of_vectors_has_length_one() -> None:
    assert text.average([[1.0, 0.0], [0.0, 1.0]]) == pytest.approx([math.sqrt(0.5)] * 2)
    assert text.average([[0.0, 0.0]]) == [0.0, 0.0]


class Model:
    def __init__(self) -> None:
        self.asked: list[list[str]] = []

    def embed(self, documents: list[str], batch_size: int) -> Any:
        self.asked.append(documents)
        return ([1.0, 0.0] for _ in documents)


async def test_the_model_is_loaded_once_and_queries_get_the_instruction(tmp_path: Path) -> None:
    model, loads = Model(), []

    def load(folder: Path) -> Model:
        loads.append(folder)
        return model

    embedder = LocalEmbedder(tmp_path, load)

    await asyncio.gather(embedder.passages(["a job"]), embedder.query("react"))
    nothing = await embedder.passages([])

    assert loads == [tmp_path]
    assert nothing == []
    assert sorted(model.asked) == sorted([["a job"], [QUERY_INSTRUCTION + "react"]])


async def test_a_model_that_cannot_load_is_tried_again_later(tmp_path: Path) -> None:
    now, tries = [0.0], []

    def load(folder: Path) -> Model:
        tries.append(now[0])
        if len(tries) == 1:
            raise OSError("no network")
        return Model()

    embedder = LocalEmbedder(tmp_path, load, clock=lambda: now[0])

    with pytest.raises(EmbeddingUnavailable):
        await embedder.passages(["a"])
    with pytest.raises(EmbeddingUnavailable):
        await embedder.passages(["a"])
    now[0] = RETRY_AFTER_SECONDS + 1

    assert await embedder.passages(["a"]) == [[1.0, 0.0]]
    assert tries == [0.0, RETRY_AFTER_SECONDS + 1]


async def test_a_caller_that_stops_waiting_does_not_stop_the_loading(tmp_path: Path) -> None:
    release, loads = threading.Event(), []

    def load(folder: Path) -> Model:
        loads.append(1)
        release.wait(5)
        return Model()

    embedder = LocalEmbedder(tmp_path, load)

    with pytest.raises(TimeoutError):
        await asyncio.wait_for(embedder.query("react"), 0.05)
    release.set()

    assert await embedder.query("react") == [1.0, 0.0]
    assert loads == [1]


async def test_a_failing_calculation_is_reported_as_unavailable(tmp_path: Path) -> None:
    class Broken:
        def embed(self, documents: list[str], batch_size: int) -> Any:
            raise MemoryError

    with pytest.raises(EmbeddingUnavailable):
        await LocalEmbedder(tmp_path, lambda folder: Broken()).passages(["a"])


@pytest.mark.skipif(
    not any(DEFAULT_EMBEDDING_CACHE_DIR.glob("models--*")),
    reason="the model's files are not on this computer",
)
@pytest.mark.filterwarnings("ignore::DeprecationWarning")
async def test_the_real_model_puts_related_words_closer() -> None:
    embedder = LocalEmbedder(DEFAULT_EMBEDDING_CACHE_DIR)

    query = await embedder.query("frontend engineer")
    close, far = await embedder.passages(
        ["UI developer building web pages with React", "Accountant preparing tax returns"]
    )

    assert len(query) == DIMENSIONS
    similar = [sum(a * b for a, b in zip(query, other, strict=True)) for other in (close, far)]
    assert similar[0] > similar[1] + 0.05
