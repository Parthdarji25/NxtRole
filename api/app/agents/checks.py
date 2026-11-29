"""Code's checks of anything the AI writes in the owner's voice (FR-131, NFR-AI).

A claim may use only numbers and skills the owner's facts state, and may hold no address.
Code is strict and simple; a second model then judges the meaning.
"""

import re
from collections.abc import Iterable, Mapping
from typing import Any

from app.core import skills

NUMBER = re.compile(r"(?<![\w\[])\d+(?:[.,]\d+)*%?")
BLANK = re.compile(r"\[\d{1,2}\]")
ADDRESS = re.compile(r"https?://|www\.|[\w.+-]+@[\w-]+\.\w+")
# A closing clause such as ", ensuring reliable releases" or "while mentoring": the usual
# way a model adds a result or a duty nobody stated.
TAIL = re.compile(r"(?:[,;]\s+(?:and\s+|thereby\s+)?|\b(?:while|thereby)\s+)([a-z]+ing)\b", re.I)
# These only join a list of facts and add nothing of their own.
PLAIN_JOINS = frozenset({"using", "utilising", "utilizing", "including"})
# "[NAME_1]" and the like: our markers for hidden details, not claims.
MARKER = re.compile(r"\[(?:NAME|EMAIL|PHONE|LINK|ADDRESS|PRIVATE)_\d+\]")


def fact_line(fact: Mapping[str, Any]) -> str:
    parts = [str(fact.get("value", ""))]
    if fact.get("company"):
        parts.append(f"at {fact['company']}")
    if fact.get("dates"):
        parts.append(f"({fact['dates']})")
    return " ".join(parts)


def facts_text(facts: Iterable[Mapping[str, Any]]) -> str:
    return "\n".join(
        f"[{fact.get('fact_id')}] {fact.get('kind')}: {fact_line(fact)}" for fact in facts
    )


def _numbers(text: str) -> set[str]:
    return {found.rstrip("%").replace(",", "") for found in NUMBER.findall(text)}


def problems(claim: str, facts: Iterable[str]) -> list[str]:
    """What the claim says that the facts do not. Empty when it passes."""
    known = "\n".join(facts)
    words = MARKER.sub(" ", BLANK.sub(" ", claim))
    found = []
    extra = _numbers(words) - _numbers(known)
    if extra:
        found.append(f"a number not in your facts: {', '.join(sorted(extra))}")
    new = set(skills.found_in(words)) - set(skills.found_in(known))
    if new:
        found.append(f"a skill not in your facts: {', '.join(sorted(new))}")
    if ADDRESS.search(words):
        found.append("a web or email address")
    return found


def padding(line: str, facts: Iterable[str]) -> list[str]:
    """For resume lines: results or duties tacked on that no fact words that way."""
    known = "\n".join(facts).casefold()
    added = [
        word
        for word in (found.casefold() for found in TAIL.findall(line))
        if word not in PLAIN_JOINS and word not in known
    ]
    return [f"it adds “{word} …”, which your facts do not say" for word in added[:2]]
