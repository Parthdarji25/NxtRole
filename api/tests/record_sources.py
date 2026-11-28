"""Records real answers from public job boards for the tests:
    uv run python -m tests.record_sources

It reads the public boards below (no key, nothing personal sent), keeps a few jobs from
each, removes email addresses and phone numbers from their text, and saves them in
tests/fixtures/sources/. The companies' postings are public; they are used only in tests.
"""

import asyncio
import json
import sys
from datetime import date
from typing import Any

from app.ai.privacy import EMAIL, PHONE
from app.core.loop import new_event_loop
from app.sources import greenhouse
from app.sources.base import SourceError
from app.sources.http import SourceClient
from tests.files_helpers import FIXTURES

RECORDINGS = FIXTURES / "sources"
KEEP = 4
INDIA = ("india", "bengaluru", "bangalore", "mumbai", "pune", "gurugram", "gurgaon", "tamil")
# (kind, board, address). Boards with jobs in India and elsewhere, found on the date above.
BOARDS = (
    ("greenhouse", "groww", greenhouse.URL.format("groww")),
    ("greenhouse", "druva", greenhouse.URL.format("druva")),
    ("lever", "cred", "https://api.lever.co/v0/postings/cred?mode=json"),
    (
        "ashby",
        "atlan",
        "https://api.ashbyhq.com/posting-api/job-board/atlan?includeCompensation=true",
    ),
    (
        "ashby",
        "supabase",
        "https://api.ashbyhq.com/posting-api/job-board/supabase?includeCompensation=true",
    ),
)
TEXT_FIELDS = ("content", "description", "additional", "opening")


def scrub(value: Any, name: str = "") -> Any:
    """Removes contact details from every description-like field."""
    if isinstance(value, dict):
        return {key: scrub(item, key) for key, item in value.items()}
    if isinstance(value, list):
        return [scrub(item, name) for item in value]
    if isinstance(value, str) and name.startswith(TEXT_FIELDS):
        return PHONE.sub("[phone removed]", EMAIL.sub("removed@example.com", value))
    return value


def place(job: dict[str, Any]) -> str:
    return json.dumps([job.get("location"), job.get("categories"), job.get("address")]).lower()


def choose(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Some in India, one elsewhere, and one that states pay, where the board has them."""
    local = [job for job in jobs if any(word in place(job) for word in INDIA)]
    abroad = [job for job in jobs if job not in local]
    paid = [
        job
        for job in jobs
        if job.get("salaryRange") or (job.get("compensation") or {}).get("summaryComponents")
    ]
    chosen: list[dict[str, Any]] = []
    for job in [*paid[:1], *local[: KEEP - 2], *abroad[:1], *jobs]:
        if job not in chosen:
            chosen.append(job)
        if len(chosen) == KEEP:
            break
    return chosen


async def record() -> int:
    client = SourceClient()
    RECORDINGS.mkdir(parents=True, exist_ok=True)
    failed = 0
    try:
        for kind, board, url in BOARDS:
            try:
                data = await client.get_json(url)
            except SourceError as error:
                print(f"{kind} {board}: {error.message}")
                failed += 1
                continue
            if isinstance(data, list):
                kept: Any = scrub(choose(data))
            else:
                kept = {**data, "jobs": scrub(choose(data["jobs"]))}
                kept.pop("meta", None)
            path = RECORDINGS / f"{kind}_{date.today().isoformat()}_{board}.json"
            path.write_text(
                json.dumps(kept, ensure_ascii=False, indent=1) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            print(f"saved {path.name}")
    finally:
        await client.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(record(), loop_factory=new_event_loop))
