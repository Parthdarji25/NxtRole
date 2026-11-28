"""The one trust signal AI gives: does the posting describe a real, particular job?
(FR-054, D-056)

Only for open jobs that are not Risky and have a full description, newest first, a limited
number a run so the free allowance lasts. Email addresses and phone numbers are removed
before anything is sent.
"""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import prompts
from app.ai.gateway import Gateway
from app.ai.models import TRUST_DESCRIPTION
from app.ai.privacy import EMAIL, PHONE
from app.core.errors import AppError
from app.jobs.models import Job
from app.trust import rules
from app.trust.models import TrustCheck
from app.trust.service import level_with_ai

JOBS_PER_RUN = 50
# Shorter than this is not a full description, so there is nothing fair to judge.
FULL_DESCRIPTION = 300
# Enough to judge from, and kind to the free allowance.
SENT_CHARACTERS = 4_000
REASON_LIMIT = 200
# Problems with the provider, not with one job: no point in asking for the next one.
STOP_CODES = frozenset(
    {"ai_limits_reached", "ai_unavailable", "ai_not_set_up", "privacy_not_confirmed"}
)


class Specificity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    specific: bool
    reason: str


@dataclass
class Judged:
    judged: int = 0
    # Jobs that still wait for the check.
    waiting: int = 0
    # Why it stopped early, in words to show.
    stopped: str | None = None


def without_contacts(text: str) -> str:
    return PHONE.sub("[phone]", EMAIL.sub("[email]", text))


async def _waiting(db: AsyncSession) -> list[tuple[Job, TrustCheck]]:
    statement = (
        select(Job, TrustCheck)
        .join(TrustCheck, TrustCheck.job_id == Job.id)
        .where(
            Job.closed_at.is_(None),
            TrustCheck.rules_version == rules.RULES_VERSION,
            TrustCheck.level != "risky",
            or_(
                TrustCheck.ai_signal.is_(None),
                TrustCheck.ai_signal["content_hash"].astext != Job.content_hash,
            ),
        )
        .order_by(Job.first_seen_at.desc(), Job.posted_at.desc().nulls_last(), Job.id)
    )
    rows = (await db.execute(statement)).all()
    return [(job, check) for job, check in rows if len(job.description_text) >= FULL_DESCRIPTION]


async def judge_descriptions(
    sessions: async_sessionmaker[AsyncSession], gateway: Gateway, limit: int = JOBS_PER_RUN
) -> Judged:
    async with sessions() as db:
        waiting = await _waiting(db)
    result = Judged(waiting=len(waiting))
    prompt = prompts.load("trust_description", 1)
    for job, check in waiting[:limit]:
        text = without_contacts(job.description_text)[:SENT_CHARACTERS]
        try:
            answer = await gateway.run(
                TRUST_DESCRIPTION, prompt, {"posting": f"{job.title}\n\n{text}"}, Specificity
            )
        except AppError as error:
            if error.code in STOP_CODES:
                result.stopped = error.message
                break
            # An unusable answer for this one job: it waits for another run.
            continue
        async with sessions.begin() as db:
            saved = await db.get(TrustCheck, check.id)
            current = await db.get(Job, job.id)
            if saved is None or current is None or current.content_hash != job.content_hash:
                continue
            saved.ai_signal = {
                "specific": answer.value.specific,
                "reason": " ".join(answer.value.reason.split())[:REASON_LIMIT],
                "content_hash": job.content_hash,
                "model": answer.model,
                "prompt": answer.prompt,
            }
            saved.level = level_with_ai(saved.signals, saved.ai_signal)
        result.judged += 1
        result.waiting -= 1
    return result
