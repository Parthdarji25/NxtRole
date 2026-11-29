"""One answer: choose tools, look things up, suggest a change if asked, then write the
answer as it comes (FR-159 to FR-165).

The order is a small LangGraph graph (plan, act, plan again). The limits, the tools and the
checks are code. Words from job posts and notes reach the AI only as marked data.
"""

import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.checks import numbers
from app.ai import prompts
from app.ai.gateway import Gateway
from app.ai.models import ASK_ANSWER, ASK_PLAN
from app.ai.privacy import Identity
from app.chat import propose, tools
from app.core.errors import AppError
from app.core.time import IST
from app.db.session import set_current_user
from app.history import service as history
from app.matching.embed import Embedder

MOST_TOOL_CALLS = 6
MOST_STEPS = 20
PLAN_PROMPT = ("ask_plan", 1)
ANSWER_PROMPT = ("ask_answer", 1)
RESULTS_SENT = 5_000
CITED = re.compile(r"\[S(\d{1,3})\]")
ACTOR = "agent:ask"
# Models also write "[ S2 ]", "[S1, S3]" or the wide brackets some of them favour.
LOOSE = re.compile(r"[\[\u3010]\s*(S\d{1,3}(?:\s*[,;]\s*S\d{1,3})*)\s*[\]\u3011]")


class Plan(BaseModel):
    """The shape the planner answers in."""

    model_config = ConfigDict(extra="forbid")

    tool: Literal[
        "today",
        "search_jobs",
        "job",
        "pipeline",
        "application",
        "follow_ups",
        "compare_offers",
        "search_notes",
        "interview_log",
        "company",
        "missing_skills",
        "count",
        "propose",
        "answer",
    ]
    query: str
    id: str
    change: Literal["", "mark_applied", "close", "add_round", "add_note", "add_task"]
    value: str
    date: str
    time: str


@dataclass
class Turn:
    """What is gathered while answering one question."""

    sessions: async_sessionmaker[AsyncSession]
    gateway: Gateway
    embedder: Embedder
    user_id: uuid.UUID
    identity: Identity
    question: str
    history: str
    now: datetime
    context: tools.Context
    results: list[str] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)
    asked: set[tuple[str, str]] = field(default_factory=set)
    # The suggestion made, if one was.
    proposal_id: uuid.UUID | None = None
    card: dict[str, Any] = field(default_factory=dict)

    def gathered(self) -> str:
        text = "\n\n".join(self.results)[:RESULTS_SENT]
        return text or "Nothing has been looked up."


Emit = Callable[[dict[str, Any]], Awaitable[None]]


def _today(now: datetime) -> str:
    return f"{now.astimezone(IST):%A %d %B %Y} (India)"


def _data(turn: Turn) -> dict[str, str]:
    return {
        "today": _today(turn.now),
        "history": turn.history or "Nothing yet.",
        "question": turn.question,
        "results": turn.gathered(),
    }


async def _plan(turn: Turn) -> Plan:
    catalogue = "\n".join(f"- {name}: {spec.about}" for name, spec in tools.TOOLS.items())
    answer = await turn.gateway.run(
        ASK_PLAN,
        prompts.load(*PLAN_PROMPT),
        _data(turn) | {"tools": catalogue},
        Plan,
        identity=turn.identity,
    )
    value = answer.value
    if answer.redaction is not None:
        value = Plan.model_validate(answer.redaction.restore(value.model_dump()))
    return value


async def _look_up(turn: Turn, plan: Plan) -> None:
    label = tools.TOOLS[plan.tool].label
    async with turn.sessions.begin() as db:
        await set_current_user(db, turn.user_id)
        turn.context.db = db
        result, ok = await tools.run(turn.context, plan.tool, query=plan.query, id=plan.id)
    turn.results.append(f"{label}:\n{result}")
    turn.steps.append({"tool": plan.tool, "label": label, "ok": ok})


async def _suggest(turn: Turn, plan: Plan) -> bool:
    """Makes the proposal. False when it could not be made, so planning goes on."""
    try:
        async with turn.sessions.begin() as db:
            await set_current_user(db, turn.user_id)
            application_id = (
                turn.context.record("A", plan.id) if plan.change != "add_task" else None
            )
            wanted = propose.Wanted(plan.change, application_id, plan.value, plan.date, plan.time)
            built = await propose.build(db, turn.user_id, wanted, turn.now)
            made = await history.propose(
                db, turn.user_id, built.kind, built.target_id, built.payload, created_by=ACTOR
            )
    except AppError as error:
        turn.results.append(f"The change could not be suggested: {error.message}")
        turn.steps.append({"tool": "propose", "label": "Suggest a change", "ok": False})
        return False
    turn.proposal_id = made.id
    turn.card = {
        "title": built.title,
        "lines": built.lines,
        "wanted": asdict(wanted)
        | {"application_id": str(application_id) if application_id else None},
    }
    turn.results.append(
        f"A change now waits for the person's approval: {built.title}. {'; '.join(built.lines)}"
    )
    turn.steps.append({"tool": "propose", "label": "Suggest a change", "ok": True})
    return True


class State(TypedDict):
    plan: dict[str, Any]
    calls: int
    finished: bool


def graph(turn: Turn, emit: Emit) -> Any:
    async def plan(state: State) -> State:
        chosen = await _plan(turn)
        repeated = (chosen.tool, f"{chosen.query}|{chosen.id}") in turn.asked
        finished = chosen.tool == "answer" or repeated or state["calls"] >= MOST_TOOL_CALLS
        return {**state, "plan": chosen.model_dump(), "finished": finished}

    async def act(state: State) -> State:
        chosen = Plan.model_validate(state["plan"])
        turn.asked.add((chosen.tool, f"{chosen.query}|{chosen.id}"))
        if chosen.tool == "propose":
            # One suggestion ends the looking: the owner decides next.
            finished = await _suggest(turn, chosen)
        else:
            await _look_up(turn, chosen)
            finished = False
        await emit({"type": "step", **turn.steps[-1]})
        return {**state, "calls": state["calls"] + 1, "finished": finished}

    builder = StateGraph(State)
    builder.add_node("plan", plan)
    builder.add_node("act", act)
    builder.add_edge(START, "plan")
    builder.add_conditional_edges("plan", lambda s: END if s["finished"] else "act", [END, "act"])
    builder.add_conditional_edges("act", lambda s: END if s["finished"] else "plan", [END, "plan"])
    return builder.compile()


async def gather(turn: Turn, emit: Emit) -> None:
    state: State = {"plan": {}, "calls": 0, "finished": False}
    await graph(turn, emit).ainvoke(state, {"recursion_limit": MOST_STEPS})


def write(turn: Turn) -> AsyncIterator[str]:
    return turn.gateway.stream(
        ASK_ANSWER, prompts.load(*ANSWER_PROMPT), _data(turn), identity=turn.identity
    )


def tidy(answer: str) -> str:
    """Writes every citation the one way the screen reads: "[S1][S3]"."""
    return LOOSE.sub(
        lambda found: "".join(f"[{ref}]" for ref in re.findall(r"S\d{1,3}", found.group(1))),
        answer,
    )


def cited(answer: str, turn: Turn) -> list[dict[str, str]]:
    """The sources the answer points to, in the order it first does. A reference to
    something never shown is not listed."""
    known = {source.ref: source for source in turn.context.sources}
    found: dict[str, dict[str, str]] = {}
    for number in CITED.findall(answer):
        source = known.get(f"S{number}")
        if source is not None:
            found.setdefault(source.ref, asdict(source))
    return list(found.values())


def unproven(answer: str, turn: Turn) -> list[str]:
    """Numbers in the answer that nothing it was given states."""
    words = CITED.sub(" ", answer)
    known = " ".join([turn.gathered(), turn.question, turn.history, _today(turn.now)])
    extra = numbers(words) - numbers(known)
    # Small numbers are often counting ("two offers", "1.") rather than facts.
    return sorted(n for n in extra if not (n.isdigit() and int(n) <= 12))
