"""Adding a job by hand: from a link, or typed in (FR-045 to FR-047, D-007).

A job added this way is private to its owner. It goes through the same cleaning and trust
check as a fetched one, and is never called "on the company's job board" unless the board
NxtRole reads lists the same job.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.companies import repository as companies
from app.companies.detect import NAMES, BoardAddress, FetchPage, board_from_url
from app.core.errors import AppError
from app.jobs import page
from app.jobs.fetch import ADAPTERS
from app.jobs.models import Job, JobSighting
from app.jobs.normalize import JobDraft, normalize
from app.jobs.schemas import AddJob, FilledFields
from app.sources import safe_fetch
from app.sources.base import JsonGetter, Posting, SourceError
from app.sources.models import Source
from app.trust.service import check_jobs


def _job_id(url: str, board: BoardAddress) -> str | None:
    """The part of a board address that names one job."""
    pieces = [piece for piece in url.split("?")[0].rstrip("/").split("/") if piece]
    if pieces and pieces[-1] in ("apply", "application"):
        pieces.pop()
    token = board.token.removeprefix("eu:")
    return pieces[-1] if pieces and pieces[-1] != token else None


def _from_posting(posting: Posting, company: str) -> FilledFields:
    draft = normalize(posting, company, keep_anywhere=True)
    assert draft is not None  # noqa: S101  (nothing is left out when kept anywhere)
    return FilledFields(
        title=draft.title,
        company=company,
        location=draft.location_raw or "",
        pay=draft.salary_text or "",
        experience="",
        description=draft.description_text,
    )


async def read_link(
    client: JsonGetter, url: str, *, fetch_page: FetchPage = safe_fetch.fetch_page
) -> tuple[FilledFields, str]:
    """The details found at a link, and where they were found. Raises `AppError` when the
    address may not be opened or cannot be read."""
    url = url.strip()
    # The same refusals apply to a board address: https only, no login sites.
    safe_fetch.check_url(url)
    board = board_from_url(url)
    wanted = _job_id(url, board) if board else None
    if board and wanted:
        try:
            postings = await ADAPTERS[board.kind].fetch(client, board.token)
        except SourceError:
            raise safe_fetch.fetch_failed() from None
        for posting in postings:
            if posting.external_id == wanted:
                company = posting.company_name or board.token.removeprefix("eu:").title()
                return _from_posting(posting, company), f"{NAMES[board.kind]} job board"
        raise AppError(
            "job_not_listed",
            "That job is no longer on the company's job board. Fill in the details by hand.",
            422,
        )
    found = await fetch_page(url)
    fields = FilledFields(**page.read(found.text))
    if not fields.title:
        raise safe_fetch.fetch_failed()
    host = found.url.split("/")[2].removeprefix("www.")
    return fields, host


def draft_of(wanted: AddJob, now: datetime) -> JobDraft:
    posting = Posting(
        external_id=str(uuid.uuid4()),
        title=wanted.title,
        description=wanted.description,
        description_is_html=False,
        url=wanted.link,
        apply_url=None,
        locations=(wanted.location,) if wanted.location else (),
        # "₹15-20 L" typed in the salary box is pay, whatever words surround it.
        salary_text=f"Salary: {wanted.pay}" if wanted.pay else None,
    )
    draft = normalize(posting, wanted.company, now, keep_anywhere=True)
    assert draft is not None  # noqa: S101  (nothing is left out when kept anywhere)
    return draft


async def add(db: AsyncSession, user_id: uuid.UUID, wanted: AddJob) -> Job:
    now = datetime.now(UTC)
    company = await companies.named(db, wanted.company)
    draft = draft_of(wanted, now)
    same = (
        # Row-level security limits this to shared jobs and the owner's own.
        select(Job)
        .where(Job.fingerprint == draft.fingerprint)
        .order_by(Job.added_by_user_id.is_not(None), Job.first_seen_at)
        .limit(1)
    )
    existing = (await db.scalars(same)).first()
    if existing is not None and not wanted.add_anyway:
        raise AppError(
            "duplicate_found",
            "NxtRole already has this job.",
            409,
            extra={"job_id": str(existing.id)},
        )
    values = {
        name: getattr(draft, name)
        for name in JobDraft.__dataclass_fields__
        if name != "salary_text"
    }
    if wanted.experience:
        typed = normalize(
            Posting("x", wanted.title, wanted.experience, False, None, None),
            wanted.company,
            now,
            keep_anywhere=True,
        )
        if typed and typed.experience_min is not None:
            values["experience_min"] = typed.experience_min
            values["experience_max"] = typed.experience_max
    source = (await db.scalars(select(Source.id).where(Source.kind == "manual"))).one()
    job = Job(
        **values,
        company_id=company.id,
        source_id=source,
        added_by_user_id=user_id,
        # Shown as the owner wrote it.
        salary_text=wanted.pay or draft.salary_text,
        first_seen_at=now,
        last_seen_at=now,
    )
    db.add(job)
    await db.flush()
    db.add(
        JobSighting(
            job_id=job.id, source_id=source, external_id=job.external_id, url=wanted.link,
            seen_at=now,
        )
    )  # fmt: skip
    on_board = existing is not None and existing.added_by_user_id is None
    await check_jobs(db, [job], from_board=on_board, now=now)
    return job
