"""Which jobs are worth the AI's time: rules first, then ranking by meaning, words and age
(FR-063, FR-064).

Only open jobs that are not Risky, have a description, were not set aside and are not hidden
by a safety rule can be scored. Jobs the owner's rules hide are ranked apart: a few of them
are scored too, so that a great job outside the rules is not missed (D-060).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, not_
from sqlalchemy.ext.asyncio import AsyncSession

from app.jobs import listing
from app.jobs.models import Job
from app.matching.search import merge
from app.rules import filter as rule_filter
from app.rules.models import Rule
from app.trust.models import TrustCheck
from app.user_settings import safety

# The most jobs looked at from each ranking.
DEPTH = 200
OUTSIDE_LIMIT = 3


@dataclass(frozen=True)
class Chosen:
    inside: list[uuid.UUID]
    # Hidden by a rule, but close to the profile.
    outside: list[uuid.UUID]


async def _ids(db: AsyncSession, statement: listing.Rows, order: Sequence[Any]) -> list[uuid.UUID]:
    narrowed = statement.with_only_columns(Job.id, maintain_column_froms=True)
    return list((await db.scalars(narrowed.order_by(*order, Job.id).limit(DEPTH))).all())


async def _ranked(
    db: AsyncSession,
    statement: listing.Rows,
    vector: list[float] | None,
    made_with: str | None,
    titles: Sequence[str],
) -> list[uuid.UUID]:
    rankings = []
    if vector is not None:
        near = statement.where(Job.embedded_with == made_with)
        rankings.append(await _ids(db, near, [Job.embedding.cosine_distance(vector)]))
    if titles:
        # Any of the wanted titles. Quoted, so each is a phrase.
        wanted = " or ".join('"' + title.replace('"', " ") + '"' for title in titles)
        query = func.websearch_to_tsquery("english", wanted)
        matching = statement.where(Job.search.op("@@")(query))
        rankings.append(await _ids(db, matching, [func.ts_rank_cd(Job.search, query).desc()]))
    # Newest first always has a say, and orders jobs the other lists do not hold.
    rankings.append(await _ids(db, statement, [listing.APPEARED.desc()]))
    return merge(*rankings)


async def choose(
    db: AsyncSession,
    user_id: uuid.UUID,
    rules: Sequence[Rule],
    vector: list[float] | None,
    made_with: str | None,
    titles: Sequence[str],
    limit: int,
) -> Chosen:
    hidden = await safety.hidden_rules(db, user_id)
    scorable = listing.scope(listing.base(user_id), listing.Filters(), hidden).where(
        TrustCheck.level.in_(("high", "check")), Job.description_text != ""
    )
    if not rules:
        return Chosen((await _ranked(db, scorable, vector, made_with, titles))[:limit], [])
    rule_hidden = rule_filter.hidden(user_id, rules)
    inside = await _ranked(db, scorable.where(not_(rule_hidden)), vector, made_with, titles)
    outside = await _ranked(db, scorable.where(rule_hidden), vector, made_with, titles)
    return Chosen(inside[:limit], outside[:OUTSIDE_LIMIT])
