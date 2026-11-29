"""Turns text into vectors of meaning ("embeddings") on this computer (D-034).

Nothing is sent anywhere. The model's files (about 200 MB on disk) are downloaded once, the
first time they are needed. When they cannot be loaded, callers carry on without search by
meaning.
"""

import asyncio
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any, Protocol

import structlog

from app.config import Settings

MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384
# The model's makers suggest these words before a search query, never before a passage.
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "
# Small batches and few threads: the computer or server has other work and little memory.
BATCH = 8
THREADS = 2
# After a failed load, how long before it is tried again.
RETRY_AFTER_SECONDS = 600.0

log = structlog.get_logger("nxtrole.embeddings")


class EmbeddingUnavailable(Exception):
    """The model cannot be used at the moment."""


class Embedder(Protocol):
    # Stored beside each vector: vectors of different models cannot be compared.
    name: str

    async def passages(self, texts: Sequence[str]) -> list[list[float]]:
        """One vector for each text that will be searched or compared."""
        ...

    async def query(self, text: str) -> list[float]:
        """The vector of what somebody typed into a search box."""
        ...


class TextModel(Protocol):
    def embed(self, documents: list[str], batch_size: int) -> Iterable[Any]: ...


def load_model(cache_dir: Path) -> TextModel:
    # Imported here because it is large and most requests never need it.
    from fastembed import TextEmbedding

    model: TextModel = TextEmbedding(model_name=MODEL, cache_dir=str(cache_dir), threads=THREADS)
    return model


class LocalEmbedder:
    name = MODEL

    def __init__(
        self,
        cache_dir: Path,
        load: Callable[[Path], TextModel] = load_model,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._cache_dir = cache_dir
        self._load = load
        self._clock = clock
        self._loading: asyncio.Task[TextModel] | None = None
        self._failed_at: float | None = None
        # One calculation at a time, so memory stays small.
        self._working = asyncio.Lock()

    async def passages(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        model = await self._model()
        async with self._working:
            try:
                return await asyncio.to_thread(_vectors, model, list(texts))
            except Exception as error:
                # Only the kind of error: a message could hold the text.
                log.error("embedding_failed", error_type=type(error).__name__)
                raise EmbeddingUnavailable from None

    async def query(self, text: str) -> list[float]:
        [vector] = await self.passages([QUERY_INSTRUCTION + text])
        return vector

    async def _model(self) -> TextModel:
        if self._loading is None:
            failed = self._failed_at
            if failed is not None and self._clock() - failed < RETRY_AFTER_SECONDS:
                raise EmbeddingUnavailable
            self._loading = asyncio.create_task(asyncio.to_thread(self._load, self._cache_dir))
        loading = self._loading
        try:
            # Shielded: a caller that stops waiting does not stop the loading.
            return await asyncio.shield(loading)
        except Exception as error:
            if self._loading is loading:
                self._loading = None
                self._failed_at = self._clock()
                log.warning("embedding_model_unavailable", error_type=type(error).__name__)
            raise EmbeddingUnavailable from None


def _vectors(model: TextModel, texts: list[str]) -> list[list[float]]:
    return [[float(x) for x in vector] for vector in model.embed(texts, batch_size=BATCH)]


class OffEmbedder:
    """For a host without the model: every caller then goes by words only."""

    name = MODEL

    async def passages(self, texts: Sequence[str]) -> list[list[float]]:
        raise EmbeddingUnavailable("Search by meaning is switched off here.")

    async def query(self, text: str) -> list[float]:
        raise EmbeddingUnavailable("Search by meaning is switched off here.")


def embedder_for(settings: Settings) -> Embedder:
    if not settings.search_by_meaning:
        return OffEmbedder()
    return LocalEmbedder(settings.embedding_cache_dir)
