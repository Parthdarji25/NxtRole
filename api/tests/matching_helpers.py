"""A stand-in for the local model: texts that share words get vectors that are close.

It needs no download. The real model is tried in tests/unit/test_embed.py when its files are
on this computer.
"""

import hashlib
import math
import re
from collections.abc import Sequence

from app.matching.embed import DIMENSIONS, EmbeddingUnavailable


def word_vector(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for word in re.findall(r"[a-z0-9+#]+", text.casefold()):
        vector[int.from_bytes(hashlib.sha256(word.encode()).digest()[:4]) % DIMENSIONS] += 1.0
    length = math.sqrt(sum(value * value for value in vector))
    if not length:
        # A direction of its own: a vector of zeros has no distance to anything.
        vector[0] = length = 1.0
    return [value / length for value in vector]


class WordEmbedder:
    def __init__(self, name: str = "word-test") -> None:
        self.name = name
        # How many texts each call was given.
        self.calls: list[int] = []
        self.broken = False

    async def passages(self, texts: Sequence[str]) -> list[list[float]]:
        if self.broken:
            raise EmbeddingUnavailable
        self.calls.append(len(texts))
        return [word_vector(text) for text in texts]

    async def query(self, text: str) -> list[float]:
        [vector] = await self.passages([text])
        return vector
