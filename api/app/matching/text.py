"""The words a job or a profile is compared by.

The model reads about 1,500 characters at a time, and many posts open with a long "About us".
So a long text is read in pieces and their vectors are averaged, which keeps what comes later,
such as the requirements.
"""

import math
from collections.abc import Mapping, Sequence
from typing import Any

# Changing how texts are built makes every stored vector out of date.
TEXT_VERSION = "text-1"
PIECE_CHARACTERS = 1_500
MOST_PIECES = 4
# Facts that say what the person can do. Place and notice period are matched by rules.
PROFILE_KINDS = (
    ("role", "Roles"),
    ("experience_years", "Experience"),
    ("skill", "Skills"),
    ("achievement", "Achievements"),
    ("project", "Projects"),
    ("education", "Education"),
    ("certification", "Certifications"),
)


def pieces(text: str, size: int = PIECE_CHARACTERS, most: int = MOST_PIECES) -> list[str]:
    """The text cut between words into at most `most` pieces of at most `size` characters."""
    words = text.split()
    found: list[str] = []
    current = ""
    for word in words:
        word = word[:size]
        joined = f"{current} {word}" if current else word
        if len(joined) <= size:
            current = joined
            continue
        found.append(current)
        if len(found) == most:
            return found
        current = word
    if current:
        found.append(current)
    return found


def job_passages(title: str, company: str, place: str | None, description: str) -> list[str]:
    """Each piece starts with the title, so no piece forgets what the job is."""
    head = " · ".join(part for part in (title, company, place) if part)
    return [f"{head}\n{piece}" for piece in pieces(description)] or [head]


def profile_passages(facts: Sequence[Mapping[str, Any]]) -> list[str]:
    """Empty when no fact says what the person can do."""
    lines = []
    for kind, label in PROFILE_KINDS:
        values = [str(fact["value"]) for fact in facts if fact.get("kind") == kind]
        if values:
            lines.append(f"{label}: {'; '.join(values)}")
    return pieces(" ".join(lines))


def average(vectors: Sequence[Sequence[float]]) -> list[float]:
    """The middle of several vectors, scaled to length 1."""
    summed = [sum(values) for values in zip(*vectors, strict=True)]
    length = math.sqrt(sum(value * value for value in summed))
    return [value / length for value in summed] if length else summed
