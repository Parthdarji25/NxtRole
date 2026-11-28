"""Saves what a company's board lists now: new jobs, changes, duplicates, reposts and
closed postings (FR-042, FR-044, E-10, E-12, E-13).

Every id a job has been listed under is kept as a sighting. A job is "still listed" when
the board shows any of its ids.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.jobs import repository
from app.jobs.models import Job, JobSighting
from app.jobs.normalize import JobDraft

# The same job under a new id within this time is a repost.
REPOST_WINDOW = timedelta(days=60)
# Checks in a row that must miss a job before it is called closed.
MISSES_TO_CLOSE = 2


@dataclass
class Counts:
    new: int = 0
    updated: int = 0
    # Listings that turned out to be a job already known.
    merged: int = 0
    reposted: int = 0
    reopened: int = 0
    closed: int = 0

    def add(self, other: "Counts") -> None:
        for item in fields(self):
            setattr(self, item.name, getattr(self, item.name) + getattr(other, item.name))


@dataclass
class Saved:
    counts: Counts = field(default_factory=Counts)
    # Jobs that are new or whose words changed: they need a trust check.
    changed: set[uuid.UUID] = field(default_factory=set)


def _apply(job: Job, draft: JobDraft) -> None:
    for name, value in asdict(draft).items():
        # The first id stays; the others are sightings. A date once known is not forgotten.
        if name == "external_id" or (name == "posted_at" and value is None):
            continue
        setattr(job, name, value)


def _still_open_to_matching(job: Job, now: datetime) -> bool:
    return job.closed_at is None or now - job.last_seen_at <= REPOST_WINDOW


async def save_board(
    db: AsyncSession,
    source_id: uuid.UUID,
    company_id: uuid.UUID,
    drafts: Iterable[JobDraft],
    now: datetime,
) -> Saved:
    """`drafts` must be everything the board lists that NxtRole shows."""
    unique = {draft.external_id: draft for draft in drafts}
    jobs = {job.id: job for job in await repository.shared_jobs(db, company_id)}
    sightings = await repository.shared_sightings(db, company_id)
    by_listing = {(s.source_id, s.external_id): s for s in sightings}
    # The ids each job has had on this source.
    ids: defaultdict[uuid.UUID, set[str]] = defaultdict(set)
    for sighting in sightings:
        if sighting.source_id == source_id:
            ids[sighting.job_id].add(sighting.external_id)
    by_fingerprint: defaultdict[str, list[Job]] = defaultdict(list)
    for job in jobs.values():
        by_fingerprint[job.fingerprint].append(job)

    saved = Saved()
    counts = saved.counts
    listed: set[uuid.UUID] = set()

    def seen(job: Job) -> None:
        job.last_seen_at = now
        job.missed_runs = 0
        if job.closed_at is not None:
            job.closed_at = None
            counts.reopened += 1

    # Listings already known come first, so a new one is matched against up-to-date jobs.
    ordered = sorted(unique.values(), key=lambda d: (source_id, d.external_id) not in by_listing)
    for draft in ordered:
        known = by_listing.get((source_id, draft.external_id))
        if known is not None:
            job = jobs[known.job_id]
            known.seen_at = now
            known.url = draft.url
            if job.id in listed:
                continue
            seen(job)
            listed.add(job.id)
            # The first listing describes the job; once it is gone, a later one does.
            describes = job.source_id == source_id and (
                job.external_id == draft.external_id or job.external_id not in unique
            )
            if describes and job.content_hash != draft.content_hash:
                _apply(job, draft)
                counts.updated += 1
                saved.changed.add(job.id)
            continue

        matches = [j for j in by_fingerprint[draft.fingerprint] if _still_open_to_matching(j, now)]
        match = max(matches, key=lambda j: (j.closed_at is None, j.last_seen_at), default=None)
        if match is None:
            match = Job(
                company_id=company_id,
                source_id=source_id,
                first_seen_at=now,
                last_seen_at=now,
                **asdict(draft),
            )
            db.add(match)
            await db.flush()
            jobs[match.id] = match
            by_fingerprint[draft.fingerprint].append(match)
            counts.new += 1
            saved.changed.add(match.id)
        else:
            # Listed before under another id which the board no longer shows: a repost.
            gone = bool(ids[match.id]) and not (ids[match.id] & unique.keys())
            if gone:
                match.repost_count += 1
                _apply(match, draft)
                counts.reposted += 1
                saved.changed.add(match.id)
            else:
                counts.merged += 1
            seen(match)
        listing = JobSighting(
            job_id=match.id,
            source_id=source_id,
            external_id=draft.external_id,
            url=draft.url,
            seen_at=now,
        )
        db.add(listing)
        by_listing[(source_id, draft.external_id)] = listing
        ids[match.id].add(draft.external_id)
        listed.add(match.id)

    for job in jobs.values():
        if job.id in listed or job.closed_at is not None or not ids[job.id]:
            continue
        job.missed_runs += 1
        if job.missed_runs >= MISSES_TO_CLOSE:
            job.closed_at = now
            counts.closed += 1
    await db.flush()
    return saved
