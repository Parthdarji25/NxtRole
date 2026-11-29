"""The interview log (FR-124, FR-127).

The owner writes down an interview. The AI drafts a better answer for each question; each
draft is a suggestion that changes nothing until the owner keeps it (golden rule 2).
"""

import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import about, prompts
from app.ai.gateway import Gateway
from app.ai.models import INTERVIEW_ANSWERS
from app.core.errors import AppError
from app.core.time import IST
from app.db.session import set_current_user
from app.history import service as history
from app.history.models import Proposal
from app.history.snapshot import not_found
from app.progress.models import InterviewLog, InterviewQuestion
from app.progress.resources import resources_for
from app.progress.schemas import (
    AnswersIn,
    Drafted,
    LogOut,
    Logs,
    NewLog,
    QuestionOut,
    Suggestion,
    Weak,
)
from app.progress.targets import log_row

PROMPT = ("interview_answers", 1)
ANSWER_KIND = "interview_answer"
CREATED_BY = "agent:interview_log"
SKILLS_SENT = 20
BETTER_LIMIT = 1_200
SHORT_LIMIT = 200
PATTERNS = 3


async def add(
    db: AsyncSession, user_id: uuid.UUID, wanted: NewLog, now: datetime
) -> tuple[uuid.UUID, uuid.UUID | None]:
    if wanted.held_on > now.astimezone(IST).date():
        raise AppError("validation_error", "The interview date cannot be in the future.", 422)
    log_id = uuid.uuid4()
    values = {"exists": True, **wanted.model_dump(mode="json", exclude={"questions"})}
    event = await history.apply_change(
        db, user_id, "interview_log", log_id, values, expected_version=None
    )
    for position, text in enumerate(wanted.questions):
        db.add(InterviewQuestion(user_id=user_id, log_id=log_id, position=position, question=text))
    await db.flush()
    return log_id, event.id if event else None


async def log(db: AsyncSession, user_id: uuid.UUID, log_id: uuid.UUID) -> InterviewLog:
    found = await log_row(db, user_id, log_id)
    if found is None or found.removed:
        raise not_found()
    return found


async def questions_of(
    db: AsyncSession, user_id: uuid.UUID, log_ids: Sequence[uuid.UUID]
) -> Sequence[InterviewQuestion]:
    statement = (
        select(InterviewQuestion)
        .where(InterviewQuestion.user_id == user_id, InterviewQuestion.log_id.in_(list(log_ids)))
        .order_by(InterviewQuestion.position, InterviewQuestion.id)
    )
    return (await db.scalars(statement)).all()


async def _pending(
    db: AsyncSession, user_id: uuid.UUID, question_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Proposal]:
    statement = (
        select(Proposal)
        .where(
            Proposal.user_id == user_id,
            Proposal.kind == ANSWER_KIND,
            Proposal.status == "pending",
            Proposal.target_id.in_(list(question_ids)),
        )
        .order_by(Proposal.created_at)
    )
    return {
        proposal.target_id: proposal
        for proposal in (await db.scalars(statement)).all()
        if proposal.target_id is not None
    }


def patterns(questions: Sequence[InterviewQuestion], topics: dict[uuid.UUID, str]) -> list[Weak]:
    """The topics that still need work, most often first."""
    counted: Counter[str] = Counter()
    names: dict[str, str] = {}
    for each in questions:
        topic = each.topic or topics.get(each.id, "")
        if topic and not each.improved:
            counted[topic.casefold()] += 1
            names.setdefault(topic.casefold(), topic)
    return [
        Weak(
            topic=names[key],
            why=f"Asked {count} {'time' if count == 1 else 'times'}; still to improve.",
        )
        for key, count in sorted(counted.items(), key=lambda pair: (-pair[1], pair[0]))[:PATTERNS]
    ]


async def logs(db: AsyncSession, user_id: uuid.UUID) -> Logs:
    found = (
        await db.scalars(
            select(InterviewLog)
            .where(InterviewLog.user_id == user_id, InterviewLog.removed.is_(False))
            .order_by(InterviewLog.held_on.desc(), InterviewLog.created_at.desc())
        )
    ).all()
    questions = await questions_of(db, user_id, [each.id for each in found])
    pending = await _pending(db, user_id, [each.id for each in questions])
    topics = {key: str(value.payload.get("topic", "")) for key, value in pending.items()}

    def question(each: InterviewQuestion) -> QuestionOut:
        proposal = pending.get(each.id)
        suggestion = None
        if proposal is not None and not each.better:
            suggestion = Suggestion(proposal_id=proposal.id, **proposal.payload)
        topic = each.topic or topics.get(each.id, "")
        return QuestionOut(
            id=each.id,
            version=each.version,
            text=each.question,
            answer=each.answer,
            better=each.better,
            improve=each.improve,
            topic=topic,
            improved=each.improved,
            suggestion=suggestion,
            resources=resources_for(f"{topic} {each.question}"),
        )

    return Logs(
        logs=[
            LogOut(
                id=entry.id,
                version=entry.version,
                company=entry.company,
                role=entry.role,
                held_on=entry.held_on,
                round=entry.round,
                outcome=entry.outcome,
                feedback=entry.feedback,
                created_at=entry.created_at,
                questions=[question(each) for each in questions if each.log_id == entry.id],
            )
            for entry in found
        ],
        companies=len({entry.company.casefold() for entry in found}),
        questions=len(questions),
        patterns=patterns(questions, topics),
    )


async def draft_answers(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway,
    user_id: uuid.UUID,
    log_id: uuid.UUID,
) -> Drafted:
    """Suggests an answer for every question that has none yet. Nothing on the log changes."""
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        entry = await log(db, user_id, log_id)
        questions = await questions_of(db, user_id, [log_id])
        pending = await _pending(db, user_id, [each.id for each in questions])
        wanted = [each for each in questions if not each.better and each.id not in pending]
        if not wanted:
            return Drafted(drafts=0, problem=None)
        profile = await about.approved_profile(db, user_id)
        identity = await about.identity_of(db, user_id, profile)
        skills = [
            str(fact.get("value", ""))
            for fact in (profile.facts if profile else [])
            if fact.get("kind") == "skill"
        ][:SKILLS_SENT]
        data = {
            "role": f"{entry.role or 'Not given'} ({entry.round or 'round not given'})",
            "skills": ", ".join(skills) or "Not given",
            "questions": "\n".join(
                f"{number}. {each.question}" for number, each in enumerate(wanted, 1)
            ),
        }

    try:
        answer = await gateway.run(
            INTERVIEW_ANSWERS, prompts.load(*PROMPT), data, AnswersIn, identity=identity
        )
    except AppError as error:
        return Drafted(drafts=0, problem=error.message)
    redaction = answer.redaction

    def clean(text: str, limit: int) -> str:
        restored = redaction.restore(text) if redaction else text
        return " ".join(str(restored).split())[:limit]

    made = 0
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        seen: set[int] = set()
        for each in answer.value.answers:
            if not 1 <= each.number <= len(wanted) or each.number in seen:
                continue
            payload = {
                "better": clean(each.better, BETTER_LIMIT),
                "improve": clean(each.improve, SHORT_LIMIT),
                "topic": clean(each.topic, SHORT_LIMIT),
            }
            # An answer with a link in it holds an invented address.
            if not payload["better"] or "http" in payload["better"].casefold():
                continue
            seen.add(each.number)
            await history.propose(
                db,
                user_id,
                ANSWER_KIND,
                wanted[each.number - 1].id,
                payload,
                created_by=CREATED_BY,
            )
            made += 1
    return Drafted(drafts=made, problem=None)


async def question_log(
    db: AsyncSession, user_id: uuid.UUID, question_id: uuid.UUID
) -> InterviewQuestion:
    found = await db.get(InterviewQuestion, question_id)
    if found is None or found.user_id != user_id:
        raise not_found()
    await log(db, user_id, found.log_id)
    return found
