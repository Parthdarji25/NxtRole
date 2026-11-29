"""What the assistant may look at. Every tool only reads, only the signed-in person's rows,
and gives short lines; each fact comes with a source the answer can point to (FR-159).

The same tools serve Ask NxtRole and the MCP server. None of them can send, delete or change
anything, and none of them ever reads contacts (FR-161, FR-177).
"""

import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import board, words
from app.applications import service as pipeline
from app.brief import build as brief
from app.brief import week
from app.core.errors import AppError
from app.core.time import IST
from app.followups.service import state_of
from app.jobs import listing
from app.jobs import service as jobs
from app.jobs.models import Job
from app.matching.embed import Embedder
from app.matching.search import search as find_jobs
from app.notes import index as notes
from app.offers import check as offers
from app.prepare import service as prepare
from app.progress import interviews, learn

MOST_ROWS = 8
MOST_RESULT = 1_800
DESCRIPTION = 900
QUOTE = 280
NOTHING = "Nothing was found."


@dataclass
class Source:
    ref: str
    title: str
    href: str
    quote: str


@dataclass
class Context:
    """One answer's work. Short references such as "A1" stand for records, so that the AI
    never has to copy a long id and can only point at what it was shown."""

    db: AsyncSession
    user_id: uuid.UUID
    embedder: Embedder
    now: datetime
    sources: list[Source] = field(default_factory=list)
    records: dict[str, uuid.UUID] = field(default_factory=dict)

    def source(self, title: str, href: str, quote: str) -> str:
        quote = " ".join(quote.split())[:QUOTE]
        for known in self.sources:
            if (known.href, known.quote) == (href, quote):
                return known.ref
        ref = f"S{len(self.sources) + 1}"
        self.sources.append(Source(ref, title[:120], href, quote))
        return ref

    def ref(self, letter: str, record: uuid.UUID) -> str:
        for ref, known in self.records.items():
            if known == record and ref.startswith(letter):
                return ref
        ref = f"{letter}{sum(r.startswith(letter) for r in self.records) + 1}"
        self.records[ref] = record
        return ref

    def record(self, letter: str, ref: str) -> uuid.UUID:
        found = self.records.get(ref.strip().upper())
        if found is None or not ref.strip().upper().startswith(letter):
            kind = "job" if letter == "J" else "application"
            raise AppError("not_found", f"There is no {kind} with the reference “{ref}”.", 404)
        return found


def _rupees(amount: int | None) -> str:
    return "not stated" if amount is None else f"₹{amount / 100_000:g} lakh"


def _day(moment: datetime | None) -> str:
    return moment.astimezone(IST).strftime("%d %b %Y") if moment else "no date"


async def today(ctx: Context, **_: str) -> str:
    lines = [f"Today is {ctx.now.astimezone(IST):%A %d %B %Y}."]
    this_week = await week.week(ctx.db, ctx.user_id, ctx.now)
    for need in this_week.needs:
        ref = ctx.source("Needs you", need.href, need.text)
        lines.append(f"[{ref}] Needs you: {need.text}")
    coming = this_week.next_interview
    if coming is not None:
        text = f"Next interview: {coming.company}, {coming.round}, {coming.when}"
        ref = ctx.source(coming.company, f"/prepare/{coming.application_id}", text)
        lines.append(f"[{ref}] {text} ({ctx.ref('A', coming.application_id)})")
    matches = (await brief.matches(ctx.db, ctx.user_id, ctx.now))[:5]
    for row in matches:
        text = f"{row.job.title} at {row.company}, match {row.score}"
        ref = ctx.source(row.company, f"/jobs/{row.job.id}", text)
        lines.append(f"[{ref}] Top match {ctx.ref('J', row.job.id)}: {text}")
    if len(lines) == 1:
        lines.append("Nothing needs the owner and there are no matches yet.")
    return "\n".join(lines)


async def search_jobs(ctx: Context, query: str = "", **_: str) -> str:
    query = " ".join(query.split())[:100]
    if len(query) < 2:
        return "Say what to search for."
    found = await find_jobs(ctx.db, ctx.embedder, ctx.user_id, query)
    if not found.ids:
        return NOTHING
    statement = listing.base(ctx.user_id).where(Job.id.in_(found.ids[:MOST_ROWS]))
    rows = {
        listing.Row(*result).job.id: listing.Row(*result)
        for result in (await ctx.db.execute(statement)).all()
    }
    lines = []
    for job_id in found.ids[:MOST_ROWS]:
        row = rows.get(job_id)
        if row is None:
            continue
        score = f"match {row.score}" if row.score is not None else "not scored"
        text = (
            f"{row.job.title} at {row.company}, {row.job.city or 'place not stated'}, "
            f"pay {row.job.salary_text or 'not stated'}, {score}"
        )
        ref = ctx.source(row.company, f"/jobs/{job_id}", text)
        lines.append(f"[{ref}] {ctx.ref('J', job_id)}: {text}")
    return "\n".join(lines) or NOTHING


async def job(ctx: Context, id: str = "", **_: str) -> str:
    job_id = ctx.record("J", id)
    found = await jobs.detail(ctx.db, ctx.user_id, job_id)
    item, href = found, f"/jobs/{job_id}"
    head = (
        f"{item.title} at {item.company}. Place: {item.location or 'not stated'}. "
        f"Pay: {item.salary_text or 'not stated'}. First seen {_day(item.first_seen_at)}."
    )
    lines = [f"[{ctx.source(item.company, href, head)}] {head}"]
    if item.trust is not None:
        trust = f"Trust check: {item.trust.level} ({item.trust.reason})"
        lines.append(f"[{ctx.source(item.company, href, trust)}] {trust}")
    for reason in found.fit.reasons[:5]:
        point = f"{'Fits' if reason.kind == 'good' else 'Gap'}: {reason.point}"
        lines.append(f"[{ctx.source(item.company, href, reason.quote)}] {point}")
    if found.fit.missing_skills:
        lines.append(
            "Skills the post asks for that are missing: " + ", ".join(found.fit.missing_skills[:8])
        )
    text = " ".join(found.description.split())[:DESCRIPTION]
    if text:
        lines.append(f"[{ctx.source(item.company, href, text)}] From the post: {text}")
    return "\n".join(lines)


async def pipeline_summary(ctx: Context, **_: str) -> str:
    cards = (await board.board(ctx.db, ctx.user_id, ctx.now)).cards
    if not cards:
        return "There are no applications yet."
    counted = Counter(card.stage for card in cards)
    totals = ", ".join(f"{words.STAGE_NAMES[stage]} {n}" for stage, n in counted.items())
    lines = [f"[{ctx.source('Pipeline', '/pipeline', totals)}] Cards by stage: {totals}"]
    for card in sorted(cards, key=lambda c: (c.stage == "closed", not c.due))[:14]:
        text = f"{card.role} at {card.company}: {words.STAGE_NAMES[card.stage]}. {card.next}"
        ref = ctx.source(card.company, f"/pipeline?card={card.id}", text)
        lines.append(f"[{ref}] {ctx.ref('A', card.id)}: {text}")
    return "\n".join(lines)


async def application(ctx: Context, id: str = "", **_: str) -> str:
    card_id = ctx.record("A", id)
    found = await board.detail(ctx.db, ctx.user_id, card_id, ctx.now)
    card, href = found.card, f"/pipeline?card={card_id}"
    head = (
        f"{card.role} at {card.company}: {words.STAGE_NAMES[card.stage]}. "
        f"Applied {_day(card.applied_at)}. Next: {card.next}"
    )
    lines = [f"[{ctx.source(card.company, href, head)}] {head}"]
    for each in card.rounds:
        text = f"Round {each.number} {each.name}, {each.when}, {each.status} {each.outcome}"
        lines.append(f"[{ctx.source(card.company, href, text)}] {text}")
    if card.offer is not None:
        text = (
            f"Offer: fixed {_rupees(card.offer.fixed)} a year, variable "
            f"{_rupees(card.offer.variable)}, reply by {card.offer.reply_by:%d %b %Y}"
        )
        lines.append(f"[{ctx.source(card.company, href, text)}] {text}")
    if card.notes.strip():
        text = " ".join(card.notes.split())[:600]
        lines.append(f"[{ctx.source('Notes: ' + card.company, href, text)}] My notes: {text}")
    for line in found.history[:4]:
        lines.append(f"History: {_day(line.at)} {line.text}")
    return "\n".join(lines)


async def follow_ups(ctx: Context, **_: str) -> str:
    cards = await pipeline.shown(ctx.db, ctx.user_id)
    places = await board.places(ctx.db, [card.job_id for card in cards])
    day = ctx.now.astimezone(IST).date()
    lines = []
    for card in cards:
        where = state_of(card, day)
        if where is None or card.job_id not in places:
            continue
        place = places[card.job_id]
        when = "due now" if where.due else f"next check {where.next_on or 'not set'}"
        text = f"{place.title} at {place.company}: applied {where.day} days ago, {when}"
        ref = ctx.source(place.company, "/follow-ups", text)
        lines.append(f"[{ref}] {ctx.ref('A', card.id)}: {text}")
    return "\n".join(lines[:14]) or "No application is waiting for a reply."


async def compare_offers(ctx: Context, **_: str) -> str:
    cards = await pipeline.shown(ctx.db, ctx.user_id)
    open_ones = [card for card in cards if card.stage == "offer" and card.offer]
    if not open_ones:
        return "No open offer is recorded."
    if len(open_ones) == 1:
        only = open_ones[0]
        detail = await application(ctx, id=ctx.ref("A", only.id))
        return f"Only one offer is open, so there is nothing to compare.\n{detail}"
    found = await offers.compare(ctx.db, ctx.user_id, ctx.now)
    names = [offer.company for offer in found.offers]
    lines = []
    for place, offer in enumerate(found.offers):
        parts = [f"{row.label}: {row.values[place]}" for row in found.rows]
        text = f"{offer.company} ({offer.role}). " + "; ".join(parts)
        ref = ctx.source(offer.company, f"/pipeline/offers/{offer.application_id}", text)
        lines.append(f"[{ref}] {ctx.ref('A', offer.application_id)}: {text}")
    lines.append(f"Offers: {', '.join(names)}. {found.note}")
    return "\n".join(lines)


async def search_notes(ctx: Context, query: str = "", **_: str) -> str:
    query = " ".join(query.split())[:100]
    if len(query) < 2:
        return "Say what to look for in the notes."
    found = await notes.search(ctx.db, ctx.embedder, ctx.user_id, query, limit=MOST_ROWS)
    lines = []
    for note in found:
        ref = ctx.source(f"Notes: {note.company}", note.href, note.snippet)
        what = "card" if note.kind == "card" else "interview log"
        record = f" {ctx.ref('A', note.source_id)}" if note.kind == "card" else ""
        lines.append(f"[{ref}] {note.company} ({what}){record}: {note.snippet}")
    return "\n".join(lines) or "No note mentions that."


async def interview_log(ctx: Context, query: str = "", **_: str) -> str:
    logs = await interviews.logs(ctx.db, ctx.user_id)
    terms = query.casefold().split()
    lines = []
    for log in logs.logs:
        asked = "; ".join(question.text for question in log.questions)
        text = f"{log.company}, {log.round or 'interview'}, {log.held_on:%d %b %Y}: {asked}"
        if terms and not all(term in text.casefold() for term in terms):
            continue
        ref = ctx.source(log.company, "/progress?tab=log", text)
        lines.append(f"[{ref}] {text} (outcome: {log.outcome or 'not noted'})")
    for weak in logs.patterns:
        lines.append(f"Pattern: {weak.topic}. {weak.why}")
    return "\n".join(lines[:MOST_ROWS]) or "No interview is logged that matches."


async def company(ctx: Context, query: str = "", **_: str) -> str:
    """What is known about one company: its brief and the owner's history there."""
    wanted = query.casefold().strip()
    if len(wanted) < 2:
        return "Name the company."
    cards = await pipeline.shown(ctx.db, ctx.user_id)
    places = await board.places(ctx.db, [card.job_id for card in cards])
    matches = [
        (places[c.job_id], c)
        for c in cards
        if c.job_id in places and wanted in places[c.job_id].company.casefold()
    ]
    found = await find_jobs(ctx.db, ctx.embedder, ctx.user_id, query[:100])
    company_id = matches[0][0].company_id if matches else None
    lines = []
    for place, card in matches[:4]:
        lines.append(
            f"My application {ctx.ref('A', card.id)}: {place.title}, "
            f"{words.STAGE_NAMES[card.stage]}"
        )
    if company_id is None and found.ids:
        row = await ctx.db.get(Job, found.ids[0])
        company_id = row.company_id if row else None
    if company_id is None:
        return "NxtRole has nothing about that company."
    view = await prepare.company_view(ctx.db, ctx.user_id, company_id, ctx.now)
    if wanted not in view.company.casefold():
        return "NxtRole has nothing about that company."
    href = f"/companies/{company_id}"
    statement = listing.base(ctx.user_id).where(
        Job.company_id == company_id, Job.closed_at.is_(None)
    )
    for result in (await ctx.db.execute(statement.limit(5))).all():
        listed = listing.Row(*result)
        score = f", match {listed.score}" if listed.score is not None else ""
        text = f"Open job at {view.company}: {listed.job.title}{score}"
        ref = ctx.source(view.company, f"/jobs/{listed.job.id}", text)
        lines.append(f"[{ref}] {ctx.ref('J', listed.job.id)}: {text}")
    if view.brief is None:
        lines.append(
            f"No company brief has been made for {view.company} yet. The person can ask for "
            "one on its company page."
        )
        return "\n".join(lines)
    known = view.brief
    what = known.get("what")
    if what:
        lines.append(
            f"[{ctx.source(view.company, href, what['quote'])}] They build: {what['text']}"
        )
    stack = ", ".join(f"{i['name']} ({i['count']} posts)" for i in known.get("stack", [])[:8])
    if stack:
        lines.append(f"[{ctx.source(view.company, href, stack)}] Stack in their posts: {stack}")
    for item in known.get("recent", [])[:3]:
        ref = ctx.source(view.company, item["url"], item["title"])
        lines.append(f"[{ref}] Recently: {item['title']}")
    if known.get("not_found"):
        lines.append("Not found in any source: " + ", ".join(known["not_found"]))
    return "\n".join(lines)


async def missing_skills(ctx: Context, **_: str) -> str:
    found = await learn.learn(ctx.db, ctx.user_id)
    if not found.skills:
        return "No missing skill is recorded: it needs an approved profile and scored jobs."
    lines = [f"Counted over {found.matches} scored jobs that fit."]
    for skill in found.skills[:MOST_ROWS]:
        text = f"{skill.name} is missing for {skill.jobs} of {found.matches} matching jobs"
        planned = " (already in the learning plan)" if skill.planned else ""
        lines.append(
            f"[{ctx.source('What to learn', '/progress?tab=learn', text)}] {text}{planned}"
        )
    return "\n".join(lines)


GROUPS = ("stage", "company", "month_applied", "close_reason", "source", "city")


async def count(ctx: Context, query: str = "", **_: str) -> str:
    """Counts the owner's applications, grouped one way. Built by code, so it can only ever
    read this person's own rows (FR-164, D-065)."""
    group = query.strip().casefold().replace(" ", "_")
    if group not in GROUPS:
        return f"Group by one of: {', '.join(GROUPS)}."
    cards = await pipeline.shown(ctx.db, ctx.user_id)
    places = await board.places(ctx.db, [card.job_id for card in cards])
    details: dict[uuid.UUID, Any] = {}
    if group in ("source", "city"):
        statement = listing.base(ctx.user_id).where(Job.id.in_([c.job_id for c in cards]))
        for result in (await ctx.db.execute(statement)).all():
            row = listing.Row(*result)
            details[row.job.id] = row.job
    counted: Counter[str] = Counter()
    # The companies in each group, so that "who?" has an answer.
    who: dict[str, list[str]] = {}
    for card in cards:
        place = places.get(card.job_id)
        if group == "stage":
            label = words.STAGE_NAMES[card.stage]
        elif group == "company":
            label = place.company if place else "unknown"
        elif group == "month_applied":
            if card.applied_at is None:
                continue
            label = card.applied_at.astimezone(IST).strftime("%B %Y")
        elif group == "close_reason":
            if not card.closed_reason:
                continue
            label = words.REASON_NAMES[card.closed_reason]
        elif group == "city":
            found = details.get(card.job_id)
            label = (found.city if found else None) or "not stated"
        else:
            found = details.get(card.job_id)
            label = "added by me" if found and found.added_by_user_id else "company job board"
        counted[label] += 1
        if place and place.company not in who.setdefault(label, []):
            who[label].append(place.company)
    if not counted:
        return "There is nothing to count."
    named = group != "company"
    text = ", ".join(
        f"{label}: {n}" + (f" ({', '.join(who.get(label, [])[:6])})" if named else "")
        for label, n in counted.most_common(12)
    )
    text = f"Applications by {group.replace('_', ' ')} ({len(cards)} in all): {text}"
    return f"[{ctx.source('Pipeline', '/pipeline', text)}] {text}"


Tool = Callable[..., Awaitable[str]]


@dataclass(frozen=True)
class Spec:
    run: Tool
    # What the AI is told the tool does, and what it needs.
    about: str
    # Shown to the owner while it runs and in "Tools it can use".
    label: str


TOOLS: dict[str, Spec] = {
    "today": Spec(today, "what needs me, the next interview, top matches", "Today's brief"),
    "search_jobs": Spec(search_jobs, "search jobs; query: words", "Search jobs"),
    "job": Spec(job, "one job in detail; id: J reference", "Read a job"),
    "pipeline": Spec(pipeline_summary, "all my applications and their stage", "Pipeline"),
    "application": Spec(
        application,
        "one application: rounds, offer, notes, history; id: A reference",
        "Read an application",
    ),
    "follow_ups": Spec(follow_ups, "which applications are due a follow-up", "Follow-ups"),
    "compare_offers": Spec(compare_offers, "my open offers side by side", "Compare offers"),
    "search_notes": Spec(search_notes, "search my notes; query: words", "Search notes"),
    "interview_log": Spec(
        interview_log,
        "questions I was asked in interviews; query: optional words",
        "Interview log",
    ),
    "company": Spec(company, "a company's brief and my history; query: its name", "Company"),
    "missing_skills": Spec(missing_skills, "skills my matches ask for that I lack", "Skill gaps"),
    "count": Spec(
        count,
        "count my applications; query: stage, company, month_applied, close_reason, source or city",
        "Count applications",
    ),
}


async def run(ctx: Context, name: str, **arguments: str) -> tuple[str, bool]:
    """A tool's lines, cut to a size the AI can hold, and whether it worked."""
    try:
        result = await TOOLS[name].run(ctx, **arguments)
    except AppError as error:
        return error.message, False
    if len(result) > MOST_RESULT:
        result = result[:MOST_RESULT].rsplit("\n", 1)[0] + "\n(more not shown)"
    return result, True
