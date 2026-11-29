"""The small numbers beside the menu (FR-208, FR-210). Each says how much waits there, and
is counted by the same code as the screen it leads to."""

import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import board, words
from app.applications.values import Round
from app.brief import build
from app.brief import week as weeks
from app.core.time import IST
from app.documents import service as documents

# Interviews this near count on Prepare.
SOON = timedelta(days=7)


class Counts(BaseModel):
    # "Needs you" on Today.
    today: int
    # New jobs in today's brief.
    jobs: int
    follow_ups: int
    # Interviews in the coming week.
    prepare: int
    # Drafts that wait for review.
    studio: int
    # Top matches where someone is known and nobody was asked.
    network: int


async def counts(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> Counts:
    week = await weeks.week(db, user_id, now)
    coming = 0
    for card in week.cards:
        if card.stage != "interview":
            continue
        rounds = [Round.model_validate(each) for each in card.rounds]
        coming += any(
            each.status in board.LIVE and now <= words.starts_at(each) <= now + SOON
            for each in rounds
        )
    studio = await documents.documents(db, user_id)
    brief = await build.of_day(db, user_id, now.astimezone(IST).date())
    return Counts(
        today=len(week.needs),
        jobs=int((brief.stats or {}).get("new_jobs", 0)) if brief else 0,
        follow_ups=sum(need.kind == "follow_up" for need in week.needs),
        prepare=coming,
        studio=len(studio.waiting) + sum(item.status == "draft" for item in studio.documents),
        network=sum(
            all(p.asked_at is None for p in match.people) for match in week.network.matches
        ),
    )
