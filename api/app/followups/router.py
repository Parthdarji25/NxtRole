"""Follow-ups under /api/follow-ups. Nothing is ever sent from here."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request

from app.ai.factory import gateway_for
from app.applications import board
from app.applications import service as applications
from app.applications.models import Application
from app.applications.schemas import Changed
from app.core.deps import CurrentUser
from app.core.idempotency import IdempotencyKeyHeader
from app.core.once import once
from app.core.rate_limit import enforce_rate_limit
from app.core.time import IST
from app.followups import history, service
from app.followups.rules import Where
from app.followups.schemas import Counts, Draft, FollowUps, Row, Version
from app.history.models import Event

router = APIRouter(prefix="/api/follow-ups", tags=["follow-ups"])

DRAFTS_A_MINUTE = 10
# The order on screen: what needs the owner first.
ORDER = {"nudge_1": 0, "nudge_2": 0, "ghosted": 1, "waiting": 2, "sent": 2, "snoozed": 2}


@router.get("", response_model=FollowUps)
async def follow_ups(request: Request, current: CurrentUser) -> FollowUps:
    now = datetime.now(UTC)
    today = now.astimezone(IST).date()
    cards = await applications.shown(current.db, current.user.id)
    places = await board.places(current.db, [card.job_id for card in cards])
    times = history.by_company(
        cards, {job_id: place.company_id for job_id, place in places.items()}
    )
    open_ones: list[tuple[Application, Where]] = []
    for card in cards:
        where = service.state_of(card, today)
        if where is not None and card.job_id in places:
            open_ones.append((card, where))
    open_ones.sort(key=lambda pair: (ORDER[pair[1].step], -pair[1].day, str(pair[0].id)))
    rows = []
    for card, where in open_ones:
        place = places[card.job_id]
        draft = None
        if where.due:
            found = await service.draft_of(current.db, current.user.id, card.id, where.step)
            draft = Draft(subject=found.subject, body=found.body) if found else None
        assert card.applied_at is not None  # noqa: S101  (state_of needs it)
        rows.append(
            Row(
                application_id=card.id,
                version=card.version,
                company=place.company,
                role=place.title,
                applied_on=card.applied_at.astimezone(IST).date(),
                day=where.day,
                step=where.step,
                due=where.due,
                next_on=where.next_on,
                usual=history.words(times.get(place.company_id)),
                draft=draft,
            )
        )
    week_ago = now - timedelta(days=7)
    return FollowUps(
        counts=Counts(
            waiting=len(rows),
            due=sum(row.due for row in rows),
            ghosted=sum(row.step == "ghosted" for row in rows),
            replies_this_week=sum(
                card.replied_at is not None and card.replied_at > week_ago for card in cards
            ),
        ),
        rows=rows,
        can_draft=request.app.state.settings.groq_api_key is not None,
    )


@router.post("/{application_id}/draft", response_model=Draft)
async def draft(application_id: uuid.UUID, request: Request, current: CurrentUser) -> Draft:
    state = request.app.state
    await enforce_rate_limit(state.redis, f"drafts:{current.user.id}", DRAFTS_A_MINUTE, 60)
    gateway = gateway_for(state, current.user.id)
    return await service.write_draft(
        state.sessions, gateway, current.user.id, application_id, datetime.now(UTC)
    )


def _changed(event: Event | None, application_id: uuid.UUID) -> Changed:
    return Changed(event_id=event.id if event else None, application_id=application_id)


@router.post("/{application_id}/sent", response_model=Changed)
async def sent(
    application_id: uuid.UUID,
    body: Version,
    current: CurrentUser,
    key: IdempotencyKeyHeader = None,
) -> Changed:
    async def answer() -> Changed:
        event = await service.mark_sent(
            current.db, current.user.id, application_id, body.version, datetime.now(UTC)
        )
        return _changed(event, application_id)

    request = {"action": "sent", "application": str(application_id), "version": body.version}
    return await once(current, key, request, Changed, answer)


@router.post("/{application_id}/snooze", response_model=Changed)
async def snooze(application_id: uuid.UUID, body: Version, current: CurrentUser) -> Changed:
    event = await service.snooze(
        current.db, current.user.id, application_id, body.version, datetime.now(UTC)
    )
    return _changed(event, application_id)


@router.post("/{application_id}/replied", response_model=Changed)
async def replied(application_id: uuid.UUID, body: Version, current: CurrentUser) -> Changed:
    event = await applications.replied(current.db, current.user.id, application_id, body.version)
    return _changed(event, application_id)


@router.post("/{application_id}/close", response_model=Changed)
async def close(application_id: uuid.UUID, body: Version, current: CurrentUser) -> Changed:
    """Closes an application that never got an answer."""
    event = await applications.move(
        current.db, current.user.id, application_id, "closed", "ghosted", body.version
    )
    return _changed(event, application_id)
