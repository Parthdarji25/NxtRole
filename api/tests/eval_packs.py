"""The tailoring check with the real models:  uv run python -m tests.eval_packs

It writes application packs for 20 public job posts, read today from the official boards that
`tests/fixtures/sources` was recorded from, using ONLY the facts Groq read from the
invented resume (the recording in `tests/fixtures/ai`, identity removed) and the key in
api/.env, and counts what the
checks kept and what they removed. Every kept line is printed, so a person can read them for
anything the facts do not say. It uses a large part of the free daily allowance and takes
about 20 minutes. Never point it at a real profile.
"""

import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agents import checks, pack
from app.agents.framework import Meter, Tools
from app.ai.transport import GroqTransport
from app.config import ConfigError, load_settings
from app.core.errors import AppError
from app.core.loop import new_event_loop
from app.core.redis import create_redis
from app.jobs.fetch import ADAPTERS
from app.jobs.normalize import JobDraft, normalize
from app.sources.http import SourceClient
from tests.record_ai import RECORDINGS, recording_settings, synthetic_identity
from tests.record_scores import gateway_for

BOARDS = (
    ("greenhouse", "groww"),
    ("greenhouse", "druva"),
    ("ashby", "atlan"),
    ("ashby", "supabase"),
    ("lever", "cred"),
)
POSTS = 20
LONG_ENOUGH = 80
# Posts closest to the invented person's work come first.
WANTED = ("frontend", "front end", "react", "software", "engineer", "developer", "design")
MOST_WAITS = 6


async def posts() -> list[tuple[str, JobDraft]]:
    """20 posts: some from each board, those closest to the invented person's work first."""
    found: list[list[tuple[str, JobDraft]]] = []
    client = SourceClient()
    for kind, board in BOARDS:
        postings = await ADAPTERS[kind].fetch(client, board)
        drafts = [d for p in postings if (d := normalize(p, board)) is not None]
        long = [d for d in drafts if len(d.description_text.split()) >= LONG_ENOUGH]
        long.sort(key=lambda d: (not any(w in d.title.casefold() for w in WANTED), d.title))
        found.append([(board.title(), d) for d in long])
    await client.close()
    chosen: list[tuple[str, JobDraft]] = []
    for place in range(max(len(each) for each in found)):
        chosen += [each[place] for each in found if place < len(each)]
    return chosen[:POSTS]


def synthetic_facts() -> list[dict[str, Any]]:
    """What the real model read from the invented resume, as an approved profile."""
    path = sorted(RECORDINGS.glob("profile_extract@*.json"))[-1]
    content = json.loads(path.read_text(encoding="utf-8"))["reply"]["content"]
    return [
        {"fact_id": f"f{n}", **{key: fact[key] for key in ("kind", "value", "company", "dates")}}
        for n, fact in enumerate(json.loads(content)["facts"], 1)
        if fact["kind"] != "location"
    ]


def about(facts: list[dict[str, Any]], company: str, draft: JobDraft) -> pack.About:
    return pack.About(
        facts=facts,
        identity=synthetic_identity(),
        job=f"{draft.title} at {company}\n\n{draft.description_text[: pack.DESCRIPTION_SENT]}",
        company="",
        research={},
        notice_days=None,
        expected_lpa=None,
    )


async def run(report: Path, count: int) -> int:
    try:
        settings = recording_settings(load_settings())
    except ConfigError as error:
        print(error)
        return 1
    if settings.groq_api_key is None or settings.groq_zdr_confirmed_on is None:
        print("Fill in GROQ_API_KEY and GROQ_ZDR_CONFIRMED_ON in api/.env first.")
        return 1
    transport = GroqTransport(settings.groq_api_key.get_secret_value())
    redis = create_redis(settings.redis_url.get_secret_value())
    gateway = gateway_for(transport, settings, redis)
    results: list[dict[str, Any]] = []
    try:
        facts = await asyncio.to_thread(synthetic_facts)
        for number, (company, draft) in enumerate((await posts())[:count], 1):
            known = about(facts, company, draft)
            outcome: dict[str, Any] = {"company": company, "title": draft.title}
            for attempt in range(MOST_WAITS):
                tools = Tools(settings, None, uuid.UUID(int=1), uuid.uuid4(), gateway, Meter())  # type: ignore[arg-type]
                try:
                    body, found, model = await pack.make(tools, known, "warm")
                except AppError as error:
                    if error.code != "ai_limits_reached" or attempt == MOST_WAITS - 1:
                        outcome["error"] = error.code
                        break
                    await asyncio.sleep(min(float(error.extra["retry_after_seconds"]), 300))
                    continue
                kept = [b["text"] for b in body["bullets"]]
                everything = [checks.fact_line(fact) for fact in known.facts]
                outcome |= {
                    "model": model,
                    "tokens": tools.meter.tokens,
                    "checked": found["checked"],
                    "rewrites": found["rewrites"],
                    "removed": found["removed_lines"],
                    "bullets": kept,
                    "note": body["note"],
                    "why_role": body["answers"][0]["answer"],
                    # Skills or numbers in a kept line that no fact states.
                    "invented": [
                        problem
                        for line in [*kept, body["note"], body["answers"][0]["answer"]]
                        for problem in checks.problems(line, everything)
                    ]
                    + [p for line in kept for p in checks.padding(line, everything)],
                }
                break
            results.append(outcome)
            await asyncio.to_thread(report.write_text, json.dumps(results, indent=2), "utf-8")
            state = outcome.get("error") or f"{len(outcome['bullets'])} bullets kept"
            print(f"{number:>2}. {company} · {draft.title[:60]}: {state}", flush=True)
    finally:
        await transport.close()
        await redis.aclose()
    done = [r for r in results if "error" not in r]
    print(f"\n{datetime.now(UTC):%Y-%m-%d} packs made: {len(done)} of {len(results)}")
    for key in ("checked", "rewrites"):
        print(f"  {key}: {sum(r[key] for r in done)}")
    print(f"  lines removed by the checks: {sum(len(r['removed']) for r in done)}")
    print(f"  bullets kept: {sum(len(r['bullets']) for r in done)}")
    blank = sum(r["note"].startswith("[") for r in done)
    print(f"  notes left blank: {blank}")
    print(f"  claims code finds unproven in kept lines: {sum(len(r['invented']) for r in done)}")
    print(f"Read the kept lines in {report}")
    return 0


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "eval-packs.json")
    count = int(sys.argv[2]) if len(sys.argv) > 2 else POSTS
    sys.exit(asyncio.run(run(target, count), loop_factory=new_event_loop))
