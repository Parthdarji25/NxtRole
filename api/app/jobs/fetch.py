"""One run over the watched companies' job boards (J2). A board that fails never stops the
others (FR-030). Scheduling arrives in Phase 8; until then it is run by a command."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.companies.models import Company
from app.db.session import set_current_user
from app.jobs import repository
from app.jobs.ingest import Counts, save_board
from app.jobs.normalize import JobDraft, normalize
from app.matching.embed import Embedder
from app.matching.index import embed_jobs
from app.sources.ashby import Ashby
from app.sources.base import (
    Adapter,
    BoardNotFound,
    JsonGetter,
    SourceError,
    SourceRateLimited,
)
from app.sources.greenhouse import Greenhouse
from app.sources.lever import Lever
from app.sources.models import Source
from app.trust.service import check_jobs

# One adapter for each source that is fetched (D-056).
ADAPTERS: Mapping[str, Adapter] = {
    adapter.kind: adapter for adapter in (Greenhouse(), Lever(), Ashby())
}
# When a source stops answering, the next try is offered after this.
RETRY_AFTER = timedelta(hours=1)
UNEXPECTED = "Something went wrong reading this board."

log = structlog.get_logger("nxtrole.jobs")


@dataclass(frozen=True)
class Board:
    company_id: uuid.UUID
    company: str
    kind: str
    token: str


@dataclass
class BoardResult:
    board: Board
    # Jobs the board listed, and how many of those are in India or open to it.
    listed: int = 0
    shown: int = 0
    counts: Counts = field(default_factory=Counts)
    # Why it could not be read; empty when it worked.
    error: str | None = None


@dataclass
class Report:
    boards: list[BoardResult] = field(default_factory=list)
    # Jobs prepared for search by meaning; None when that was not asked for or did not work.
    embedded: int | None = None

    def totals(self) -> Counts:
        total = Counts()
        for result in self.boards:
            total.add(result.counts)
        return total

    @property
    def failed(self) -> list[BoardResult]:
        return [result for result in self.boards if result.error]


async def watched_boards(
    db: AsyncSession, kind: str | None = None, company_id: uuid.UUID | None = None
) -> list[Board]:
    """Boards of companies somebody watches, or of the one company asked for."""
    statement = select(Company).where(Company.feed_kind.in_(list(ADAPTERS)))
    if company_id is None:
        statement = statement.where(Company.id.in_(select(func.watched_company_ids())))
    else:
        statement = statement.where(Company.id == company_id)
    if kind is not None:
        statement = statement.where(Company.feed_kind == kind)
    companies = (await db.scalars(statement.order_by(Company.name))).all()
    return [
        Board(c.id, c.name, c.feed_kind, c.feed_token)
        for c in companies
        if c.feed_kind and c.feed_token
    ]


async def run_fetch(
    sessions: async_sessionmaker[AsyncSession],
    client: JsonGetter,
    *,
    kind: str | None = None,
    company_id: uuid.UUID | None = None,
    now: datetime | None = None,
    embedder: Embedder | None = None,
) -> Report:
    now = now or datetime.now(UTC)
    async with sessions() as db:
        boards = await watched_boards(db, kind, company_id)

    report = Report()
    for source_kind in ADAPTERS:
        mine = [board for board in boards if board.kind == source_kind]
        if not mine:
            continue
        # Why the source as a whole is failing, and when to try it again.
        outage: SourceError | None = None
        worked = False
        for board in mine:
            if isinstance(outage, SourceRateLimited):
                # It asked for quiet: the rest of its boards wait too.
                report.boards.append(BoardResult(board, error=outage.message))
                continue
            result, problem = await _fetch_board(sessions, client, board, now)
            report.boards.append(result)
            if result.error is None:
                worked = True
            elif problem is not None and not isinstance(problem, BoardNotFound):
                outage = problem
        results = [r for r in report.boards if r.board.kind == source_kind]
        read = sum(r.shown for r in results if r.error is None)
        errors = sum(r.error is not None for r in results)
        await _record_source(sessions, source_kind, outage, worked, now, read, errors)
    # A run for everything also checks the jobs that are on no board.
    if kind is None and company_id is None:
        await _check_added_jobs(sessions, now)
    # Last, and never able to fail the run: the jobs are already saved.
    if embedder is not None:
        indexed = await embed_jobs(sessions, embedder)
        report.embedded = None if indexed.unavailable else indexed.done
    return report


async def _check_added_jobs(sessions: async_sessionmaker[AsyncSession], now: datetime) -> None:
    """A trust check depends on today's date and on the rules, so jobs added by hand are
    checked again too. Each person's jobs are read signed in as that person."""
    async with sessions() as db:
        owners = (await db.scalars(select(func.job_adder_ids()))).all()
    for owner in owners:
        try:
            async with sessions.begin() as db:
                await set_current_user(db, owner)
                jobs = await repository.open_added_jobs(db, owner)
                await check_jobs(db, jobs, from_board=False, now=now)
        except Exception as error:
            log.error("added_jobs_check_failed", error_type=type(error).__name__)


async def _fetch_board(
    sessions: async_sessionmaker[AsyncSession], client: JsonGetter, board: Board, now: datetime
) -> tuple[BoardResult, SourceError | None]:
    result = BoardResult(board)
    problem: SourceError | None = None
    try:
        postings = await ADAPTERS[board.kind].fetch(client, board.token)
        result.listed = len(postings)
        drafts: list[JobDraft] = [
            draft
            for posting in postings
            if (draft := normalize(posting, board.company, now)) is not None
        ]
        result.shown = len(drafts)
        async with sessions.begin() as db:
            # Two runs at once must not save the same board together (E-21).
            locked = await db.scalar(
                text("SELECT pg_try_advisory_xact_lock(hashtextextended(:board, 0))"),
                {"board": str(board.company_id)},
            )
            if not locked:
                result.error = "This board is already being checked."
                return result, None
            source = (await db.scalars(select(Source.id).where(Source.kind == board.kind))).one()
            saved = await save_board(db, source, board.company_id, drafts, now)
            result.counts = saved.counts
            open_jobs = [
                job
                for job in await repository.shared_jobs(db, board.company_id)
                if job.closed_at is None
            ]
            await check_jobs(db, open_jobs, from_board=True, now=now)
            await _record_company(db, board.company_id, now, None, len(drafts))
    except SourceError as error:
        problem = error
        result.error = error.message
    except Exception as error:
        # A fault in one board is reported and the others carry on. Only its kind is
        # logged: a message could hold the posting's text.
        log.error("board_failed", kind=board.kind, error_type=type(error).__name__)
        problem = SourceError(UNEXPECTED)
        result.error = UNEXPECTED
    if result.error:
        async with sessions.begin() as db:
            await _record_company(db, board.company_id, now, result.error, None)
    return result, problem


async def _record_company(
    db: AsyncSession,
    company_id: uuid.UUID,
    now: datetime,
    error: str | None,
    open_jobs: int | None,
) -> None:
    company = await db.get(Company, company_id)
    if company is None:
        return
    company.feed_checked_at = now
    company.feed_error = error
    if open_jobs is not None:
        company.open_jobs = open_jobs


async def _record_source(
    sessions: async_sessionmaker[AsyncSession],
    kind: str,
    outage: SourceError | None,
    worked: bool,
    now: datetime,
    jobs_read: int,
    errors: int,
) -> None:
    """A source is "paused" when it fails and none of its boards could be read. One wrong
    board name is the company's problem, not the source's."""
    async with sessions.begin() as db:
        source = (await db.scalars(select(Source).where(Source.kind == kind))).one()
        source.last_run_at = now
        source.last_run_jobs = jobs_read
        source.last_run_errors = errors
        if worked:
            source.status = "ok"
            source.last_ok_at = now
            source.last_error = None
            source.next_retry_at = None
        elif outage is not None:
            wait = (
                timedelta(seconds=outage.retry_after_seconds)
                if isinstance(outage, SourceRateLimited)
                else RETRY_AFTER
            )
            source.status = "paused"
            source.last_error = outage.message
            source.next_retry_at = now + wait
