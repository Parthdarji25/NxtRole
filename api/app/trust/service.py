"""Runs the trust rules on jobs and keeps the result with its evidence (FR-052 to FR-055)."""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.jobs.models import Job, JobContactKey
from app.sources.models import Source
from app.trust import rules
from app.trust.models import TrustCheck


def facts_of(job: Job, from_board: bool, from_alert: bool = False) -> rules.JobFacts:
    return rules.JobFacts(
        description=job.description_text,
        from_board=from_board,
        first_seen_at=job.first_seen_at,
        posted_at=job.posted_at,
        repost_count=job.repost_count,
        salary_min_inr=job.salary_min_inr,
        salary_max_inr=job.salary_max_inr,
        experience_min=job.experience_min,
        from_alert=from_alert,
    )


def level_with_ai(signals: list[dict[str, Any]], ai_signal: dict[str, Any] | None) -> rules.Level:
    """The AI's one opinion can ask for a closer look. It can never make a job Risky."""
    statuses = [signal["status"] for signal in signals]
    if ai_signal and not ai_signal["specific"]:
        statuses.append("warn")
    return rules.level_of(statuses)


async def check_jobs(
    db: AsyncSession, jobs: Sequence[Job], *, from_board: bool, now: datetime
) -> None:
    """Some rules depend on today's date, so every listed job is checked on every run."""
    if not jobs:
        return
    ids = [job.id for job in jobs]
    existing = {
        check.job_id: check
        for check in await db.scalars(
            select(TrustCheck).where(
                TrustCheck.job_id.in_(ids), TrustCheck.rules_version == rules.RULES_VERSION
            )
        )
    }
    keys: dict[Any, set[tuple[str, str]]] = {}
    for key in await db.scalars(select(JobContactKey).where(JobContactKey.job_id.in_(ids))):
        keys.setdefault(key.job_id, set()).add((key.kind, key.value_hash))

    alerts = await db.scalar(select(Source.id).where(Source.kind == "email_alert"))
    for job in jobs:
        facts = facts_of(job, from_board, from_alert=job.source_id == alerts)
        signals = [asdict(signal) for signal in rules.check(facts, now)]
        check = existing.get(job.id)
        if check is None:
            check = TrustCheck(job_id=job.id, rules_version=rules.RULES_VERSION)
            db.add(check)
        # The AI's answer is about the words, so it stays only while they are unchanged.
        if check.ai_signal and check.ai_signal.get("content_hash") != job.content_hash:
            check.ai_signal = None
        check.signals = signals
        check.level = level_with_ai(signals, check.ai_signal)
        check.checked_at = now

        found = rules.contact_keys(job.description_text)
        if found != keys.get(job.id, set()):
            await db.execute(delete(JobContactKey).where(JobContactKey.job_id == job.id))
            db.add_all(
                JobContactKey(job_id=job.id, kind=kind, value_hash=value) for kind, value in found
            )
    await db.flush()
