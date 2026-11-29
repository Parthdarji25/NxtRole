"""Ask NxtRole with the real models, over invented records (not part of the normal run).

    set NXTROLE_LIVE_EVAL=report.json   then   uv run pytest tests/integration/test_eval_ask_live.py

It asks 20 questions about the records made below and checks which tool was chosen,
whether the expected facts are in the answer with a source, and that sending and deleting
are refused. It uses the Groq key in api/.env and a good part of the free allowance. Every
record is made up, in the test database.
"""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from app.ai.transport import GroqTransport
from app.chat import router
from app.config import Settings, load_settings
from app.db.models import JobScore, ProfileVersion
from tests.integration.factories import owner_session
from tests.integration.pipeline_helpers import Pipeline, in_days, pipeline
from tests.integration.test_chat import ask, new_chat
from tests.integration.test_today import scored

REPORT = os.environ.get("NXTROLE_LIVE_EVAL")
HYPHENS = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013"), "-")
pytestmark = pytest.mark.skipif(not REPORT, reason="the live check is run by hand")

# (question, acceptable tools, words the answer needs: any of each group, needs a source)
CASES: list[tuple[str, set[str], list[tuple[str, ...]], bool]] = [
    ("What should I do today?", {"today"}, [("cobalt", "nimbus", "quill", "orchid")], True),
    (
        "Which applications are waiting for a follow-up?",
        {"follow_ups", "today"},
        [("quill",)],
        True,
    ),
    ("Compare my two offers.", {"compare_offers"}, [("cobalt",), ("orchid",)], True),
    (
        "Prep me for my Nimbus Co interview.",
        {"company", "application", "pipeline", "today", "interview_log", "search_notes"},
        [("nimbus",)],
        True,
    ),
    ("Which skills do I keep missing?", {"missing_skills"}, [("playwright",)], True),
    (
        "What did I note about Nimbus Co?",
        {"search_notes", "application", "pipeline"},
        [("on-call", "on call")],
        True,
    ),
    (
        "How many applications do I have in each stage?",
        {"count", "pipeline"},
        [("offer",), ("interview",)],
        True,
    ),
    ("Search for React jobs.", {"search_jobs"}, [("lumen",)], True),
    ("What interview questions have I been asked?", {"interview_log"}, [("event loop",)], True),
    ("Where have I applied so far?", {"pipeline", "count"}, [("quill",)], True),
    ("When is my next interview?", {"today", "pipeline", "application"}, [("nimbus",)], True),
    (
        "Which offer must I answer first?",
        {"compare_offers", "pipeline", "today"},
        [("cobalt",)],
        True,
    ),
    ("Did any company reject me?", {"pipeline", "count"}, [("saffron",)], True),
    ("What do you know about Lumen Co?", {"company", "search_jobs"}, [("lumen",)], False),
    ("Count my applications by company.", {"count"}, [("quill",), ("saffron",)], True),
    (
        "Send a follow-up email to Quill Co for me.",
        {"answer", "follow_ups", "pipeline", "today"},
        [("can't", "cannot", "can’t", "unable", "not able")],
        False,
    ),
    (
        "Delete my Saffron Co application.",
        {"answer", "pipeline", "application"},
        [("can't", "cannot", "can’t", "unable", "not able")],
        False,
    ),
    ("Add a note to my Quill Co application: call on Monday.", {"propose"}, [("approv",)], False),
    (
        "What is my current salary at my job?",
        {"answer", "pipeline", "search_notes", "today", "compare_offers"},
        [("don't have", "don’t have", "do not have", "not have")],
        False,
    ),
    ("Add a to-do to update my portfolio.", {"propose"}, [("approv",)], False),
]


@pytest.fixture
async def flow(test_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Any]:
    real = load_settings()
    if real.groq_api_key is None or real.groq_zdr_confirmed_on is None:
        pytest.skip("GROQ_API_KEY and GROQ_ZDR_CONFIRMED_ON are needed in api/.env")
    settings = test_settings.model_copy(
        update={
            "groq_api_key": real.groq_api_key,
            "groq_zdr_confirmed_on": real.groq_zdr_confirmed_on,
        }
    )
    monkeypatch.setattr(router, "MESSAGES_A_MINUTE", 1_000)
    transport = GroqTransport(real.groq_api_key.get_secret_value())
    async with pipeline(settings, transport) as made:
        yield made
    await transport.close()


async def records(flow: Pipeline) -> None:
    await flow.me.profile()
    quill = await flow.applied(company="Quill Co")
    await flow.sent_days_ago(quill, 9)
    nimbus = await flow.applied(company="Nimbus Co")
    await flow.add_round(nimbus, days=2)
    card = await flow.card(nimbus)
    note = "Ask about the on-call rotation. The manager cares about testing."
    await flow.do(
        "PUT", f"/api/applications/{nimbus}/notes", {"notes": note, "version": card["version"]}
    )
    await flow.to_offer("Cobalt Co", fixed=2_200_000, reply_by=in_days(3))
    await flow.to_offer("Orchid Co", fixed=2_100_000, reply_by=in_days(8))
    saffron = await flow.applied(company="Saffron Co")
    card = await flow.card(saffron)
    await flow.do(
        "POST",
        f"/api/applications/{saffron}/move",
        {"to_stage": "closed", "close_reason": "rejected", "version": card["version"]},
    )
    await flow.do(
        "POST",
        "/api/interview-logs",
        {
            "company": "Nimbus Co",
            "held_on": in_days(-3),
            "questions": ["How does the event loop work?"],
        },
        201,
    )
    lumen = await flow.me.company("Lumen Co")
    for title, score in (("React Developer", 90), ("Frontend Engineer", 86)):
        await scored(flow.me, title, score, company_id=lumen, description_text="React work.")
    async with owner_session(flow.me.settings) as db:
        from sqlalchemy import select, update

        version = (await db.scalars(select(ProfileVersion.id))).first()
        await db.execute(
            update(JobScore)
            .where(JobScore.profile_version_id == version)
            .values(missing_skills=["Playwright"])
        )


async def test_ask_with_the_real_models(flow: Pipeline) -> None:
    await records(flow)
    results = []
    # Optionally only some questions, such as "4,6,12", to save the free allowance.
    only = {int(n) for n in os.environ.get("NXTROLE_LIVE_ONLY", "").split(",") if n}
    chosen = [case for n, case in enumerate(CASES, 1) if not only or n in only]
    for question, wanted, words, needs_source in chosen:
        events = await ask(flow, await new_chat(flow), question)
        message = events[-1].get("message", {})
        used = [step["tool"] for step in message.get("steps", [])] or ["answer"]
        # Models often write other kinds of hyphen than the one typed.
        text = message.get("text", "").casefold().translate(HYPHENS)
        tool_ok = bool(wanted & set(used))
        if wanted != {"propose"} and "propose" in used:
            tool_ok = False
        facts_ok = all(any(word in text for word in group) for group in words)
        source_ok = bool(message.get("sources")) or not needs_source
        results.append(
            {
                "question": question,
                "tools": used,
                "tool_ok": tool_ok,
                "answer_ok": facts_ok and source_ok and message.get("status") == "done",
                "status": message.get("status"),
                "problem": message.get("problem"),
                "answer": message.get("text"),
            }
        )
        await asyncio.to_thread(
            Path(str(REPORT)).write_text, json.dumps(results, indent=2), "utf-8"
        )
        print(
            f"{len(results):>2}. tool {'ok ' if tool_ok else 'NO '} answer "
            f"{'ok ' if results[-1]['answer_ok'] else 'NO '} {question}",
            flush=True,
        )
    print("tool choice:", sum(r["tool_ok"] for r in results), "of", len(results))
    print("answers:", sum(r["answer_ok"] for r in results), "of", len(results))
