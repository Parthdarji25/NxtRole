"""A referral message, written without knowing who it is for (FR-174, FR-177).

The AI sees the owner's facts (identity removed), the job and the word "{name}". The code
puts the person's name in afterwards, so no contact ever reaches an AI.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents import checks
from app.ai import about, prompts
from app.ai.gateway import Gateway
from app.ai.models import REFERRAL
from app.companies.models import Company
from app.core.errors import AppError
from app.db.session import set_current_user
from app.history.snapshot import not_found
from app.jobs.models import Job
from app.network import service
from app.network.schemas import ReferralAnswer

PROMPT = ("referral", 1)
DESCRIPTION_SENT = 2_000
MESSAGE_LIMIT = 900


async def write(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway,
    user_id: uuid.UUID,
    contact_id: uuid.UUID,
    job_id: uuid.UUID,
    tone: str,
) -> None:
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        contact = await service.one(db, user_id, contact_id)
        job = await db.get(Job, job_id)
        if job is None:
            raise not_found()
        company = await db.get(Company, job.company_id)
        assert company is not None  # noqa: S101  (every job has a company)
        if not service.at_company([contact], company.name):
            raise AppError("other_company", "This person is not at that company.", 422)
        profile = await about.approved_profile(db, user_id)
        if profile is None:
            raise AppError("profile_not_approved", "Approve your profile first.", 409)
        identity = await about.identity_of(db, user_id, profile)
        facts = [dict(fact) for fact in profile.facts if fact.get("kind") != "location"]
        about_job = f"{job.title} at {company.name}\n\n{job.description_text[:DESCRIPTION_SENT]}"
    answer = await gateway.run(
        REFERRAL,
        prompts.load(*PROMPT),
        {"facts": checks.facts_text(facts) or "None given.", "job": about_job, "tone": tone},
        ReferralAnswer,
        identity=identity,
    )
    value = answer.value
    if answer.redaction is not None:
        value = ReferralAnswer.model_validate(answer.redaction.restore(value.model_dump()))
    message = value.message.strip()[:MESSAGE_LIMIT]
    known = [checks.fact_line(fact) for fact in facts]
    # "{name}" and blanks are not claims.
    found = checks.problems(message.replace(service.NAME, " "), [*known, about_job])
    if not message or found:
        raise AppError(
            "claims_unchecked",
            "The message said something your facts do not. Nothing was saved; try again.",
            502,
        )
    if service.NAME not in message:
        message = f"Hi {service.NAME},\n\n{message}"
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        contact = await service.one(db, user_id, contact_id)
        contact.draft, contact.draft_job_id = message, job_id
