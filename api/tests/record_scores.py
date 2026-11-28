"""Records Groq's real answers to one scoring:  uv run python -m tests.record_scores

It sends ONLY the invented facts below and one recorded public job post, with identity
removed, using the key in api/.env. It uses a little of the free daily allowance. Never
point it at a real profile.
"""

import asyncio
import sys
import uuid

from app.ai.budget import Budget
from app.ai.cassettes import Recorder
from app.ai.gateway import Gateway
from app.ai.models import JOB_SCORE_A, JOB_SCORE_B
from app.ai.transport import GroqTransport, Transport
from app.ai.usage import Used
from app.config import ConfigError, Settings, load_settings
from app.core.errors import AppError
from app.core.loop import new_event_loop
from app.core.redis import create_redis
from app.db.models import ProfileVersion
from app.jobs.fetch import ADAPTERS
from app.jobs.normalize import JobDraft, normalize
from app.matching import quotes, score
from tests.record_ai import RECORDINGS, recording_settings, synthetic_identity
from tests.source_helpers import recorded

SOURCE = ("ashby", "atlan")
# An invented person, as in the synthetic resume.
FACTS: list[dict[str, object]] = [
    {"kind": "role", "value": "Frontend Developer"},
    {"kind": "experience_years", "value": "4 years"},
    {"kind": "skill", "value": "JavaScript"},
    {"kind": "skill", "value": "TypeScript"},
    {"kind": "skill", "value": "React"},
    {"kind": "skill", "value": "Next.js"},
    {"kind": "skill", "value": "Playwright"},
]
WANTED = (
    "Job titles: Frontend Developer, Software Engineer\n"
    "Places: Bengaluru, Remote (India)\nWays of working: remote, hybrid, onsite"
)


class _Recorded:
    async def get_json(self, url: str) -> object:
        return recorded(*SOURCE)


async def first_job() -> tuple[str, JobDraft]:
    postings = await ADAPTERS[SOURCE[0]].fetch(_Recorded(), SOURCE[1])
    for posting in postings:
        draft = normalize(posting, SOURCE[1])
        if draft is not None and len(draft.description_text.split()) >= score.SHORT_POST_WORDS:
            return SOURCE[1].title(), draft
    raise LookupError("no recorded job is long enough")


async def inputs() -> tuple[score._Posting, score._About]:
    company, draft = await first_job()
    text = "\n".join(
        [
            f"Title: {draft.title}",
            f"Company: {company}",
            f"Place: {draft.location_raw or 'not stated'}",
            f"Pay: {draft.salary_text or 'not stated'}",
            "Posted: not stated",
            "",
            draft.description_text[: score.JOB_CHARACTERS],
        ]
    )
    posting = score._Posting(
        job_id=uuid.UUID(int=1),
        title=draft.title,
        company=company,
        text=text,
        words=quotes.posting_words(
            draft.title, company, draft.location_raw, draft.salary_text, draft.description_text
        ),
        content_hash=draft.content_hash,
        outside=False,
    )
    about = score._About(
        profile=ProfileVersion(facts=FACTS),
        profile_text=score.profile_lines(FACTS),
        wanted_text=WANTED,
        titles=["Frontend Developer"],
        identity=synthetic_identity(),
        examples="None yet.",
        example_jobs=frozenset(),
    )
    return posting, about


async def score_it(gateway: Gateway) -> dict[str, object]:
    posting, about = await inputs()
    first = await score._pass(gateway, JOB_SCORE_A, posting, about)
    second = await score._pass(gateway, JOB_SCORE_B, posting, about)
    return score.combine(first, second, posting.words)


def gateway_for(transport: Transport, settings: Settings, redis: object) -> Gateway:
    async def no_usage(_model: str, _used: Used) -> None:
        return None

    return Gateway(transport, Budget(redis, settings), settings, no_usage)  # type: ignore[arg-type]


async def record() -> int:
    try:
        settings = recording_settings(load_settings())
    except ConfigError as error:
        print(error)
        return 1
    if settings.groq_api_key is None or settings.groq_zdr_confirmed_on is None:
        print("Fill in GROQ_API_KEY and GROQ_ZDR_CONFIRMED_ON in api/.env first.")
        return 1
    transport = GroqTransport(settings.groq_api_key.get_secret_value())
    recorder = Recorder(transport, RECORDINGS)
    redis = create_redis(settings.redis_url.get_secret_value())
    try:
        result = await score_it(gateway_for(recorder, settings, redis))
    except AppError as error:
        print(f"Not recorded: {error.code}. {error.message}")
        return 1
    finally:
        await transport.close()
        await redis.aclose()
    print(f"Recorded {len(recorder.written)} answer(s):")
    for path in recorder.written:
        print(f"  {path.name}")
    for key in ("score_a", "score_b", "score", "unsure", "model", "missing_skills"):
        print(f"  {key}: {result[key]}")
    for reason in result["reasons"]:  # type: ignore[attr-defined]
        print(f'  {reason["kind"]}: {reason["point"]} | "{reason["quote"][:90]}"')
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(record(), loop_factory=new_event_loop))
