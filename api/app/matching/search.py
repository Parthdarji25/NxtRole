"""Search by words and by meaning together (FR-211, D-034).

Words are found by PostgreSQL's full text search and by plain matching of titles and company
names. Meaning is found by comparing the query's vector with each job's. The two lists are
merged with "reciprocal rank fusion": a job scores 1 / (60 + its place) in each list, so one
that is near the top of both beats one that tops only one.
"""

import asyncio
import uuid
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

from sqlalchemy import case, func, or_, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.companies.models import Company
from app.jobs import listing
from app.jobs.models import Job
from app.matching.embed import Embedder, EmbeddingUnavailable
from app.matching.index import stored_as
from app.user_settings import safety

MOST_RESULTS = 20
MOST_COMPANIES = 5
RRF_K = 60
# Measured on recorded job posts with this model (29 Nov 2026): related searches scored
# 0.58 and more against their best jobs, nonsense 0.54 and less.
MEANING_FLOOR = 0.58
# A model that is still loading must not hold up the search by words.
MEANING_WAIT_SECONDS = 4.0


def merge[Item: Hashable](*rankings: Sequence[Item]) -> list[Item]:
    """Reciprocal rank fusion. Equal scores keep the order they were first seen in."""
    scores: dict[Item, float] = {}
    for ranking in rankings:
        for place, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (RRF_K + place)
    return sorted(scores, key=lambda item: -scores[item])


def _contains(words: str) -> str:
    escaped = words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def _searchable(db: AsyncSession, user_id: uuid.UUID) -> listing.Rows:
    """The open jobs of the Jobs list, including those the owner's rules hide: somebody who
    searches for a job wants to find it."""
    hidden = await safety.hidden_rules(db, user_id)
    return listing.scope(listing.base(user_id), listing.Filters(), hidden)


async def by_words(db: AsyncSession, user_id: uuid.UUID, words: str) -> list[uuid.UUID]:
    query = func.websearch_to_tsquery("english", words)
    like = _contains(words)
    in_title = Job.title.ilike(like, escape="\\")
    in_company = Company.name.ilike(like, escape="\\")
    statement = (
        (await _searchable(db, user_id))
        .where(or_(Job.search.op("@@")(query), in_title, in_company))
        .with_only_columns(Job.id, maintain_column_froms=True)
        .order_by(
            case((in_title, 0), (in_company, 1), else_=2),
            func.ts_rank_cd(Job.search, query).desc(),
            listing.APPEARED.desc(),
            Job.id,
        )
        .limit(MOST_RESULTS)
    )
    return list((await db.scalars(statement)).all())


async def by_meaning(
    db: AsyncSession,
    user_id: uuid.UUID,
    vector: list[float],
    made_with: str,
    *,
    floor: float = MEANING_FLOOR,
) -> list[uuid.UUID]:
    distance = Job.embedding.cosine_distance(vector)
    statement = (
        (await _searchable(db, user_id))
        .where(Job.embedded_with == made_with, distance <= 1 - floor)
        .with_only_columns(Job.id, maintain_column_froms=True)
        .order_by(distance, Job.id)
        .limit(MOST_RESULTS)
    )
    # Without this the index looks at a fixed number of neighbours, and the filters above
    # could leave out good jobs further away.
    await db.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
    return list((await db.scalars(statement)).all())


async def companies_named(
    db: AsyncSession, user_id: uuid.UUID, words: str
) -> list[tuple[uuid.UUID, str, int]]:
    """Companies of the person's jobs whose name holds these words, with their open jobs."""
    statement = (
        (await _searchable(db, user_id))
        .where(Company.name.ilike(_contains(words), escape="\\"))
        .with_only_columns(Company.id, Company.name, func.count(), maintain_column_froms=True)
        .group_by(Company.id, Company.name)
        .order_by(func.count().desc(), Company.name)
        .limit(MOST_COMPANIES)
    )
    return [(company_id, name, count) for company_id, name, count in await db.execute(statement)]


@dataclass(frozen=True)
class Found:
    ids: list[uuid.UUID]
    # False when only the words could be searched.
    by_meaning: bool


async def search(
    db: AsyncSession,
    embedder: Embedder,
    user_id: uuid.UUID,
    words: str,
    *,
    wait: float = MEANING_WAIT_SECONDS,
) -> Found:
    exact = await by_words(db, user_id, words)
    try:
        vector = await asyncio.wait_for(embedder.query(words), wait)
    except (EmbeddingUnavailable, TimeoutError):
        return Found(exact, by_meaning=False)
    near = await by_meaning(db, user_id, vector, stored_as(embedder))
    return Found(merge(exact, near)[:MOST_RESULTS], by_meaning=True)
