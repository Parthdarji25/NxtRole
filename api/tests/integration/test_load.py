"""How fast the main screens read their data with a lot of it: 5,000 jobs and 300
applications (NFR-PERF). Run by hand, as it takes a few minutes:

    NXTROLE_PERF=1 uv run pytest tests/integration/test_load.py -s

The rows are generated here, in the throw-away test database only.
"""

import asyncio
import os
import statistics
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import insert, text

from app.config import Settings
from app.db.models import Application, Company, CompanyWatch, Job, JobScore, Source, TrustCheck
from app.trust import rules
from app.worker.command import run_scheduled
from tests.ai_helpers import FakeTransport
from tests.integration.factories import owner_session
from tests.integration.matching_world import DESCRIPTION, World, world
from tests.integration.pipeline_helpers import with_ai
from tests.integration.test_worker import Boards, no_page
from tests.matching_helpers import WordEmbedder

pytestmark = pytest.mark.skipif(
    not os.environ.get("NXTROLE_PERF"), reason="the volume check is run by hand"
)

JOBS = 5_000
SCORED = 2_000
APPLICATIONS = 300
COMPANIES = 40
TIMES = 50
WARM_UP = 8
# At the 95th percentile, on this computer.
LIMIT_MS = 300
# Under many requests at once, on this computer with one API process.
AT_ONCE = 20
REQUESTS = 200
LOADED_LIMIT_MS = 5_000
MORNING_LIMIT_SECONDS = 600
TITLES = ("Frontend Developer", "Backend Developer", "Data Engineer", "Product Designer")
STAGES = ("saved", "applied", "applied", "applied", "interview", "closed")


async def fill(settings: Settings, me: World) -> uuid.UUID:
    now = datetime.now(UTC)
    async with owner_session(settings) as db:
        from sqlalchemy import select

        source = (await db.scalars(select(Source.id).where(Source.kind == "greenhouse"))).one()
        companies = [uuid.uuid4() for _ in range(COMPANIES)]
        await db.execute(
            insert(Company),
            [
                {"id": each, "name": f"Volume {n}", "normalized_name": f"volume {n}"}
                for n, each in enumerate(companies)
            ],
        )
        await db.execute(
            insert(CompanyWatch),
            [{"user_id": me.user_id, "company_id": each} for each in companies],
        )
        jobs = [uuid.uuid4() for _ in range(JOBS)]
        await db.execute(
            insert(Job),
            [
                {
                    "id": job,
                    "company_id": companies[n % COMPANIES],
                    "source_id": source,
                    "external_id": f"volume-{n}",
                    "title": f"{TITLES[n % len(TITLES)]} {n}",
                    "normalized_title": f"{TITLES[n % len(TITLES)]} {n}".casefold(),
                    "description_text": DESCRIPTION * 3,
                    "content_hash": f"volume-{n}",
                    "fingerprint": f"volume-{n}",
                    "first_seen_at": now - timedelta(hours=n % 900),
                }
                for n, job in enumerate(jobs)
            ],
        )
        await db.execute(
            insert(TrustCheck),
            [
                {
                    "job_id": job,
                    "rules_version": rules.RULES_VERSION,
                    "level": "check" if n % 7 == 0 else "high",
                    "signals": [],
                }
                for n, job in enumerate(jobs)
            ],
        )
    await me.profile()
    async with owner_session(settings) as db:
        from sqlalchemy import select

        from app.db.models import ProfileVersion

        profile = (
            await db.scalars(select(ProfileVersion.id).where(ProfileVersion.user_id == me.user_id))
        ).first()
        await db.execute(
            insert(JobScore),
            [
                {
                    "user_id": me.user_id,
                    "job_id": job,
                    "profile_version_id": profile,
                    "prompt_version": "job_score@v1",
                    "input_hash": "volume",
                    "score": 40 + n % 60,
                    "reasons": [],
                    "scored_at": now,
                }
                for n, job in enumerate(jobs[:SCORED])
            ],
        )
        cards = []
        for n, job in enumerate(jobs[:APPLICATIONS]):
            stage = STAGES[n % len(STAGES)]
            sent = now - timedelta(days=1 + n % 60)
            cards.append(
                {
                    "user_id": me.user_id,
                    "job_id": job,
                    "stage": stage,
                    "applied_at": None if stage == "saved" else sent,
                    "stage_at": sent,
                    "closed_reason": "rejected" if stage == "closed" else None,
                    "rounds": [
                        {
                            "id": str(uuid.uuid4()),
                            "kind": "technical",
                            "date": (now + timedelta(days=n % 20)).date().isoformat(),
                            "time": "15:00",
                            "tz": "Asia/Kolkata",
                            "status": "scheduled",
                            "outcome": "",
                            "was": "",
                        }
                    ]
                    if stage == "interview"
                    else [],
                }
            )
        await db.execute(insert(Application), cards)
    async with owner_session(settings) as db:
        # As autovacuum would have done by now.
        for table in ("jobs", "job_scores", "trust_checks", "applications"):
            await db.execute(text(f"ANALYZE {table}"))
    return jobs[0]


@pytest.fixture
async def me(test_settings: Settings) -> AsyncIterator[World]:
    async with world(test_settings) as made:
        yield made


async def test_the_main_reads_stay_quick_with_a_lot_of_data(
    me: World, test_settings: Settings
) -> None:
    job = await fill(test_settings, me)
    reads: list[tuple[str, str, dict[str, Any]]] = [
        ("Today", "/api/brief/today", {}),
        ("Menu counts", "/api/counts", {}),
        ("Jobs, best match", "/api/jobs", {"sort": "match"}),
        ("Jobs, newest", "/api/jobs", {"sort": "newest"}),
        ("One job", f"/api/jobs/{job}", {}),
        ("Pipeline", "/api/applications", {}),
        ("Follow-ups", "/api/follow-ups", {}),
        ("Search", "/api/search", {"q": "developer"}),
        ("Coach", "/api/progress/coach", {}),
        ("Studio", "/api/documents", {}),
        ("Network", "/api/contacts", {}),
    ]
    slow = []
    for name, path, params in reads:
        # The first calls after filling the tables warm the database's memory; not counted.
        for _ in range(WARM_UP):
            await me.get(path, **params)
        taken = []
        for _ in range(TIMES):
            started = time.perf_counter()
            await me.get(path, **params)
            taken.append((time.perf_counter() - started) * 1000)
        p95 = statistics.quantiles(taken, n=20)[18]
        print(f"PERF {name}: median {statistics.median(taken):.0f} ms, p95 {p95:.0f} ms")
        if p95 > LIMIT_MS:
            slow.append(f"{name} {p95:.0f} ms")
    assert slow == []


async def test_many_requests_at_once_are_all_answered(me: World, test_settings: Settings) -> None:
    """Twenty at a time, as several open screens would send."""
    await fill(test_settings, me)
    paths = ("/api/brief/today", "/api/counts", "/api/jobs", "/api/applications")
    gate = asyncio.Semaphore(AT_ONCE)
    taken: list[float] = []
    failed: list[int] = []

    async def one(path: str) -> None:
        async with gate:
            started = time.perf_counter()
            response = await me.call("GET", path)
            taken.append((time.perf_counter() - started) * 1000)
            if response.status_code != 200:
                failed.append(response.status_code)

    began = time.perf_counter()
    await asyncio.gather(*(one(paths[n % len(paths)]) for n in range(REQUESTS)))
    seconds = time.perf_counter() - began
    p95 = statistics.quantiles(taken, n=20)[18]
    print(
        f"PERF {REQUESTS} requests, {AT_ONCE} at a time: {REQUESTS / seconds:.0f} a second, "
        f"median {statistics.median(taken):.0f} ms, p95 {p95:.0f} ms, {len(failed)} failed"
    )
    assert failed == []
    assert p95 < LOADED_LIMIT_MS


async def test_the_morning_run_with_a_lot_of_data(me: World, test_settings: Settings) -> None:
    await fill(test_settings, me)
    lines: list[str] = []

    began = time.perf_counter()
    status = await run_scheduled(
        with_ai(test_settings),
        "morning",
        boards=Boards(),
        transport=FakeTransport({"score": 50, "reasons": [], "missing_skills": []}),
        embedder=WordEmbedder(),
        say=lines.append,
        fetch_page=no_page,
    )
    seconds = time.perf_counter() - began

    print(f"PERF morning run with {JOBS} jobs: {seconds:.0f} s")
    assert status == 0, lines
    assert seconds < MORNING_LIMIT_SECONDS
