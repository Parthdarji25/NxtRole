"""The keywords of a job and which of them a text covers, counted by code (FR-142)."""

from collections.abc import Iterable

from app.core import skills


def of_job(title: str, description: str, missing: Iterable[str] = ()) -> list[str]:
    """The skills the post names, and any the scoring found missing."""
    found = skills.found_in(f"{title}\n{description}")
    known = {name.casefold() for name in found}
    extra = [m for m in missing if m.casefold() not in known]
    return [*found, *dict.fromkeys(extra)]


def split(wanted: Iterable[str], text: str) -> tuple[list[str], list[str]]:
    """(in the text, not in it)."""
    present_skills = {name.casefold() for name in skills.found_in(text)}
    folded = text.casefold()
    present, absent = [], []
    for word in wanted:
        if word.casefold() in present_skills or (
            word not in skills.PATTERNS and word.casefold() in folded
        ):
            present.append(word)
        else:
            absent.append(word)
    return present, absent


def percent(present: list[str], absent: list[str]) -> int:
    total = len(present) + len(absent)
    return round(len(present) * 100 / total) if total else 0
