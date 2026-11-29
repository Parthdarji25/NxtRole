"""The owner's notes, cut into pieces and searched by words and by meaning.

Notes live on their records (a pipeline card, an interview log). This index is rebuilt from
them just before a search, so it is never out of date and no change can forget to update
it. Vectors are made on this computer; nothing is sent anywhere.
"""

import asyncio
import hashlib
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import delete, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.models import Application
from app.companies.models import Company
from app.jobs.models import Job
from app.matching.embed import Embedder, EmbeddingUnavailable
from app.matching.search import MEANING_FLOOR, merge
from app.notes.models import NoteChunk
from app.progress.models import InterviewLog, InterviewQuestion

CHUNK = 600
MOST = 10
BEFORE = 40
LENGTH = 160
# A model that is still loading must not hold up the search by words.
MEANING_WAIT_SECONDS = 4.0
# Pieces given a vector in one search, so that a first search stays quick.
EMBEDDED_AT_A_TIME = 64
BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class Note:
    kind: str
    source_id: uuid.UUID
    company: str
    role: str
    text: str


@dataclass(frozen=True)
class Found:
    kind: str
    source_id: uuid.UUID
    company: str
    role: str
    snippet: str

    @property
    def href(self) -> str:
        if self.kind == "card":
            return f"/pipeline?card={self.source_id}"
        return "/progress?tab=log"


def chunks(words: str) -> list[str]:
    """Pieces of at most 600 characters, cut between sentences or lines where possible."""
    pieces: list[str] = []
    for part in BOUNDARY.split(words):
        part = " ".join(part.split())
        while len(part) > CHUNK:
            cut = part.rfind(" ", 0, CHUNK)
            cut = cut if cut > 0 else CHUNK
            pieces.append(part[:cut])
            part = part[cut:].strip()
        if not part:
            continue
        if pieces and len(pieces[-1]) + 1 + len(part) <= CHUNK:
            pieces[-1] += " " + part
        else:
            pieces.append(part)
    return pieces


async def notes(db: AsyncSession, user_id: uuid.UUID) -> list[Note]:
    """Everything the owner wrote down, newest records first."""
    found = [
        Note("card", card_id, company, role, words)
        for card_id, company, role, words in (
            await db.execute(
                select(Application.id, Company.name, Job.title, Application.notes)
                .join(Job, Job.id == Application.job_id)
                .join(Company, Company.id == Job.company_id)
                .where(
                    Application.user_id == user_id,
                    Application.removed.is_(False),
                    Application.notes != "",
                )
                .order_by(Application.created_at.desc(), Application.id)
            )
        ).all()
    ]
    logs = (
        await db.scalars(
            select(InterviewLog)
            .where(InterviewLog.user_id == user_id, InterviewLog.removed.is_(False))
            .order_by(InterviewLog.held_on.desc(), InterviewLog.id)
        )
    ).all()
    questions = (
        await db.scalars(
            select(InterviewQuestion)
            .where(InterviewQuestion.user_id == user_id)
            .order_by(InterviewQuestion.position, InterviewQuestion.id)
        )
    ).all()
    for log in logs:
        lines = [f"Feedback: {log.feedback}" if log.feedback.strip() else ""]
        for each in questions:
            if each.log_id != log.id:
                continue
            lines.append(f"Asked: {each.question}")
            if each.answer.strip():
                lines.append(f"I said: {each.answer}")
            if each.improve.strip():
                lines.append(f"To improve: {each.improve}")
        words = "\n".join(line for line in lines if line)
        if words:
            found.append(Note("interview", log.id, log.company, log.role, words))
    return found


def _hash(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()


async def refresh(
    db: AsyncSession, user_id: uuid.UUID, found: list[Note], embedder: Embedder, wait: float
) -> bool:
    """Brings the index up to date with `found`. Returns False when pieces could not be
    given a vector, so only their words can be searched."""
    wanted = {
        (note.kind, note.source_id, position): content
        for note in found
        for position, content in enumerate(chunks(note.text))
    }
    stored = {
        (row.source_kind, row.source_id, row.position): row.content_hash
        for row in (await db.scalars(select(NoteChunk).where(NoteChunk.user_id == user_id))).all()
    }
    gone = [key for key in stored if key not in wanted]
    if gone:
        await db.execute(
            delete(NoteChunk).where(
                NoteChunk.user_id == user_id,
                tuple_(NoteChunk.source_kind, NoteChunk.source_id, NoteChunk.position).in_(gone),
            )
        )
    for (kind, source_id, position), content in wanted.items():
        digest = _hash(content)
        if stored.get((kind, source_id, position)) == digest:
            continue
        values = {"content": content, "content_hash": digest, "embedded_with": None}
        await db.execute(
            insert(NoteChunk)
            .values(
                user_id=user_id,
                source_kind=kind,
                source_id=source_id,
                position=position,
                **values,
            )
            .on_conflict_do_update(constraint="uq_note_chunks_user_id", set_=values)
        )
    waiting = (
        await db.execute(
            select(NoteChunk.id, NoteChunk.content)
            .where(
                NoteChunk.user_id == user_id,
                NoteChunk.embedded_with.is_distinct_from(embedder.name),
            )
            .limit(EMBEDDED_AT_A_TIME)
        )
    ).all()
    if not waiting:
        return True
    try:
        vectors = await asyncio.wait_for(
            embedder.passages([content for _, content in waiting]), wait
        )
    except (EmbeddingUnavailable, TimeoutError):
        return False
    for (chunk_id, _), vector in zip(waiting, vectors, strict=True):
        await db.execute(
            update(NoteChunk)
            .where(NoteChunk.user_id == user_id, NoteChunk.id == chunk_id)
            .values(embedding=vector, embedded_with=embedder.name)
        )
    return True


def snippet(words: str, term: str) -> str:
    """The words around the first match, on one line."""
    flat = " ".join(words.split())
    at = max(0, flat.casefold().find(term.casefold()) - BEFORE) if term else 0
    cut = flat[at : at + LENGTH]
    return ("… " if at else "") + cut + (" …" if at + LENGTH < len(flat) else "")


Key = tuple[str, uuid.UUID]


async def search(
    db: AsyncSession,
    embedder: Embedder,
    user_id: uuid.UUID,
    words: str,
    *,
    wait: float = MEANING_WAIT_SECONDS,
    limit: int = MOST,
) -> list[Found]:
    """The notes holding every word, merged with those closest in meaning. Each note is
    given once, with the piece that matched."""
    everything = await notes(db, user_id)
    # Also with nothing written, so that pieces of deleted notes do not stay behind.
    ready = await refresh(db, user_id, everything, embedder, wait)
    if not everything:
        return []
    terms = words.split()
    matched: dict[Key, str] = {}
    exact: list[Key] = []
    for note in everything:
        folded = f"{note.company} {note.role} {note.text}".casefold()
        if terms and all(term.casefold() in folded for term in terms):
            exact.append((note.kind, note.source_id))
            matched[(note.kind, note.source_id)] = snippet(note.text, terms[0])
    near: list[Key] = []
    if ready:
        try:
            vector = await asyncio.wait_for(embedder.query(words), wait)
        except (EmbeddingUnavailable, TimeoutError):
            vector = None
        if vector is not None:
            distance = NoteChunk.embedding.cosine_distance(vector)
            await db.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
            rows = (
                await db.execute(
                    select(NoteChunk.source_kind, NoteChunk.source_id, NoteChunk.content)
                    .where(
                        NoteChunk.user_id == user_id,
                        NoteChunk.embedded_with == embedder.name,
                        distance <= 1 - MEANING_FLOOR,
                    )
                    .order_by(distance, NoteChunk.id)
                    .limit(limit * 3)
                )
            ).all()
            for kind, source_id, content in rows:
                if (kind, source_id) not in near:
                    near.append((kind, source_id))
                matched.setdefault((kind, source_id), snippet(content, ""))
    by_key = {(note.kind, note.source_id): note for note in everything}
    return [
        Found(key[0], key[1], by_key[key].company, by_key[key].role, matched[key])
        for key in merge(exact, near)
        if key in by_key
    ][:limit]
