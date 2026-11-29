"""Studio and application packs (FR-128 to FR-135).

Everything NxtRole writes waits here as a draft. Approving keeps it as the version to use;
the owner copies it and sends it themselves. Every change can be undone.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import framework
from app.ai import about
from app.applications import board
from app.applications import service as pipeline
from app.applications import target as applications
from app.companies.models import Company
from app.core.errors import AppError
from app.core.time import IST
from app.documents import target
from app.documents.models import Document, DocumentVersion
from app.documents.schemas import (
    PLACEHOLDER,
    Detail,
    Documents,
    JobRef,
    Keywords,
    MessageText,
    PackText,
    Run,
    Step,
    Summary,
    VersionOut,
    Waiting,
)
from app.followups.service import state_of
from app.history import service as history
from app.history.models import Event, Proposal
from app.history.snapshot import not_found
from app.jobs import listing
from app.jobs.models import Job
from app.matching.models import JobScore
from app.resume import keywords
from app.resume.schemas import ResumeText
from app.worker.run_models import AgentRun

CHANGE = "document"
# Which shape the owner's edits of each kind take.
SHAPES: dict[str, type[BaseModel]] = {"pack": PackText, "resume": ResumeText}
# Parts of a body that are not the owner's words.
NOT_WORDS = frozenset({"research", "blanks", "context", "template", "facts"})


def _texts(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in NOT_WORDS:
                yield from _texts(item)


def words_of(body: dict[str, Any]) -> str:
    return "\n".join(_texts(body))


def blanks_in(body: dict[str, Any]) -> list[str]:
    """The placeholders still in the owner's words, in order, once each."""
    return list(dict.fromkeys(PLACEHOLDER.findall(words_of(body))))


async def document(db: AsyncSession, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    statement = select(Document).where(
        Document.user_id == user_id, Document.id == document_id, Document.removed.is_(False)
    )
    found = (await db.scalars(statement)).one_or_none()
    if found is None:
        raise not_found()
    return found


async def version_of(db: AsyncSession, found: Document) -> DocumentVersion | None:
    statement = select(DocumentVersion).where(
        DocumentVersion.document_id == found.id, DocumentVersion.number == found.current
    )
    return (await db.scalars(statement)).one_or_none()


async def change(
    db: AsyncSession,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    values: dict[str, Any],
    version: int | None,
) -> Event | None:
    return await history.apply_change(
        db, user_id, CHANGE, document_id, values, expected_version=version
    )


async def visible_job(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> listing.Row:
    statement = listing.base(user_id).where(Job.id == job_id)
    found = (await db.execute(statement)).first()
    if found is None:
        raise not_found()
    return listing.Row(*found)


async def start_pack(
    db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, tone: str
) -> tuple[uuid.UUID, uuid.UUID | None, bool]:
    """The pack of a job, made new unless one is there (E-45). The last value says whether
    a run needs starting."""
    row = await visible_job(db, user_id, job_id)
    if row.check is not None and row.check.level == "risky":
        raise AppError(
            "risky_job",
            "This job looks risky, so no pack is made for it. Check the trust signals.",
            409,
        )
    if await about.approved_profile(db, user_id) is None:
        raise AppError("profile_not_approved", "Approve your profile first.", 409)
    existing = (
        await db.scalars(
            select(Document).where(
                Document.user_id == user_id,
                Document.job_id == job_id,
                Document.kind == "pack",
                Document.removed.is_(False),
                Document.status != "failed",
            )
        )
    ).first()
    if existing is not None:
        return existing.id, existing.run_id, False
    document_id = uuid.uuid4()
    run = await framework.create(
        db,
        user_id,
        "pack",
        {"document_id": str(document_id), "job_id": str(job_id), "tone": tone},
    )
    card = await applications.of_job(db, user_id, job_id)
    db.add(
        Document(
            id=document_id,
            user_id=user_id,
            kind="pack",
            job_id=job_id,
            application_id=card.id if card else None,
            title=f"Application pack: {row.job.title}",
            status="making",
            tone=tone,
            run_id=run.id,
        )
    )
    await db.flush()
    return document_id, run.id, True


async def add_version(
    db: AsyncSession,
    user_id: uuid.UUID,
    found: Document,
    body: dict[str, Any],
    checks: dict[str, Any],
    made_by: str,
    model: str = "",
) -> int:
    latest = await db.scalar(
        select(func.max(DocumentVersion.number)).where(DocumentVersion.document_id == found.id)
    )
    number = int(latest or 0) + 1
    db.add(
        DocumentVersion(
            user_id=user_id,
            document_id=found.id,
            number=number,
            body=body,
            checks=checks,
            made_by=made_by,
            model=model,
        )
    )
    await db.flush()
    return number


async def edit(
    db: AsyncSession,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    version: int,
    body: dict[str, Any],
) -> Event | None:
    found = await document(db, user_id, document_id)
    current = await version_of(db, found)
    if current is None:
        raise AppError("not_ready", "The draft is still being made.", 409)
    shape = SHAPES.get(found.kind, MessageText)
    try:
        checked = shape.model_validate(body).model_dump(mode="json")
    except ValidationError:
        raise AppError("validation_error", "Some part of the draft is not valid.", 422) from None
    merged = current.body | checked
    if merged == current.body:
        return None
    if found.version != version:
        raise AppError(
            "conflict",
            "This was changed somewhere else. Reload to see the latest, then try again.",
            409,
        )
    number = await add_version(db, user_id, found, merged, current.checks, "you")
    return await change(db, user_id, found.id, {"current": number, "status": "draft"}, version)


async def approve(
    db: AsyncSession, user_id: uuid.UUID, document_id: uuid.UUID, version: int
) -> tuple[Event | None, uuid.UUID | None]:
    """Approval needs every blank filled. Returns the run that was waiting for it."""
    found = await document(db, user_id, document_id)
    current = await version_of(db, found)
    if current is None or found.status not in ("draft", "approved", "sent"):
        raise AppError("not_ready", "The draft is not ready to approve.", 409)
    left = blanks_in(current.body)
    if left:
        raise AppError(
            "blocked_placeholders",
            f"Fill in {', '.join(left)} before approving.",
            409,
            extra={"blanks": left},
        )
    event = await change(db, user_id, found.id, {"status": "approved"}, version)
    return event, found.run_id


async def mark_sent(
    db: AsyncSession, user_id: uuid.UUID, document_id: uuid.UUID, version: int
) -> Event | None:
    found = await document(db, user_id, document_id)
    if found.status != "approved":
        raise AppError("not_approved", "Approve it first.", 409)
    return await change(db, user_id, found.id, {"status": "sent"}, version)


async def remove(
    db: AsyncSession, user_id: uuid.UUID, document_id: uuid.UUID, version: int
) -> Event | None:
    await document(db, user_id, document_id)
    return await change(db, user_id, document_id, {"exists": False}, version)


async def _waiting(db: AsyncSession, user_id: uuid.UUID) -> list[Waiting]:
    """Follow-ups that are due and answers suggested for interviews."""
    today = datetime.now(UTC).astimezone(IST).date()
    cards = await pipeline.shown(db, user_id)
    places = await board.places(db, [card.job_id for card in cards])
    found = [
        Waiting(
            kind="follow_up",
            title=f"Follow-up to {places[card.job_id].company}",
            href="/follow-ups",
        )
        for card in cards
        if (where := state_of(card, today)) is not None and where.due and card.job_id in places
    ]
    suggestions = await db.scalar(
        select(func.count()).where(
            Proposal.user_id == user_id,
            Proposal.status == "pending",
            Proposal.kind == "interview_answer",
        )
    )
    if suggestions:
        found.append(
            Waiting(
                kind="interview_answer",
                title=f"Suggested interview answers: {suggestions}",
                href="/progress?tab=log",
            )
        )
    return found


async def documents(db: AsyncSession, user_id: uuid.UUID) -> Documents:
    rows = (
        await db.execute(
            select(Document, DocumentVersion.body, DocumentVersion.created_at, Company.name)
            .outerjoin(
                DocumentVersion,
                (DocumentVersion.document_id == Document.id)
                & (DocumentVersion.number == Document.current),
            )
            .outerjoin(Job, Job.id == Document.job_id)
            .outerjoin(Company, Company.id == Job.company_id)
            .where(
                Document.user_id == user_id,
                Document.removed.is_(False),
                Document.kind != "resume",
            )
            .order_by(Document.created_at.desc(), Document.id)
            .limit(100)
        )
    ).all()
    return Documents(
        documents=[
            Summary(
                id=found.id,
                kind=found.kind,
                title=found.title,
                status=found.status,
                company=company,
                updated_at=changed or found.created_at,
                blanks=len(blanks_in(body)) if body else 0,
            )
            for found, body, changed, company in rows
        ],
        waiting=await _waiting(db, user_id),
    )


async def _job(db: AsyncSession, job_id: uuid.UUID) -> JobRef | None:
    row = (
        await db.execute(
            select(Job, Company.name)
            .join(Company, Company.id == Job.company_id)
            .where(Job.id == job_id)
        )
    ).first()
    if row is None:
        return None
    job, company = row
    return JobRef(
        id=job.id,
        title=job.title,
        company=company,
        company_id=job.company_id,
        apply_url=job.apply_url or job.url,
        closed=job.closed_at is not None,
    )


async def _keywords(
    db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, text: str
) -> Keywords | None:
    job = await db.get(Job, job_id)
    if job is None:
        return None
    missing = await db.scalar(
        select(JobScore.missing_skills)
        .where(JobScore.user_id == user_id, JobScore.job_id == job_id)
        .order_by(JobScore.created_at.desc())
        .limit(1)
    )
    wanted = keywords.of_job(job.title, job.description_text, missing or [])
    if not wanted:
        return None
    present, absent = keywords.split(wanted, text)
    return Keywords(percent=keywords.percent(present, absent), present=present, missing=absent)


async def _run(db: AsyncSession, user_id: uuid.UUID, run_id: uuid.UUID) -> Run | None:
    found = (
        await db.scalars(select(AgentRun).where(AgentRun.user_id == user_id, AgentRun.id == run_id))
    ).one_or_none()
    if found is None:
        return None
    status, problem = framework.shown(found, datetime.now(UTC))
    return Run(
        id=found.id,
        status=status,
        problem=problem,
        tool_calls=int(found.counts.get("tool_calls", 0)),
        steps=[
            Step(name=str(s["name"]), ok=bool(s["ok"]), summary=str(s["summary"]))
            for s in found.steps
        ],
    )


async def detail(db: AsyncSession, user_id: uuid.UUID, document_id: uuid.UUID) -> Detail:
    found = await document(db, user_id, document_id)
    current = await version_of(db, found)
    versions = (
        await db.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == found.id)
            .order_by(DocumentVersion.number.desc())
        )
    ).all()
    body = current.body if current else {}
    return Detail(
        id=found.id,
        kind=found.kind,
        title=found.title,
        status=found.status,
        tone=found.tone,
        version=found.version,
        current=found.current,
        body=body,
        checks=current.checks if current else {},
        made_by=current.made_by if current else "ai",
        versions=[
            VersionOut(number=v.number, made_by=v.made_by, created_at=v.created_at)
            for v in versions
        ],
        blanks=blanks_in(body),
        job=await _job(db, found.job_id) if found.job_id else None,
        application_id=found.application_id,
        keywords=(
            await _keywords(db, user_id, found.job_id, words_of(body))
            if found.job_id and body
            else None
        ),
        run=await _run(db, user_id, found.run_id) if found.run_id else None,
    )


async def target_row(db: AsyncSession, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    found = await target.row(db, user_id, document_id)
    if found is None or found.removed:
        raise not_found()
    return found
