"""Keeps the stored vectors of jobs and profiles up to date.

A job added by hand is private, so each owner's jobs are read and saved signed in as that
person. A failure here never breaks what called it: the jobs stay, without search by meaning.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.companies.models import Company
from app.db.session import set_current_user
from app.jobs.models import Job
from app.matching import text
from app.matching.embed import Embedder, EmbeddingUnavailable
from app.matching.models import ProfileEmbedding
from app.profile.models import ProfileVersion

# Jobs read, calculated and saved together.
JOBS_AT_A_TIME = 16

log = structlog.get_logger("nxtrole.matching")


@dataclass
class Indexed:
    done: int = 0
    # The model could not be used; the jobs wait for the next run.
    unavailable: bool = False


def stored_as(embedder: Embedder) -> str:
    return f"{embedder.name}:{text.TEXT_VERSION}"


async def embed_jobs(sessions: async_sessionmaker[AsyncSession], embedder: Embedder) -> Indexed:
    """Every open job that has no vector, or one made from older words."""
    result = Indexed()
    try:
        async with sessions() as db:
            owners: Sequence[uuid.UUID | None] = (
                await db.scalars(select(func.job_adder_ids()))
            ).all()
        # None: the shared jobs, which nobody needs to be signed in to read.
        for owner in (None, *owners):
            result.done += await _embed_jobs_of(sessions, embedder, owner)
    except EmbeddingUnavailable:
        result.unavailable = True
    except Exception as error:
        log.error("job_embedding_failed", error_type=type(error).__name__)
        result.unavailable = True
    return result


async def _embed_jobs_of(
    sessions: async_sessionmaker[AsyncSession], embedder: Embedder, owner: uuid.UUID | None
) -> int:
    version = stored_as(embedder)
    pending = (
        select(
            Job.id,
            Job.title,
            Company.name.label("company"),
            Job.location_raw,
            Job.city,
            Job.description_text,
            Job.content_hash,
        )
        .join(Company, Company.id == Job.company_id)
        .where(
            Job.added_by_user_id.is_(None) if owner is None else Job.added_by_user_id == owner,
            Job.closed_at.is_(None),
            or_(
                Job.embedded_hash.is_distinct_from(Job.content_hash),
                Job.embedded_with.is_distinct_from(version),
            ),
        )
        .order_by(Job.id)
        .limit(JOBS_AT_A_TIME)
    )
    done = 0
    last: uuid.UUID | None = None
    while True:
        async with sessions.begin() as db:
            if owner is not None:
                await set_current_user(db, owner)
            # Moving forward by id: a job that cannot be saved is not read for ever.
            rows = (
                await db.execute(pending if last is None else pending.where(Job.id > last))
            ).all()
        if not rows:
            return done
        last = rows[-1].id
        # The calculation runs with no database transaction open.
        vectors = await _vectors_of(embedder, rows)
        async with sessions.begin() as db:
            if owner is not None:
                await set_current_user(db, owner)
            for row, vector in zip(rows, vectors, strict=True):
                await db.execute(
                    update(Job)
                    # Only if the words are still the ones the vector was made from.
                    .where(Job.id == row.id, Job.content_hash == row.content_hash)
                    .values(embedding=vector, embedded_hash=row.content_hash, embedded_with=version)
                )
        done += len(rows)


async def _vectors_of(embedder: Embedder, rows: Sequence[Any]) -> list[list[float]]:
    passages = [
        text.job_passages(
            row.title, row.company, row.location_raw or row.city, row.description_text
        )
        for row in rows
    ]
    flat = await embedder.passages([piece for job in passages for piece in job])
    vectors = []
    start = 0
    for job in passages:
        vectors.append(text.average(flat[start : start + len(job)]))
        start += len(job)
    return vectors


async def profile_vector(
    db: AsyncSession, embedder: Embedder, version: ProfileVersion
) -> list[float] | None:
    """The vector of one profile version, calculated the first time it is asked for. None when
    the profile says nothing about what the person can do. The session must be signed in as the
    owner. Raises `EmbeddingUnavailable`."""
    stored = await db.scalar(
        select(ProfileEmbedding).where(
            ProfileEmbedding.user_id == version.user_id,
            ProfileEmbedding.profile_version_id == version.id,
        )
    )
    wanted = stored_as(embedder)
    if stored is not None and stored.embedded_with == wanted:
        return [float(x) for x in stored.embedding]
    passages = text.profile_passages(version.facts)
    if not passages:
        return None
    vector = text.average(await embedder.passages(passages))
    if stored is None:
        db.add(
            ProfileEmbedding(
                profile_version_id=version.id,
                user_id=version.user_id,
                embedding=vector,
                embedded_with=wanted,
            )
        )
    else:
        stored.embedding = vector
        stored.embedded_with = wanted
    await db.flush()
    return vector
