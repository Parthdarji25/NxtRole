"""Today's brief under /api/brief (FR-076 to FR-087)."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from app.applications.models import Application
from app.brief import build, counts
from app.brief import week as weeks
from app.brief.models import Brief
from app.companies.models import CompanyWatch
from app.core.deps import CurrentUser, SignedInUser
from app.history import service as history
from app.history.snapshot import not_found
from app.jobs import listing, service
from app.jobs.models import Job
from app.jobs.schemas import JobItem
from app.jobs.state import SkipReason
from app.matching import scores
from app.profile import repository as profiles
from app.user_settings import safety

router = APIRouter(prefix="/api/brief", tags=["brief"])
counts_router = APIRouter(tags=["brief"])

CHANGE = "brief_dismissal"
# "Fresh": posted or first seen this recently.
FRESH_MINUTES = 60


class Match(JobItem):
    # The first checked reason, if any.
    reason: str | None
    reason_kind: str | None
    applied: bool


class Stats(BaseModel):
    new_jobs: int = 0
    strong: int = 0
    hidden_by_safety: int = 0
    hidden_by_rules: int = 0
    scores_waiting: int = 0


class Today(BaseModel):
    # None until a brief has been made.
    day: date | None
    made_at: datetime | None
    # Made for an earlier day.
    stale: bool
    matches: list[Match]
    dismissed: int
    stats: Stats
    # What waits for the owner: offers, follow-ups and suggestions.
    needs_you: int
    needs: list[weeks.Need]
    # Monday to Sunday, with the interviews, deadlines and tasks on each day.
    week: list[weeks.Day]
    next_week: str
    next_interview: weeks.NextInterview | None
    has_profile: bool
    watches: int
    # New strong jobs of the last hour.
    fresh: list[Match]


class Dismiss(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: uuid.UUID
    reason: SkipReason | None = None


class Dismissed(BaseModel):
    event_id: uuid.UUID | None


async def _matches(current: SignedInUser, rows: list[listing.Row]) -> list[Match]:
    if not rows:
        return []
    db, user_id = current.db, current.user.id
    ids = [row.job.id for row in rows]
    applied = set(
        (await db.scalars(build.sent_to(user_id).where(Application.job_id.in_(ids)))).all()
    )
    sources = await listing.source_names(db, ids)
    found = []
    for row in rows:
        latest = await scores.latest_row(db, user_id, row.job.id)
        reason: dict[str, Any] = latest.reasons[0] if latest and latest.reasons else {}
        item = service.item_of(row, sources.get(row.job.id, []), user_id)
        found.append(
            Match(
                **item,
                reason=reason.get("point"),
                reason_kind=reason.get("kind"),
                applied=row.job.id in applied,
            )
        )
    return found


async def _rows(current: SignedInUser, ids: list[uuid.UUID]) -> list[listing.Row]:
    """The jobs of the brief as they are now: closed, hidden or applied ones drop out."""
    if not ids:
        return []
    db, user_id = current.db, current.user.id
    hidden = await safety.hidden_rules(db, user_id)
    statement = listing.scope(listing.base(user_id), listing.Filters(), hidden).where(
        Job.id.in_(ids), Job.id.not_in(build.sent_to(user_id))
    )
    found = {
        row.job.id: row
        for row in (listing.Row(*values) for values in (await db.execute(statement)).all())
    }
    return [found[job_id] for job_id in ids if job_id in found]


async def _shown(current: SignedInUser, made: Brief | None) -> Today:
    db, user_id = current.db, current.user.id
    now = datetime.now(UTC)
    plan = await weeks.week(db, user_id, now)
    watches = await db.scalar(select(func.count()).where(CompanyWatch.user_id == user_id))
    matches: list[Match] = []
    dismissed = 0
    if made is not None:
        away = {uuid.UUID(entry["job_id"]) for entry in made.dismissed}
        dismissed = len(away)
        ids = [uuid.UUID(entry["job_id"]) for entry in made.items]
        matches = await _matches(
            current, await _rows(current, [job_id for job_id in ids if job_id not in away])
        )
    fresh_rows = [
        row
        for row in await build.matches(db, user_id, now)
        if (now - row.job.first_seen_at).total_seconds() <= FRESH_MINUTES * 60
    ]
    return Today(
        day=made.day if made else None,
        made_at=made.made_at if made else None,
        stale=bool(made and made.day < build.today(now)),
        matches=matches,
        dismissed=dismissed,
        stats=Stats.model_validate(made.stats) if made else Stats(),
        needs_you=len(plan.needs),
        needs=plan.needs,
        week=plan.days,
        next_week=plan.next_week,
        next_interview=plan.next_interview,
        has_profile=await profiles.approved(db, user_id) is not None,
        watches=int(watches or 0),
        fresh=await _matches(current, fresh_rows),
    )


@router.get("/today", response_model=Today)
async def today(current: CurrentUser) -> Today:
    """Today's brief, or else the newest earlier one, marked stale."""
    return await _shown(current, await build.latest(current.db, current.user.id))


@router.get("/{day}", response_model=Today)
async def earlier(day: date, current: CurrentUser) -> Today:
    made = await build.of_day(current.db, current.user.id, day)
    if made is None:
        raise not_found()
    return await _shown(current, made)


@router.post("/today/dismiss", response_model=Dismissed)
async def dismiss(body: Dismiss, current: CurrentUser) -> Dismissed:
    """ "Not today": the job leaves today's brief. It can be undone (FR-081)."""
    db, user_id = current.db, current.user.id
    made = await build.latest(db, user_id)
    if made is None or str(body.job_id) not in {entry["job_id"] for entry in made.items}:
        raise not_found()
    others = [entry for entry in made.dismissed if entry["job_id"] != str(body.job_id)]
    wanted = [*others, {"job_id": str(body.job_id), "reason": body.reason}]
    event = await history.apply_change(
        db, user_id, CHANGE, made.id, {"dismissed": wanted}, expected_version=None
    )
    return Dismissed(event_id=event.id if event else None)


@counts_router.get("/api/counts", response_model=counts.Counts)
async def menu_counts(current: CurrentUser) -> counts.Counts:
    return await counts.counts(current.db, current.user.id, datetime.now(UTC))
