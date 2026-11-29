"""What is worth learning next, and what jobs like the owner's pay (FR-125, FR-126).

Counted from the owner's scored jobs and from postings that state pay. Code only.
"""

import uuid
from collections import Counter
from datetime import datetime
from statistics import quantiles

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import about
from app.core.time import IST
from app.history.models import Event
from app.jobs import listing
from app.jobs.models import Job
from app.matching.models import JobScore
from app.preferences.target import current_values
from app.progress import interviews
from app.progress.resources import resources_for
from app.progress.schemas import Learn, Market, PlanSkill, Skill
from app.tasks import service as tasks
from app.user_settings import safety

# Jobs that fit well enough for their gaps to matter (the "partial" band and up).
FITS = 50
SKILLS_SHOWN = 5
# Fewer postings with pay than this say nothing about a typical figure.
ENOUGH_PAY = 5
LAKH = 100_000


def key(skill: str) -> str:
    return f"learn:{' '.join(skill.casefold().split())}"


async def _missing(db: AsyncSession, user_id: uuid.UUID) -> tuple[int, list[tuple[str, int]]]:
    """How many scored jobs fit, and the skills they miss most often."""
    profile = await about.approved_profile(db, user_id)
    if profile is None:
        return 0, []
    rows = (
        await db.scalars(
            select(JobScore.missing_skills)
            .join(Job, Job.id == JobScore.job_id)
            .where(
                JobScore.user_id == user_id,
                JobScore.profile_version_id == profile.id,
                JobScore.score >= FITS,
                Job.closed_at.is_(None),
            )
        )
    ).all()
    counted: Counter[str] = Counter()
    names: dict[str, str] = {}
    for skills in rows:
        for skill in {" ".join(str(s).split()) for s in skills if str(s).strip()}:
            counted[skill.casefold()] += 1
            names.setdefault(skill.casefold(), skill)
    top = sorted(counted.items(), key=lambda pair: (-pair[1], pair[0]))[:SKILLS_SHOWN]
    return len(rows), [(names[name], count) for name, count in top]


async def market(db: AsyncSession, user_id: uuid.UUID) -> Market:
    """Pay in the open postings the owner can see whose title is one they are looking for."""
    wanted = await current_values(db, user_id)
    titles = [title.casefold() for title in wanted.titles]
    statement = listing.scope(
        listing.base(user_id), listing.Filters(), await safety.hidden_rules(db, user_id)
    )
    found = (await db.execute(statement.where(Job.closed_at.is_(None)))).all()
    pay = []
    matching = 0
    for row in found:
        job = listing.Row(*row).job
        if titles and not any(title in job.title.casefold() for title in titles):
            continue
        matching += 1
        amounts = [a for a in (job.salary_min_inr, job.salary_max_inr) if a]
        if amounts and job.salary_currency in (None, "INR"):
            pay.append(sum(amounts) // len(amounts))
    low = middle = high = None
    if len(pay) >= ENOUGH_PAY:
        low, middle, high = (round(value) for value in quantiles(pay, n=4, method="inclusive"))
    target = None
    if wanted.min_salary_lpa is not None:
        target = round(wanted.min_salary_lpa * LAKH)
    return Market(
        titles=wanted.titles,
        postings=matching,
        low=low,
        median=middle,
        high=high,
        target=target,
    )


async def learn(db: AsyncSession, user_id: uuid.UUID) -> Learn:
    matches, skills = await _missing(db, user_id)
    planned = await tasks.planned(db, user_id)
    logs = await interviews.logs(db, user_id)
    return Learn(
        matches=matches,
        skills=[
            Skill(
                name=name,
                jobs=count,
                percent=round(count * 100 / matches),
                planned=key(name) in planned,
                task_id=planned[key(name)].id if key(name) in planned else None,
                resources=resources_for(name),
            )
            for name, count in skills
        ],
        topics=logs.patterns,
        market=await market(db, user_id),
    )


async def plan_skill(
    db: AsyncSession, user_id: uuid.UUID, wanted: PlanSkill, now: datetime
) -> tuple[Event | None, uuid.UUID]:
    """Adds a skill to the learning plan, due at the end of this week."""
    today = now.astimezone(IST).date()
    return await tasks.plan(
        db,
        user_id,
        "learn",
        key(wanted.skill),
        f"Learn {wanted.skill}",
        today.fromordinal(today.toordinal() + 6 - today.weekday()),
        wanted.planned,
    )
