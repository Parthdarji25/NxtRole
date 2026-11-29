"""The resume builder under /api/resume (FR-140 to FR-146)."""

import re
import uuid
from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import checks
from app.ai import about, prompts
from app.ai.factory import gateway_for
from app.ai.models import RESUME_REVIEW
from app.ai.privacy import EMAIL, PHONE, Identity
from app.applications import board
from app.applications import service as pipeline
from app.core.body_limit import Allowance
from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.db.session import set_current_user
from app.documents import service as documents
from app.documents.models import Document, DocumentVersion
from app.documents.schemas import Started
from app.files import text as files
from app.jobs.models import Job
from app.matching.models import JobScore
from app.resume import ats, build, keywords, tex
from app.resume.schemas import (
    JobChoice,
    KeywordsOut,
    Parsed,
    Resume,
    ResumeRef,
    ResumeText,
    Review,
    SaveResume,
    Suggestions,
)

router = APIRouter(prefix="/api/resume", tags=["resume"])

REVIEWS_A_MINUTE = 5
JOBS_OFFERED = 30
PROMPT = ("resume_review", 1)
HEADINGS = ("summary", "skills", "experience", "projects", "education", "certifications")
UPLOADS = Allowance(
    "PUT", re.compile(r"/api/resume/parse"), files.MAX_BYTES + 1_000, "That file is over 5 MB."
)


def _body(stored: dict[str, Any]) -> ResumeText:
    return ResumeText.model_validate(
        {name: value for name, value in stored.items() if name in ResumeText.model_fields}
    )


async def _resumes(db: AsyncSession, user_id: uuid.UUID) -> Sequence[Document]:
    statement = (
        select(Document)
        .where(Document.user_id == user_id, Document.kind == "resume", Document.removed.is_(False))
        # The master first, then the newest named versions.
        .order_by(Document.job_id.is_not(None), Document.created_at)
    )
    return (await db.scalars(statement)).all()


async def _choices(db: AsyncSession, user_id: uuid.UUID) -> list[JobChoice]:
    """Jobs to tailor for: the ones in the pipeline, newest first."""
    cards = [c for c in await pipeline.shown(db, user_id) if c.stage != "closed"]
    places = await board.places(db, [card.job_id for card in cards])
    return [
        JobChoice(
            id=card.job_id, title=places[card.job_id].title, company=places[card.job_id].company
        )
        for card in cards[:JOBS_OFFERED]
        if card.job_id in places
    ]


async def _job(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> tuple[Job, str]:
    row = await documents.visible_job(db, user_id, job_id)
    return row.job, row.company


async def _keywords(
    db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, text: str
) -> KeywordsOut:
    job, company = await _job(db, user_id, job_id)
    missing = await db.scalar(
        select(JobScore.missing_skills)
        .where(JobScore.user_id == user_id, JobScore.job_id == job_id)
        .order_by(JobScore.created_at.desc())
        .limit(1)
    )
    wanted = keywords.of_job(job.title, job.description_text, missing or [])
    present, absent = keywords.split(wanted, text)
    return KeywordsOut(
        job=JobChoice(id=job.id, title=job.title, company=company),
        percent=keywords.percent(present, absent),
        present=present,
        missing=absent,
    )


@router.get("", response_model=Resume)
async def resume(
    current: CurrentUser,
    resume_id: Annotated[uuid.UUID | None, Query(alias="id")] = None,
    job_id: uuid.UUID | None = None,
) -> Resume:
    db, user_id = current.db, current.user.id
    saved = await _resumes(db, user_id)
    chosen = next((d for d in saved if d.id == resume_id), None) if resume_id else None
    if resume_id and chosen is None:
        raise AppError("not_found", "That resume is not here.", 404)
    if chosen is None and saved:
        chosen = saved[0]
    profile = await about.approved_profile(db, user_id)
    if chosen is not None:
        version = await documents.version_of(db, chosen)
        body = _body(version.body if version else {})
    else:
        identity: Identity = await about.identity_of(db, user_id, profile)
        body = build.from_facts(profile.facts if profile else [], identity)
    blanks = documents.blanks_in(body.model_dump(exclude={"contact"}))
    wanted_job = job_id or (chosen.job_id if chosen else None)
    changed: dict[uuid.UUID, DocumentVersion] = {}
    for each in saved:
        found = await documents.version_of(db, each)
        if found is not None:
            changed[each.id] = found
    return Resume(
        has_profile=profile is not None,
        resumes=[
            ResumeRef(
                id=d.id,
                title=d.title,
                job_id=d.job_id,
                updated_at=changed[d.id].created_at if d.id in changed else d.created_at,
            )
            for d in saved
        ],
        id=chosen.id if chosen else None,
        title=chosen.title if chosen else "Master resume",
        version=chosen.version if chosen else 0,
        body=body,
        blanks=blanks,
        ats=ats.check(body, blanks),
        keywords=(
            await _keywords(db, user_id, wanted_job, documents.words_of(body.model_dump()))
            if wanted_job
            else None
        ),
        jobs=await _choices(db, user_id),
    )


@router.post("", response_model=Started, status_code=201)
async def save_new(body: SaveResume, current: CurrentUser) -> Started:
    """Saves a resume under a name. Later edits go through the draft's own address."""
    db, user_id = current.db, current.user.id
    if await about.approved_profile(db, user_id) is None:
        raise AppError("profile_not_approved", "Approve your profile first.", 409)
    if len(await _resumes(db, user_id)) >= 20:
        raise AppError("too_many", "Delete a saved resume before adding another.", 409)
    if body.job_id is not None:
        await _job(db, user_id, body.job_id)
    document = Document(
        id=uuid.uuid4(),
        user_id=user_id,
        kind="resume",
        job_id=body.job_id,
        title=body.title,
    )
    db.add(document)
    await db.flush()
    await documents.add_version(db, user_id, document, body.body.model_dump(mode="json"), {}, "you")
    return Started(document_id=document.id, run_id=None)


@router.get("/{resume_id}/tex")
async def tex_file(resume_id: uuid.UUID, current: CurrentUser) -> Response:
    found = await documents.document(current.db, current.user.id, resume_id)
    version = await documents.version_of(current.db, found)
    if found.kind != "resume" or version is None:
        raise AppError("not_found", "That resume is not here.", 404)
    body = _body(version.body)
    blanks = documents.blanks_in(body.model_dump(exclude={"contact"}))
    if blanks:
        raise AppError(
            "blocked_placeholders",
            f"Fill in {', '.join(blanks)} before downloading.",
            409,
            extra={"blanks": blanks},
        )
    return Response(
        tex.render(body),
        media_type="application/x-tex; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="resume.tex"'},
    )


def _lines(body: ResumeText) -> list[str]:
    return [
        line
        for line in (
            body.summary,
            *(bullet for job in body.experience for bullet in job.bullets),
            *body.projects,
        )
        if line
    ]


@router.post("/{resume_id}/review", response_model=Review)
async def review(
    resume_id: uuid.UUID, request: Request, current: CurrentUser, job_id: uuid.UUID
) -> Review:
    """Better wording for one job, from the same facts. Nothing changes until the owner
    edits the resume (FR-141)."""
    state, user_id = request.app.state, current.user.id
    await enforce_rate_limit(state.redis, f"review:{user_id}", REVIEWS_A_MINUTE, 60)
    found = await documents.document(current.db, user_id, resume_id)
    version = await documents.version_of(current.db, found)
    if found.kind != "resume" or version is None:
        raise AppError("not_found", "That resume is not here.", 404)
    job, company = await _job(current.db, user_id, job_id)
    body = _body(version.body)
    async with state.sessions.begin() as db:
        await set_current_user(db, user_id)
        profile = await about.approved_profile(db, user_id)
        if profile is None:
            raise AppError("profile_not_approved", "Approve your profile first.", 409)
        identity = await about.identity_of(db, user_id, profile)
        facts = list(profile.facts)
    lines = _lines(body)
    if not lines:
        return Review(suggestions=[], left_out=0)
    answer = await gateway_for(state, user_id).run(
        RESUME_REVIEW,
        prompts.load(*PROMPT),
        {
            "facts": checks.facts_text(facts),
            "lines": "\n".join(lines),
            "job": f"{job.title} at {company}\n\n{job.description_text[:3_000]}",
        },
        Suggestions,
        identity=identity,
    )
    value = answer.value
    if answer.redaction is not None:
        value = Suggestions.model_validate(answer.redaction.restore(value.model_dump()))
    known = [checks.fact_line(fact) for fact in facts]
    kept = [
        s
        for s in value.suggestions[:5]
        if s.before in lines
        and s.after.strip()
        and s.after != s.before
        and not checks.problems(s.after, [*known, s.before])
        and not checks.padding(s.after, [*known, s.before])
    ]
    return Review(suggestions=kept, left_out=len(value.suggestions) - len(kept))


@router.put("/parse", response_model=Parsed)
async def parse(request: Request, current: CurrentUser) -> Parsed:
    """What a program reads from an exported PDF. The file is not kept (FR-144)."""
    state = request.app.state
    await enforce_rate_limit(state.redis, f"parse:{current.user.id}", REVIEWS_A_MINUTE, 60)
    data = await request.body()
    content_type = request.headers.get("content-type", "").split(";")[0].strip()
    extracted = await files.read_resume(data, content_type)
    lowered = [line.strip().casefold() for line in extracted.text.splitlines()]
    headings = [h for h in HEADINGS if any(line.startswith(h) for line in lowered)]
    warnings = []
    if not headings:
        warnings.append("No plain section headings were found.")
    if extracted.truncated:
        warnings.append("Only the start of the file was read: it is very long.")
    return Parsed(
        text=extracted.text[:8_000],
        headings=headings,
        email_found=bool(EMAIL.search(extracted.text)),
        phone_found=bool(PHONE.search(extracted.text)),
        warnings=warnings,
    )
