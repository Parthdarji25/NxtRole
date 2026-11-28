"""Scores the best jobs for one person (FR-064 to FR-070).

Each job is scored twice, by different models when possible. Every quoted reason is checked
against the posting; a bad quote is asked for again once and then dropped. The same job,
profile, wishes and prompt are never scored twice. When the AI limits run out, the rest wait
as "pending" for the next run.
"""

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Literal

import structlog
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import prompts
from app.ai.gateway import Gateway
from app.ai.models import JOB_SCORE_A, JOB_SCORE_B, Purpose
from app.ai.privacy import Identity, Redaction
from app.companies.models import Company
from app.core.errors import AppError
from app.db.session import set_current_user
from app.files.models import File
from app.jobs.models import Job
from app.matching import quotes, rank
from app.matching.embed import Embedder, EmbeddingUnavailable
from app.matching.index import embed_jobs, profile_vector, stored_as
from app.matching.models import EvalLabel, JobScore
from app.preferences.target import current_values
from app.profile import repository as profiles
from app.profile.models import ProfileVersion
from app.rules import repository as rules_repository
from app.trust.judge import STOP_CODES, without_contacts
from app.users import repository as users

PROMPT = ("job_score", 1)
UNSURE_GAP = 5
# A shorter posting says too little to be sure about.
SHORT_POST_WORDS = 80
REASONS = 3
MISSING_SKILLS = 8
# A longer "skill" is a sentence, not a name.
SKILL_WORDS = 5
# Kind to the free allowance per minute, and enough to judge from.
JOB_CHARACTERS = 4_000
PROFILE_CHARACTERS = 3_000
# Labels needed before some are shown to the AI as examples, and how many of each kind.
LABELS_FOR_EXAMPLES = 6
EXAMPLES_PER_LABEL = 2
EXAMPLE_CHARACTERS = 250

log = structlog.get_logger("nxtrole.scoring")


class Reason(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["good", "gap"]
    point: str
    quote: str


class ScoreAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: Annotated[int, Field(ge=0, le=100)]
    reasons: list[Reason]
    missing_skills: list[str]


@dataclass
class Scored:
    scored: int = 0
    # Already scored for the same words, profile and wishes.
    cached: int = 0
    # Still waiting for the AI.
    pending: int = 0
    # Why nothing, or not everything, was scored, in words to show.
    stopped: str | None = None
    jobs: list[uuid.UUID] = field(default_factory=list)


@dataclass(frozen=True)
class _Posting:
    job_id: uuid.UUID
    title: str
    company: str
    text: str
    # What the person reads and the quotes are checked against.
    words: str
    content_hash: str
    outside: bool


@dataclass(frozen=True)
class _About:
    """What is sent about the person, and what must be hidden in it."""

    profile: ProfileVersion
    profile_text: str
    wanted_text: str
    titles: list[str]
    identity: Identity
    examples: str
    example_jobs: frozenset[uuid.UUID]


def profile_lines(facts: Sequence[dict[str, object]]) -> str:
    lines = []
    for fact in facts:
        if fact.get("kind") == "location":
            continue
        parts = [str(fact.get("value", ""))]
        if fact.get("company"):
            parts.append(f"at {fact['company']}")
        if fact.get("dates"):
            parts.append(f"({fact['dates']})")
        lines.append(f"- {fact.get('kind')}: {' '.join(parts)}")
    return "\n".join(lines)[:PROFILE_CHARACTERS]


async def wanted_lines(db: AsyncSession, user_id: uuid.UUID) -> tuple[str, list[str]]:
    wanted = await current_values(db, user_id)
    lines = []
    if wanted.titles:
        lines.append(f"Job titles: {', '.join(wanted.titles)}")
    if wanted.places:
        lines.append(f"Places: {', '.join(wanted.places)}")
    lines.append(f"Ways of working: {', '.join(wanted.work_modes)}")
    if wanted.min_salary_lpa is not None:
        lines.append(f"Pay: at least {wanted.min_salary_lpa} lakh rupees a year")
    if wanted.experience_min is not None or wanted.experience_max is not None:
        lines.append(
            f"Experience wanted in a job: {wanted.experience_min or 0} to "
            f"{wanted.experience_max if wanted.experience_max is not None else 'any'} years"
        )
    if wanted.notice_days is not None:
        lines.append(f"Notice period: {wanted.notice_days} days")
    return "\n".join(lines), wanted.titles


async def identity_of(db: AsyncSession, user_id: uuid.UUID, profile: ProfileVersion) -> Identity:
    """What the owner confirmed should be hidden, from the resume of this profile, or else
    the newest one; with only the account's name and email when there is none."""
    files = (
        await db.scalars(
            select(File)
            .where(File.user_id == user_id, File.hidden_identity.is_not(None))
            .order_by(File.id != profile.source_file_id, File.created_at.desc())
            .limit(1)
        )
    ).first()
    if files is not None and files.hidden_identity is not None:
        return Identity.model_validate(files.hidden_identity)
    user = await users.get(db, user_id)
    assert user is not None  # noqa: S101  (signed in as this user)
    name = (user.display_name or "").strip()
    if len(name) < 2:
        name = user.email.split("@")[0] if len(user.email.split("@")[0]) >= 2 else user.email
    return Identity(name=name[:80], emails=[user.email])


async def example_labels(db: AsyncSession, user_id: uuid.UUID) -> list[EvalLabel]:
    """The labels shown to the AI as examples, once there are enough: the oldest of each kind.
    They are never counted when the scoring is tested (D-060)."""
    found = (
        await db.scalars(
            select(EvalLabel)
            .where(EvalLabel.user_id == user_id)
            .order_by(EvalLabel.created_at, EvalLabel.id)
        )
    ).all()
    if len(found) < LABELS_FOR_EXAMPLES:
        return []
    chosen = []
    for label in ("good", "not_for_me"):
        chosen += [item for item in found if item.label == label][:EXAMPLES_PER_LABEL]
    return chosen


async def _examples(db: AsyncSession, user_id: uuid.UUID) -> tuple[str, frozenset[uuid.UUID]]:
    chosen = await example_labels(db, user_id)
    lines = []
    for item in chosen:
        row = (
            await db.execute(
                select(Job.title, Company.name, Job.description_text)
                .join(Company, Company.id == Job.company_id)
                .where(Job.id == item.job_id)
            )
        ).first()
        if row is not None:
            word = "Good fit" if item.label == "good" else "Not a fit"
            snippet = " ".join(without_contacts(row[2]).split())[:EXAMPLE_CHARACTERS]
            lines.append(f"- {word}: {row[0]} at {row[1]}. {snippet}")
    return "\n".join(lines) or "None yet.", frozenset(item.job_id for item in chosen)


async def _about(db: AsyncSession, user_id: uuid.UUID, profile: ProfileVersion) -> _About:
    wanted_text, titles = await wanted_lines(db, user_id)
    examples, example_jobs = await _examples(db, user_id)
    return _About(
        profile=profile,
        profile_text=profile_lines(profile.facts),
        wanted_text=wanted_text,
        titles=titles,
        identity=await identity_of(db, user_id, profile),
        examples=examples,
        example_jobs=example_jobs,
    )


def input_hash(posting: _Posting, about: _About) -> str:
    """Changes when the job's words or what the person wants change. The profile version and
    the prompt are separate columns. Examples are left out: a new label must not score
    every job again."""
    return hashlib.sha256(f"{posting.content_hash}\x1f{about.wanted_text}".encode()).hexdigest()


async def _postings(
    db: AsyncSession, ids: Sequence[uuid.UUID], outside: frozenset[uuid.UUID]
) -> list[_Posting]:
    rows = (
        await db.execute(
            select(
                Job.id,
                Job.title,
                Company.name,
                Job.location_raw,
                Job.salary_text,
                Job.posted_at,
                Job.description_text,
                Job.content_hash,
            )
            .join(Company, Company.id == Job.company_id)
            .where(Job.id.in_(list(ids)))
        )
    ).all()
    found = {}
    for job_id, title, company, place, pay, posted, description, content_hash in rows:
        posted_on = posted.date().isoformat() if posted else "not stated"
        text = "\n".join(
            [
                f"Title: {title}",
                f"Company: {company}",
                f"Place: {place or 'not stated'}",
                f"Pay: {pay or 'not stated'}",
                f"Posted: {posted_on}",
                "",
                without_contacts(description)[:JOB_CHARACTERS],
            ]
        )
        found[job_id] = _Posting(
            job_id=job_id,
            title=title,
            company=company,
            text=text,
            words=quotes.posting_words(title, company, place, pay, description),
            content_hash=content_hash,
            outside=job_id in outside,
        )
    return [found[job_id] for job_id in ids if job_id in found]


@dataclass(frozen=True)
class _Pass:
    score: int
    reasons: list[Reason]
    missing: list[str]
    model: str
    redaction: Redaction | None


def checked_reasons(reasons: Sequence[Reason], words: str) -> list[Reason]:
    cleaned = [
        reason.model_copy(update={"quote": quotes.without_label(reason.quote)})
        for reason in reasons
    ]
    return [reason for reason in cleaned if quotes.in_posting(reason.quote, words)]


async def _pass(gateway: Gateway, purpose: Purpose, posting: _Posting, about: _About) -> _Pass:
    """One scoring. If a quote is not in the posting, asks once more and keeps the better."""
    prompt = prompts.load(*PROMPT)
    data = {
        "profile": about.profile_text,
        "wanted": about.wanted_text,
        "examples": about.examples,
        "job": posting.text,
    }
    best: _Pass | None = None
    for _ in range(2):
        answer = await gateway.run(purpose, prompt, data, ScoreAnswer, identity=about.identity)
        asked = answer.value.reasons[:REASONS]
        good = checked_reasons(asked, posting.words)
        found = _Pass(
            score=answer.value.score,
            reasons=good,
            missing=answer.value.missing_skills,
            model=answer.model,
            redaction=answer.redaction,
        )
        if best is None or len(found.reasons) > len(best.reasons):
            best = found
        if len(good) == len(asked) == REASONS:
            break
    assert best is not None  # noqa: S101  (the loop runs at least once)
    return best


def combine(first: _Pass, second: _Pass, words: str) -> dict[str, object]:
    reasons: list[dict[str, str]] = []
    seen: set[str] = set()
    for one in (first, second):
        for reason in one.reasons:
            key = quotes.posting_words(reason.quote)
            if key not in seen and len(reasons) < REASONS:
                seen.add(key)
                point = reason.point
                if one.redaction is not None:
                    point = str(one.redaction.restore(point))
                reasons.append(
                    {"kind": reason.kind, "point": point[:300], "quote": reason.quote[:300]}
                )
    missing: dict[str, str] = {}
    for skill in [*first.missing, *second.missing]:
        tidy = " ".join(skill.split())[:60]
        # Only short names of skills the posting really has.
        if tidy and len(tidy.split()) <= SKILL_WORDS and quotes.posting_words(tidy) in words:
            missing.setdefault(tidy.casefold(), tidy)
    short = len(words.split()) < SHORT_POST_WORDS
    return {
        "score_a": first.score,
        "score_b": second.score,
        "score": round((first.score + second.score) / 2),
        "unsure": abs(first.score - second.score) >= UNSURE_GAP or not reasons or short,
        "reasons": reasons,
        "missing_skills": list(missing.values())[:MISSING_SKILLS],
        "model": ", ".join(dict.fromkeys([first.model, second.model])),
    }


async def _row(
    db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, about: _About, prompt: str
) -> JobScore | None:
    statement = select(JobScore).where(
        JobScore.user_id == user_id,
        JobScore.job_id == job_id,
        JobScore.profile_version_id == about.profile.id,
        JobScore.prompt_version == prompt,
    )
    return (await db.scalars(statement)).one_or_none()


async def score_jobs(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway,
    embedder: Embedder,
    user_id: uuid.UUID,
    *,
    limit: int,
    only: Sequence[uuid.UUID] | None = None,
    now: datetime | None = None,
) -> Scored:
    """Scores the best jobs, or exactly the jobs in `only`."""
    now = now or datetime.now(UTC)
    result = Scored()
    prompt = prompts.load(*PROMPT).name
    await embed_jobs(sessions, embedder)

    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        profile = await profiles.approved(db, user_id)
        if profile is None:
            result.stopped = "Approve your profile first: nothing is scored without it."
            return result
        about = await _about(db, user_id, profile)
        if only is None:
            try:
                vector = await profile_vector(db, embedder, profile)
            except EmbeddingUnavailable:
                vector = None
            chosen = await rank.choose(
                db,
                user_id,
                await rules_repository.active(db, user_id),
                vector,
                stored_as(embedder),
                about.titles,
                limit,
            )
            wanted, outside = [*chosen.inside, *chosen.outside], frozenset(chosen.outside)
        else:
            wanted, outside = list(only), frozenset()
        postings = await _postings(db, wanted, outside)
        todo: list[tuple[_Posting, str]] = []
        for posting in postings:
            key = input_hash(posting, about)
            row = await _row(db, user_id, posting.job_id, about, prompt)
            if row is not None and row.score is not None and row.input_hash == key:
                result.cached += 1
                row.outside_rules = posting.outside
                continue
            if row is None:
                # Shown as "AI score pending" until the answer is saved.
                db.add(
                    JobScore(
                        user_id=user_id,
                        job_id=posting.job_id,
                        profile_version_id=profile.id,
                        prompt_version=prompt,
                        input_hash=key,
                        outside_rules=posting.outside,
                    )
                )
            todo.append((posting, key))

    result.pending = len(todo)
    for posting, key in todo:
        try:
            first = await _pass(gateway, JOB_SCORE_A, posting, about)
            second = await _pass(gateway, JOB_SCORE_B, posting, about)
        except AppError as error:
            if error.code in STOP_CODES:
                result.stopped = error.message
                break
            # An unusable answer for this one job: it waits for the next run.
            log.warning("job_not_scored", code=error.code)
            continue
        values = combine(first, second, posting.words)
        async with sessions.begin() as db:
            await set_current_user(db, user_id)
            row = await _row(db, user_id, posting.job_id, about, prompt)
            if row is None:
                continue
            for name, value in values.items():
                setattr(row, name, value)
            row.input_hash = key
            row.outside_rules = posting.outside
            row.scored_at = now
        result.scored += 1
        result.pending -= 1
        result.jobs.append(posting.job_id)
    return result
