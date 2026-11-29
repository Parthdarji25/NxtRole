"""Interview preparation (FR-148 to FR-156): what is known about the company, the rounds,
questions, pay in similar postings, and a typed mock interview.

Everything not found says so. Text only: no audio is recorded (D-008).
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from statistics import quantiles

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents import checks, framework, research
from app.ai import about, prompts
from app.ai.gateway import Gateway
from app.ai.models import MOCK_FEEDBACK, PREDICT_QUESTIONS
from app.applications import board, words
from app.applications import service as pipeline
from app.applications.values import Round
from app.companies.models import Company
from app.core.errors import AppError
from app.core.time import IST
from app.db.session import set_current_user
from app.history.snapshot import not_found
from app.jobs import listing
from app.jobs.models import Job
from app.matching.quotes import in_posting, posting_words
from app.prepare.models import CompanyBrief, MockInterview, PreparePlan
from app.prepare.schemas import (
    Answered,
    Asked,
    CompanyView,
    Feedback,
    Interview,
    Interviews,
    Mock,
    Predicted,
    Prepare,
    Questions,
    RoundView,
    Salary,
    Source,
)
from app.progress.models import InterviewLog, InterviewQuestion
from app.user_settings import safety
from app.worker.run_models import AgentRun

QUESTIONS_IN_A_MOCK = 10
PREDICTED_KEPT = 8
DESCRIPTION_SENT = 4_000
ENOUGH_PAY = 3
# Common behavioural questions, asked in most interviews. Not about any company.
BEHAVIOURAL = (
    "Tell me about yourself and what you have been working on.",
    "Why do you want this role?",
    "Tell me about a hard problem you solved, and what you did.",
    "Describe a disagreement in a team and how it ended.",
    "Tell me about a mistake you made and what you changed after it.",
    "How do you decide what to do first when everything is urgent?",
)
# Words that say how senior a title is, not what the job is.
LEVEL_WORDS = frozenset(
    {"senior", "junior", "lead", "staff", "principal", "intern", "i", "ii", "iii", "sr", "jr", "-"}
)


async def upcoming(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> Interviews:
    cards = [c for c in await pipeline.shown(db, user_id) if c.stage == "interview"]
    places = await board.places(db, [card.job_id for card in cards])
    found = []
    for card in cards:
        place = places.get(card.job_id)
        if place is None:
            continue
        rounds = [Round.model_validate(each) for each in card.rounds]
        coming = [r for r in rounds if r.status in board.LIVE and words.starts_at(r) >= now]
        nearest = min(coming, key=words.starts_at) if coming else None
        found.append(
            Interview(
                application_id=card.id,
                company=place.company,
                role=place.title,
                round=words.ROUND_NAMES[nearest.kind] if nearest else "",
                number=rounds.index(nearest) + 1 if nearest else None,
                when=words.round_when(nearest) if nearest else "No round booked",
                starts_at=words.starts_at(nearest) if nearest else None,
            )
        )
    # Booked ones first, soonest first.
    found.sort(key=lambda i: (i.starts_at is None, i.starts_at or now, i.company))
    return Interviews(interviews=found)


async def company_view(
    db: AsyncSession, user_id: uuid.UUID, company_id: uuid.UUID, now: datetime
) -> CompanyView:
    company = await db.get(Company, company_id)
    if company is None:
        raise not_found()
    stored = await db.get(CompanyBrief, company_id)
    run = (
        await db.scalars(
            select(AgentRun)
            .where(
                AgentRun.user_id == user_id,
                AgentRun.kind == "research",
                AgentRun.input["company_id"].astext == str(company_id),
            )
            .order_by(AgentRun.created_at.desc())
            .limit(1)
        )
    ).first()
    status, problem = framework.shown(run, now) if run is not None else (None, None)
    running = status in ("queued", "running")
    cards = await pipeline.shown(db, user_id)
    places = await board.places(db, [card.job_id for card in cards])
    history = [
        f"{places[c.job_id].title}: {words.STAGE_NAMES[c.stage]}"
        + (f" ({words.REASON_NAMES[c.closed_reason]})" if c.closed_reason else "")
        for c in cards
        if c.job_id in places and places[c.job_id].company_id == company_id
    ]
    return CompanyView(
        company_id=company_id,
        company=company.name,
        brief=stored.brief if stored else None,
        sources=[Source.model_validate(s) for s in (stored.sources if stored else [])],
        made_at=stored.made_at if stored else None,
        stale=stored is not None and not research.fresh(stored, now),
        tool_calls=stored.tool_calls if stored else 0,
        run_status=status if running or stored is None else None,
        problem=problem if status != "done" else None,
        history=history,
    )


async def start_research(db: AsyncSession, user_id: uuid.UUID, company_id: uuid.UUID) -> uuid.UUID:
    """A research run, unless one is already waiting."""
    if await db.get(Company, company_id) is None:
        raise not_found()
    await framework.release_cut_off(db, user_id)
    waiting = (
        await db.scalars(
            select(AgentRun.id)
            .where(
                AgentRun.user_id == user_id,
                AgentRun.kind == "research",
                AgentRun.status == "queued",
                AgentRun.input["company_id"].astext == str(company_id),
            )
            .limit(1)
        )
    ).first()
    if waiting is not None:
        await framework.ask_again(db, user_id, waiting)
        return waiting
    run = await framework.create(db, user_id, "research", {"company_id": str(company_id)})
    return run.id


def significant(title: str) -> list[str]:
    return [
        word
        for word in title.casefold().replace(",", " ").split()
        if word not in LEVEL_WORDS and len(word) > 2
    ]


async def salary(db: AsyncSession, user_id: uuid.UUID, title: str) -> Salary:
    """Pay stated in postings whose titles share this title's words."""
    wanted = significant(title)
    statement = listing.scope(
        listing.base(user_id), listing.Filters(), await safety.hidden_rules(db, user_id)
    )
    pay = []
    for row in (await db.execute(statement)).all():
        job = listing.Row(*row).job
        if not wanted or not all(word in job.title.casefold() for word in wanted[:2]):
            continue
        amounts = [a for a in (job.salary_min_inr, job.salary_max_inr) if a]
        if amounts and job.salary_currency in (None, "INR"):
            pay.append(sum(amounts) // len(amounts))
    low = middle = high = None
    if len(pay) >= ENOUGH_PAY:
        low, middle, high = (round(v) for v in quantiles(pay, n=4, method="inclusive"))
    return Salary(count=len(pay), low=low, median=middle, high=high, words=wanted[:2])


async def asked_at(db: AsyncSession, user_id: uuid.UUID, company: str) -> list[Asked]:
    """The questions the owner logged from interviews at this company."""
    rows = (
        await db.execute(
            select(InterviewQuestion.question, InterviewLog.held_on, InterviewLog.company)
            .join(InterviewLog, InterviewLog.id == InterviewQuestion.log_id)
            .where(InterviewLog.user_id == user_id, InterviewLog.removed.is_(False))
            .order_by(InterviewLog.held_on.desc(), InterviewQuestion.position)
        )
    ).all()
    return [
        Asked(question=question, on=held_on)
        for question, held_on, at in rows
        if at.strip().casefold() == company.strip().casefold()
    ]


async def plan_of(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID
) -> PreparePlan | None:
    statement = select(PreparePlan).where(
        PreparePlan.user_id == user_id, PreparePlan.application_id == application_id
    )
    return (await db.scalars(statement)).one_or_none()


async def ensure_plan(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID
) -> PreparePlan:
    found = await plan_of(db, user_id, application_id)
    if found is None:
        found = PreparePlan(user_id=user_id, application_id=application_id, done=[], predicted=[])
        db.add(found)
        await db.flush()
    return found


async def prepare(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID, now: datetime
) -> Prepare:
    card = await pipeline.find(db, user_id, application_id)
    place = (await board.places(db, [card.job_id]))[card.job_id]
    plan = await plan_of(db, user_id, application_id)
    mock = (
        await db.scalars(
            select(MockInterview.id)
            .where(
                MockInterview.user_id == user_id,
                MockInterview.application_id == application_id,
            )
            .order_by(MockInterview.created_at.desc())
            .limit(1)
        )
    ).first()
    rounds = [Round.model_validate(each) for each in card.rounds]
    return Prepare(
        application_id=card.id,
        job_id=card.job_id,
        company=place.company,
        role=place.title,
        company_view=await company_view(db, user_id, place.company_id, now),
        rounds=[
            RoundView(
                number=number,
                name=words.ROUND_NAMES[each.kind],
                when=words.round_when(each),
                status=each.status,
                outcome=each.outcome,
            )
            for number, each in enumerate(rounds, 1)
        ],
        asked=await asked_at(db, user_id, place.company),
        predicted=[Predicted.model_validate(q) for q in (plan.predicted if plan else [])],
        behavioural=list(BEHAVIOURAL),
        salary=await salary(db, user_id, place.title),
        done=plan.done if plan else [],
        mock_id=mock,
    )


async def predict(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
) -> int:
    """Questions likely for this job, each with the words of the post behind it."""
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        card = await pipeline.find(db, user_id, application_id)
        job = await db.get(Job, card.job_id)
        assert job is not None  # noqa: S101  (a card has a job)
        profile = await about.approved_profile(db, user_id)
        identity = await about.identity_of(db, user_id, profile)
        facts = list(profile.facts if profile else [])
        posting = f"{job.title}\n\n{job.description_text[:DESCRIPTION_SENT]}"
    answer = await gateway.run(
        PREDICT_QUESTIONS,
        prompts.load("predict_questions", 1),
        {"facts": checks.facts_text(facts) or "None given.", "job": posting},
        Questions,
        identity=identity,
    )
    text = posting_words(posting)
    kept = [
        {
            "question": " ".join(q.question.split())[:300],
            "why": " ".join(q.why.split())[:200],
            "quote": " ".join(q.quote.split())[:300],
        }
        for q in answer.value.questions
        if q.question.strip() and in_posting(q.quote, text)
    ][:PREDICTED_KEPT]
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        plan = await ensure_plan(db, user_id, application_id)
        plan.predicted = kept
    return len(kept)


def mock_questions(first: str, asked: Sequence[str], predicted: Sequence[str]) -> list[str]:
    """Ten questions: the one to practise, those asked before, likely ones, common ones."""
    ordered = [first, *asked, *predicted, *BEHAVIOURAL]
    unique: dict[str, str] = {}
    for question in ordered:
        if question.strip():
            unique.setdefault(question.strip().casefold(), question.strip())
    return list(unique.values())[:QUESTIONS_IN_A_MOCK]


async def start_mock(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID, first: str
) -> uuid.UUID:
    shown = await prepare(db, user_id, application_id, datetime.now(UTC))
    questions = mock_questions(
        first, [a.question for a in shown.asked], [p.question for p in shown.predicted]
    )
    mock = MockInterview(
        user_id=user_id, application_id=application_id, questions=questions, answers=[]
    )
    db.add(mock)
    await db.flush()
    return mock.id


async def _mock(db: AsyncSession, user_id: uuid.UUID, mock_id: uuid.UUID) -> MockInterview:
    statement = select(MockInterview).where(
        MockInterview.user_id == user_id, MockInterview.id == mock_id
    )
    found = (await db.scalars(statement)).one_or_none()
    if found is None:
        raise not_found()
    return found


async def mock(db: AsyncSession, user_id: uuid.UUID, mock_id: uuid.UUID) -> Mock:
    found = await _mock(db, user_id, mock_id)
    card = await pipeline.find(db, user_id, found.application_id)
    place = (await board.places(db, [card.job_id]))[card.job_id]
    return Mock(
        id=found.id,
        application_id=found.application_id,
        company=place.company,
        questions=found.questions,
        answers=[Answered.model_validate(a) for a in found.answers],
        version=found.version,
    )


async def answer(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway,
    user_id: uuid.UUID,
    mock_id: uuid.UUID,
    index: int,
    text: str,
    version: int,
) -> None:
    """Saves the answer first, then asks for feedback, so that nothing typed is lost."""
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        found = await _mock(db, user_id, mock_id)
        if index >= len(found.questions):
            raise not_found()
        if found.version != version:
            raise AppError("conflict", "This mock interview changed. Reload and try again.", 409)
        others = [a for a in found.answers if a["index"] != index]
        found.answers = [*others, {"index": index, "answer": text, "feedback": None}]
        found.version += 1
        question = found.questions[index]
        profile = await about.approved_profile(db, user_id)
        identity = await about.identity_of(db, user_id, profile)
        facts = list(profile.facts if profile else [])
    reply = await gateway.run(
        MOCK_FEEDBACK,
        prompts.load("mock_feedback", 1),
        {"question": question, "answer": text, "facts": checks.facts_text(facts) or "None."},
        Feedback,
        identity=identity,
    )
    value = reply.value
    if reply.redaction is not None:
        value = Feedback.model_validate(reply.redaction.restore(value.model_dump()))
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        found = await _mock(db, user_id, mock_id)
        found.answers = [
            a | {"feedback": value.model_dump()}
            if a["index"] == index and a["answer"] == text
            else a
            for a in found.answers
        ]


def today(now: datetime) -> str:
    return now.astimezone(IST).date().isoformat()
