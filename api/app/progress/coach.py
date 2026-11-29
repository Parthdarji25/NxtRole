"""The weekly coach and the progress overview (FR-121 to FR-123).

Every number and every headline is made by code. The AI may reword the summary and the one
change for next week, and its words are used only when they hold no number that code did not
count.
"""

import hashlib
import json
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import about, prompts
from app.ai.gateway import Gateway
from app.ai.models import COACH_WORDS
from app.applications import service as applications
from app.applications.board import places
from app.core.errors import AppError
from app.core.time import IST
from app.db.session import set_current_user
from app.followups import history as reply_history
from app.followups.service import state_of
from app.progress import stats
from app.progress.models import CoachAdvice
from app.progress.schemas import (
    Coach,
    CoachSection,
    CoachWords,
    Cold,
    Finding,
    FunnelOut,
    GroupOut,
    Overview,
    SuggestedRule,
    WeekNumbers,
)
from app.rules import kinds
from app.rules.models import Rule
from app.tasks import service as tasks

PROMPT = ("coach_words", 1)
WORDS_LIMIT = 300
NUMBER = re.compile(r"\d+(?:\.\d+)?")
# Quiet for this long is "going cold" when there is no history with the company.
COLD_AFTER = 14
COLD_SHOWN = 5


def week_of(today: date) -> tuple[date, date]:
    """Monday to Sunday."""
    first = today - timedelta(days=today.weekday())
    return first, first + timedelta(days=6)


def task_key(week_start: date) -> str:
    return f"coach:{week_start.isoformat()}"


def out(groups: Sequence[stats.Group]) -> list[GroupOut]:
    return [
        GroupOut(label=g.label, replied=g.replied, total=g.total, percent=g.percent) for g in groups
    ]


def headline(sent: Sequence[stats.Sent]) -> str:
    total = stats.funnel(sent)
    if not sent:
        return "No applications yet."
    if len(sent) < stats.ENOUGH:
        return f"{len(sent)} sent so far: too few to see a pattern."
    if total.replied == 0:
        return f"No replies yet from {total.applied} applications."
    fast = stats.by_speed(sent)[0]
    if fast.percent is not None and stats.best_and_worst(stats.by_speed(sent)):
        return f"Fast applications got {fast.replied} of your {total.replied} replies."
    return f"{total.replied} of your {total.applied} applications got a reply."


@dataclass(frozen=True)
class Advice:
    summary: str
    change: str
    why: str


def advice(sent: Sequence[stats.Sent]) -> Advice:
    """The plain advice, from the numbers alone."""
    if not sent:
        return Advice(
            "The coach needs applications to learn from.",
            "Send your first application from Today.",
            "Your own results are the only thing the coach counts.",
        )
    if len(sent) < stats.ENOUGH:
        left = stats.ENOUGH - len(sent)
        return Advice(
            f"A group needs {stats.ENOUGH} applications before its reply rate means much.",
            f"Send {left} more {'application' if left == 1 else 'applications'} this week.",
            "More applications turn guesses into patterns.",
        )
    speed = stats.best_and_worst(stats.by_speed(sent))
    if speed is not None and speed[0].label == "Within 24 hours":
        best, worst = speed
        return Advice(
            f"Applying within 24 hours got {best.percent}% replies, against "
            f"{worst.percent}% later.",
            "Apply to new strong matches the day they appear.",
            "Keep fresh-job alerts on so you hear early.",
        )
    source = stats.best_and_worst(stats.by_source(sent))
    if source is not None:
        best, worst = source
        return Advice(
            f"{best.label} got {best.percent}% replies, against {worst.percent}% from "
            f"{worst.label}.",
            f"Look at {best.label} first this week.",
            f"It has answered you most: {best.replied} of {best.total}.",
        )
    return Advice(
        "No group stands out yet.",
        "Follow up every application that is due.",
        "A short note is the cheapest way to get an answer.",
    )


def numbers(sent: Sequence[stats.Sent]) -> str:
    """The counts, as the AI is told them: nothing else about the applications."""
    total = stats.funnel(sent)
    lines = [
        f"Applications: {total.applied}",
        f"Replies: {total.replied}",
        f"Interviews: {total.interviews}",
        f"Offers: {total.offers}",
    ]
    for title, groups in (
        ("By speed", stats.by_speed(sent)),
        ("By source", stats.by_source(sent)),
        ("By profile version", stats.by_profile(sent)),
        ("By referral", stats.by_referral(sent)),
        ("By pack", stats.by_pack(sent)),
    ):
        for group in groups:
            rate = f"{group.percent}% replied" if group.percent is not None else "too few"
            lines.append(f"{title} - {group.label}: {group.replied} of {group.total}, {rate}")
    return "\n".join(lines)


def only_known_numbers(text: str, source: str) -> bool:
    return set(NUMBER.findall(text)) <= set(NUMBER.findall(source))


def _hash(text: str) -> str:
    return hashlib.sha256(json.dumps(text).encode()).hexdigest()


async def _stored(db: AsyncSession, user_id: uuid.UUID, week: date) -> CoachAdvice | None:
    statement = select(CoachAdvice).where(CoachAdvice.user_id == user_id, CoachAdvice.week == week)
    return (await db.scalars(statement)).one_or_none()


async def word(
    sessions: async_sessionmaker[AsyncSession],
    gateway: Gateway,
    user_id: uuid.UUID,
    now: datetime,
) -> bool:
    """Asks the AI to word this week's numbers, once for the same numbers. False when there
    is nothing to word or the words could not be used."""
    week, _ = week_of(now.astimezone(IST).date())
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        sent = await stats.sent_applications(db, user_id)
        if len(sent) < stats.ENOUGH:
            return False
        facts = numbers(sent)
        plain = advice(sent)
        known = await _stored(db, user_id, week)
        if known is not None and known.numbers_hash == _hash(facts):
            return False
        identity = await about.identity_of(db, user_id, await about.approved_profile(db, user_id))

    data = {"numbers": facts, "advice": f"{plain.summary}\n{plain.change}"}
    answer = await gateway.run(
        COACH_WORDS, prompts.load(*PROMPT), data, CoachWords, identity=identity
    )
    summary = " ".join(answer.value.summary.split())[:WORDS_LIMIT]
    change = " ".join(answer.value.change.split())[:WORDS_LIMIT]
    if not summary or not change or not only_known_numbers(f"{summary} {change}", facts + "\n24"):
        return False

    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        found = await _stored(db, user_id, week)
        if found is None:
            found = CoachAdvice(user_id=user_id, week=week, numbers_hash="")
            db.add(found)
        found.numbers_hash = _hash(facts)
        found.headline = summary
        found.advice = change
        found.model = answer.model
    return True


async def _suggested_rule(db: AsyncSession, user_id: uuid.UUID) -> SuggestedRule | None:
    found = (
        await db.scalars(
            select(Rule)
            .where(Rule.user_id == user_id, Rule.status == "suggested", Rule.removed.is_(False))
            .order_by(Rule.created_at, Rule.id)
            .limit(1)
        )
    ).first()
    if found is None:
        return None
    return SuggestedRule(
        id=found.id,
        version=found.version,
        text=kinds.describe(found.kind, found.value),
        reason=(found.evidence or {}).get("reason"),
    )


async def coach(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> Coach:
    today = now.astimezone(IST).date()
    week, end = week_of(today)
    sent = await stats.sent_applications(db, user_id)
    this_week = stats.since(sent, week)
    plain = advice(sent)
    summary, change = plain.summary, plain.change
    stored = await _stored(db, user_id, week)
    # The AI's words belong to the numbers they were written from.
    if stored is not None and stored.numbers_hash == _hash(numbers(sent)):
        summary, change = stored.headline, stored.advice
    planned = await tasks.planned(db, user_id)
    count = len(sent)
    applications_word = "application" if count == 1 else "applications"
    return Coach(
        week_start=week,
        week_end=end,
        applications=count,
        since=sent[0].applied_at.astimezone(IST).date() if sent else None,
        headline=headline(sent),
        summary=summary,
        advice=change,
        why=plain.why,
        planned=task_key(week) in planned,
        sections=[
            CoachSection(
                title="Speed: when you applied",
                note=f"{count} {applications_word}",
                rows=out(stats.by_speed(sent)),
            ),
            CoachSection(
                title="Where the job came from",
                note="The same applications, by source",
                rows=out(stats.by_source(sent)),
            ),
            CoachSection(
                title="Referrals: whether you asked someone there",
                note="From the people you marked as asked in Network",
                rows=out(stats.by_referral(sent)),
            ),
            CoachSection(
                title="Application packs: whether you tailored it",
                note="A pack you approved for that job",
                rows=out(stats.by_pack(sent)),
            ),
            CoachSection(
                title="Which profile you applied with",
                note="An early signal: small groups change quickly",
                rows=out(stats.by_profile(sent)),
            ),
        ],
        week=WeekNumbers(
            applied=len(this_week),
            replies=sum(
                each.application.replied_at is not None
                and each.application.replied_at.astimezone(IST).date() >= week
                for each in sent
            ),
            interviews=sum(
                each.application.stage == "interview"
                and each.application.stage_at.astimezone(IST).date() >= week
                for each in sent
            ),
            median_hours_to_apply=stats.median_hours_to_apply(sent),
        ),
        rule=await _suggested_rule(db, user_id),
    )


async def plan(
    db: AsyncSession, user_id: uuid.UUID, wanted: bool, now: datetime
) -> tuple[uuid.UUID | None, uuid.UUID]:
    """Puts this week's change on the list for next week."""
    shown = await coach(db, user_id, now)
    if shown.applications == 0 and wanted:
        raise AppError("validation_error", "There is nothing to plan yet.", 422)
    event, task_id = await tasks.plan(
        db,
        user_id,
        "coach",
        task_key(shown.week_start),
        shown.advice,
        shown.week_end + timedelta(days=1),
        wanted,
    )
    return (event.id if event else None), task_id


def _findings(sent: Sequence[stats.Sent]) -> list[Finding]:
    found = []
    for groups, name in (
        (stats.by_source(sent), "source"),
        (stats.by_speed(sent), "speed"),
        (stats.by_profile(sent), "profile"),
        (stats.by_referral(sent), "referral"),
        (stats.by_pack(sent), "pack"),
    ):
        pair = stats.best_and_worst(groups)
        if pair is None:
            continue
        best, worst = pair
        headlines = {
            "source": f"{best.label} got you the most replies: {best.percent}%.",
            "speed": f"{best.label}: {best.percent}% replied.",
            "profile": f"{best.label} got more replies: {best.percent}%.",
            "referral": f"{best.label}: {best.percent}% replied.",
            "pack": f"{best.label}: {best.percent}% replied.",
        }
        found.append(
            Finding(
                headline=headlines[name],
                detail=(
                    f"{best.replied} of {best.total}, against {worst.replied} of "
                    f"{worst.total} for {worst.label}."
                ),
                bars=out([group for group in groups if group.percent is not None]),
            )
        )
    return found


async def _cold(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> list[Cold]:
    today = now.astimezone(IST).date()
    cards = await applications.shown(db, user_id)
    where_of = {card.id: state_of(card, today) for card in cards}
    found = await places(db, [card.job_id for card in cards])
    times = reply_history.by_company(
        cards, {job_id: place.company_id for job_id, place in found.items()}
    )
    cold = []
    for card in cards:
        where = where_of[card.id]
        if where is None or card.job_id not in found:
            continue
        place = found[card.job_id]
        usual = times.get(place.company_id)
        if where.day <= (usual.days if usual else COLD_AFTER):
            continue
        quiet = f"{where.day} days quiet"
        if usual:
            quiet += f" · they usually reply within {usual.days}"
        action = "follow_up" if where.due else "close"
        cold.append(
            (
                where.day,
                Cold(
                    application_id=card.id,
                    version=card.version,
                    company=place.company,
                    note=quiet,
                    action=action,
                ),
            )
        )
    return [each for _, each in sorted(cold, key=lambda pair: -pair[0])[:COLD_SHOWN]]


async def overview(db: AsyncSession, user_id: uuid.UUID, days: int, now: datetime) -> Overview:
    today = now.astimezone(IST).date()
    sent = await stats.sent_applications(db, user_id)
    period = stats.since(sent, today - timedelta(days=days - 1))
    funnel = stats.funnel(period)
    return Overview(
        days=days,
        funnel=FunnelOut(**funnel.__dict__),
        findings=_findings(period),
        cold=await _cold(db, user_id, now),
        applications=len(sent),
    )
