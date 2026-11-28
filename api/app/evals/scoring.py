"""Tests the scoring against the owner's own labels (FR-069).

A score of 70 or more counts as "good fit". Labels used as examples for the AI are left out,
so the test cannot mark its own homework (D-060). With 20 or more compared labels it passes
at 85% agreement.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import prompts
from app.ai.gateway import Gateway
from app.db.session import set_current_user
from app.matching import scores
from app.matching.embed import Embedder
from app.matching.models import EvalLabel, EvalRun
from app.matching.score import PROMPT, example_labels, score_jobs

KIND = "scoring"
GOOD_FIT = 70
LABELS_NEEDED = 20
PASSING = 0.85


@dataclass(frozen=True)
class Outcome:
    labels: int
    examples: int
    compared: int
    agreed: int
    # None while there are too few compared labels to say.
    passed: bool | None
    stopped: str | None = None

    @property
    def agreement(self) -> float | None:
        return self.agreed / self.compared if self.compared else None


def judge(pairs: list[tuple[str, int]]) -> tuple[int, int, bool | None]:
    """Each pair is a label and a score. Returns compared, agreed and passed."""
    agreed = sum((score >= GOOD_FIT) == (label == "good") for label, score in pairs)
    compared = len(pairs)
    passed = agreed / compared >= PASSING if compared >= LABELS_NEEDED else None
    return compared, agreed, passed


def describe(outcome: Outcome) -> list[str]:
    lines = [
        f"Labels: {outcome.labels} ({outcome.examples} used as examples and not counted).",
    ]
    if outcome.compared:
        lines.append(
            f"Agreement: {outcome.agreed} of {outcome.compared} "
            f"({round(100 * outcome.agreed / outcome.compared)}%)."
        )
    if outcome.passed is None:
        lines.append(
            f"Not enough yet to pass or fail: {max(0, LABELS_NEEDED - outcome.compared)} more "
            "scored labels are needed."
        )
    else:
        lines.append(
            "Passed." if outcome.passed else f"Failed: under {round(PASSING * 100)}% agreement."
        )
    if outcome.stopped:
        lines.append(outcome.stopped)
    return lines


async def _labels(db: AsyncSession, user_id: uuid.UUID) -> list[EvalLabel]:
    statement = select(EvalLabel).where(EvalLabel.user_id == user_id).order_by(EvalLabel.created_at)
    return list((await db.scalars(statement)).all())


async def _current_scores(
    db: AsyncSession, user_id: uuid.UUID, jobs: list[uuid.UUID], prompt: str
) -> dict[uuid.UUID, int]:
    found = {}
    for job_id in jobs:
        row = await scores.latest_row(db, user_id, job_id)
        if row is not None and row.score is not None and row.prompt_version == prompt:
            found[job_id] = row.score
    return found


async def run_scoring_eval(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway,
    embedder: Embedder,
    user_id: uuid.UUID,
) -> Outcome:
    prompt = prompts.load(*PROMPT).name
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        labels = await _labels(db, user_id)
        examples = {item.job_id for item in await example_labels(db, user_id)}
        counted = [item for item in labels if item.job_id not in examples]
        known = await _current_scores(db, user_id, [i.job_id for i in counted], prompt)
    missing = [item.job_id for item in counted if item.job_id not in known]
    stopped = None
    if missing:
        result = await score_jobs(
            sessions, gateway, embedder, user_id, limit=len(missing), only=missing
        )
        stopped = result.stopped
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        known = await _current_scores(db, user_id, [i.job_id for i in counted], prompt)
        compared, agreed, passed = judge(
            [(item.label, known[item.job_id]) for item in counted if item.job_id in known]
        )
        db.add(
            EvalRun(
                user_id=user_id,
                kind=KIND,
                compared=compared,
                agreed=agreed,
                passed=passed,
                prompt_version=prompt,
            )
        )
    return Outcome(len(labels), len(examples), compared, agreed, passed, stopped)
