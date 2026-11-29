"""The application pack agent (FR-131 to FR-136, J7).

research -> pick facts -> write -> check (code, then a second model; up to two rewrites,
then failing lines are removed) -> save a draft -> wait for the owner's approval.

The owner's approval is a change to the document; the agent only finishes. Nothing is ever
sent or submitted.
"""

import re
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.agents import checks, research
from app.agents.framework import Tools
from app.ai import about, prompts
from app.ai.models import PACK_JUDGE, PACK_WRITE
from app.ai.privacy import Identity
from app.companies.detect import FetchPage
from app.companies.models import Company
from app.core.errors import AppError
from app.db.session import set_current_user
from app.documents.models import Document, DocumentVersion
from app.jobs.models import Job
from app.preferences.target import current_values
from app.prepare.models import CompanyBrief

WRITE_PROMPT = ("pack_write", 1)
JUDGE_PROMPT = ("pack_judge", 1)
MOST_REWRITES = 2
MOST_BULLETS = 6
MOST_FACTS = 60
DESCRIPTION_SENT = 4_000
LINE_LIMIT = 400
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[])")
NOTE_LIMIT = 900


class Bullet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    facts: list[str]


class Written(BaseModel):
    """The shape the writer answers in."""

    model_config = ConfigDict(extra="forbid")

    bullets: list[Bullet]
    note: str
    why_role: str


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int
    supported: bool
    reason: str


class Judged(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdicts: list[Verdict]


@dataclass(frozen=True)
class About:
    """Everything the writer needs, read once."""

    facts: list[dict[str, Any]]
    identity: Identity
    job: str
    company: str
    research: dict[str, Any]
    notice_days: int | None
    expected_lpa: float | None


async def load(tools: Tools, job_id: uuid.UUID) -> About:
    async with tools.sessions.begin() as db:
        await set_current_user(db, tools.user_id)
        profile = await about.approved_profile(db, tools.user_id)
        if profile is None:
            raise AppError("profile_not_approved", "Approve your profile first.", 409)
        job = await db.get(Job, job_id)
        if job is None:
            raise AppError("not_found", "That job is not here any more.", 404)
        company = await db.get(Company, job.company_id)
        assert company is not None  # noqa: S101  (every job has a company)
        stored = await db.get(CompanyBrief, job.company_id)
        wanted = await current_values(db, tools.user_id)
        brief = stored.brief if stored else {}
        what = (brief.get("what") or {}).get("text", "")
        stack = ", ".join(item["name"] for item in brief.get("stack", []))
        # Facts that this job names come first, so they survive the limit.
        words = f"{job.title} {job.description_text}".casefold()
        facts = sorted(
            (dict(fact) for fact in profile.facts if fact.get("kind") != "location"),
            key=lambda fact: str(fact.get("value", "")).casefold() not in words,
        )[:MOST_FACTS]
        return About(
            facts=facts,
            identity=await about.identity_of(db, tools.user_id, profile),
            job=f"{job.title} at {company.name}\n\n{job.description_text[:DESCRIPTION_SENT]}",
            company=f"{what}\nTheir job posts name: {stack}".strip(),
            research={"what": what, "stack": brief.get("stack", [])[:8]},
            notice_days=wanted.notice_days,
            expected_lpa=(
                float(wanted.expected_ctc_lpa) if wanted.expected_ctc_lpa is not None else None
            ),
        )


def _tidy(text: str, limit: int) -> str:
    return " ".join(text.split())[:limit]


async def write(
    tools: Tools, known: About, tone: str, corrections: list[str]
) -> tuple[Written, str]:
    asked = f"Tone: {tone}."
    if corrections:
        asked += "\nThe last draft failed these checks:\n" + "\n".join(corrections)
    answer = await tools.gateway.run(
        PACK_WRITE,
        prompts.load(*WRITE_PROMPT),
        {
            "facts": checks.facts_text(known.facts),
            "job": known.job,
            "company": known.company or "Nothing is known.",
            "asked": asked,
        },
        Written,
        identity=known.identity,
    )
    value = answer.value
    if answer.redaction is not None:
        value = Written.model_validate(answer.redaction.restore(value.model_dump()))
    return value, answer.model


def sentences(text: str) -> list[str]:
    return [part for part in SENTENCE_END.split(" ".join(text.split())) if part]


def claims_of(written: Written) -> list[dict[str, Any]]:
    """Each thing to check: every bullet with the facts it cites, and every sentence of the
    letter parts, so that one bad sentence does not lose the others."""
    claims: list[dict[str, Any]] = [
        {"part": "bullet", "text": _tidy(b.text, LINE_LIMIT), "facts": b.facts}
        for b in written.bullets[:MOST_BULLETS]
        if b.text.strip()
    ]
    for part, text in (("note", written.note), ("why_role", written.why_role)):
        claims += [
            {"part": part, "text": sentence, "facts": []}
            for sentence in sentences(_tidy(text, NOTE_LIMIT))
        ]
    return claims


async def check(tools: Tools, known: About, written: Written) -> list[dict[str, Any]]:
    """Each claim with "ok" and, when not, why."""
    claims = claims_of(written)
    by_id = {str(fact.get("fact_id")): fact for fact in known.facts}
    everything = [checks.fact_line(fact) for fact in known.facts]
    for claim in claims:
        reasons = []
        if claim["part"] == "bullet":
            cited = [by_id[i] for i in claim["facts"] if i in by_id]
            if not cited:
                reasons.append("it cites none of your facts")
            stated = [checks.fact_line(f) for f in cited]
            reasons += checks.problems(claim["text"], stated)
            reasons += checks.padding(claim["text"], stated)
        else:
            reasons += checks.problems(claim["text"], everything)
        claim["why"] = "; ".join(reasons)
    to_judge = [claim for claim in claims if not claim["why"]]
    if to_judge:
        answer = await tools.gateway.run(
            PACK_JUDGE,
            prompts.load(*JUDGE_PROMPT),
            {
                "facts": checks.facts_text(known.facts),
                "job": known.job,
                "claims": "\n".join(
                    f"{n}. ({'bullet' if c['part'] == 'bullet' else 'letter'}) {c['text']}"
                    for n, c in enumerate(to_judge, 1)
                ),
            },
            Judged,
            identity=known.identity,
        )
        verdicts = {verdict.number: verdict for verdict in answer.value.verdicts}
        for number, claim in enumerate(to_judge, 1):
            verdict = verdicts.get(number)
            # A claim the judge skipped has not been checked, so it does not pass.
            if verdict is None:
                claim["why"] = "the second model did not check it"
            elif not verdict.supported:
                claim["why"] = _tidy(verdict.reason, 200) or "not supported by your facts"
    for claim in claims:
        claim["ok"] = not claim["why"]
    return claims


def answers(known: About, why_role: str) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    """Screening answers; what the profile cannot answer is left blank and numbered."""
    blanks: list[dict[str, Any]] = []

    def blank(label: str) -> str:
        blanks.append({"number": len(blanks) + 1, "label": label})
        return f"[{len(blanks)}]"

    years = next(
        (str(f["value"]) for f in known.facts if f.get("kind") == "experience_years"), None
    )
    notice = known.notice_days
    pay = known.expected_lpa
    found = [
        {"question": "Why this role?", "answer": why_role or blank("Why this role?")},
        {
            "question": "Years of experience",
            "answer": years or blank("Your years of experience"),
        },
        {
            "question": "Notice period",
            "answer": f"{notice} days" if notice is not None else blank("Your notice period"),
        },
        {
            "question": "Expected CTC",
            "answer": f"₹{pay:g} lakh a year" if pay is not None else blank("Your expected CTC"),
        },
    ]
    return found, blanks


async def make(tools: Tools, known: About, tone: str) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Writes and checks until everything passes or the rewrites run out. Returns the body,
    what the checks found, and the model that wrote it."""
    started = time.monotonic()
    corrections: list[str] = []
    checked_total = 0
    rewrites = 0
    for attempt in range(MOST_REWRITES + 1):
        rewrites = attempt
        written, model = await write(tools, known, tone, corrections)
        claims = await check(tools, known, written)
        checked_total += len(claims)
        failed = [claim for claim in claims if not claim["ok"]]
        tools.meter.note(
            "check",
            not failed,
            f"Checked {len(claims)} claims: {len(failed)} failed",
        )
        if not failed:
            break
        corrections = [f"- “{claim['text'][:120]}”: {claim['why']}" for claim in failed]
    kept = [claim for claim in claims if claim["ok"]]
    passed = {
        part: " ".join(claim["text"] for claim in kept if claim["part"] == part)
        for part in ("note", "why_role")
    }
    screening, blanks = answers(known, passed["why_role"])
    note = passed["note"]
    if not note:
        blanks.append({"number": len(blanks) + 1, "label": "A short note, in your words"})
        note = f"[{len(blanks)}]"
    body = {
        "bullets": [
            {"text": claim["text"], "facts": claim["facts"]}
            for claim in kept
            if claim["part"] == "bullet"
        ],
        "note": note,
        "answers": screening,
        "blanks": blanks,
        "research": known.research,
    }
    found = {
        "checked": checked_total,
        "removed": len(claims) - len(kept),
        "removed_lines": [{"text": c["text"], "why": c["why"]} for c in claims if not c["ok"]],
        # Everything kept passed both checks.
        "invented": 0,
        "rewrites": rewrites,
        "seconds": round(time.monotonic() - started),
        "identity_removed": True,
    }
    return body, found, model


async def add_version(
    tools: Tools, document_id: uuid.UUID, body: dict[str, Any], found: dict[str, Any], model: str
) -> int:
    async with tools.sessions.begin() as db:
        await set_current_user(db, tools.user_id)
        document = (
            await db.scalars(select(Document).where(Document.id == document_id).with_for_update())
        ).one_or_none()
        if document is None or document.removed:
            raise AppError("not_found", "That draft was deleted.", 404)
        latest = await db.scalar(
            select(DocumentVersion.number)
            .where(DocumentVersion.document_id == document_id)
            .order_by(DocumentVersion.number.desc())
            .limit(1)
        )
        number = (latest or 0) + 1
        db.add(
            DocumentVersion(
                user_id=tools.user_id,
                document_id=document_id,
                number=number,
                body=body,
                checks=found | {"tool_calls": tools.meter.tool_calls},
                made_by="ai",
                model=model,
            )
        )
        document.current = number
        document.status = "draft"
        document.version += 1
    return number


class State(TypedDict):
    document_id: str
    job_id: str
    tone: str
    saved: NotRequired[int]


def graph(tools: Tools, fetch_page: FetchPage) -> Any:
    async def learn_company(state: State) -> State:
        async with tools.sessions.begin() as db:
            await set_current_user(db, tools.user_id)
            job = await db.get(Job, uuid.UUID(state["job_id"]))
            if job is None:
                raise AppError("not_found", "That job is not here any more.", 404)
            stored = await db.get(CompanyBrief, job.company_id)
            if research.fresh(stored, datetime.now(UTC)):
                tools.meter.note("company_brief", True, "Used the brief made this week")
                return state
            company_id = str(job.company_id)
        await research.graph(tools, fetch_page).compile().ainvoke({"company_id": company_id})
        return state

    async def write_and_check(state: State) -> State:
        known = await load(tools, uuid.UUID(state["job_id"]))
        body, found, model = await make(tools, known, state["tone"])
        number = await add_version(tools, uuid.UUID(state["document_id"]), body, found, model)
        return {**state, "saved": number}

    async def approval(state: State) -> State:
        # The run stops here until the owner approves the draft.
        interrupt({"document_id": state["document_id"]})
        return state

    builder = StateGraph(State)
    builder.add_node("company", learn_company)
    builder.add_node("write", write_and_check)
    builder.add_node("approval", approval)
    builder.add_edge(START, "company")
    builder.add_edge("company", "write")
    builder.add_edge("write", "approval")
    builder.add_edge("approval", END)
    return builder
