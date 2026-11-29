"""Which application an email is about: the company's name in the words or in the sender's
domain, narrowed by the job title when a company has several."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from app.jobs.identity import company_key, title_key

SHORTEST_IN_DOMAIN = 4


@dataclass(frozen=True)
class Card:
    id: uuid.UUID
    company: str
    title: str


def _words_in(needle: str, haystack: str) -> bool:
    return bool(needle) and f" {needle} " in f" {haystack} "


def matches(cards: Sequence[Card], domain: str, subject: str, body: str) -> list[Card]:
    plain = company_key(f"{subject} {body}")
    squashed_domain = domain.casefold().replace("-", "").replace(".", " ")
    found = []
    for card in cards:
        key = company_key(card.company)
        squashed = key.replace(" ", "")
        in_domain = len(squashed) >= SHORTEST_IN_DOMAIN and squashed in squashed_domain.split()
        if in_domain or _words_in(key, plain):
            found.append(card)
    if len(found) > 1:
        words = title_key(f"{subject} {body}")
        narrowed = [card for card in found if _words_in(title_key(card.title), words)]
        found = narrowed or found
    return found
