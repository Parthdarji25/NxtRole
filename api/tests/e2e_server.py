"""Starts the API for the browser tests:  uv run python -m tests.e2e_server

It builds a new, empty database of its own (never the development one), creates the test
accounts named in the E2E_* variables, and serves the API on port 8100. Accounts whose name
starts with "pipeline-" get one application sent eight days ago, so that a follow-up is due.
Accounts whose name starts with "studio-" get an approved profile and one job with an
interview in two days, so that a pack and interview preparation can be made. Accounts whose
name starts with "ask-" get an application and a strong match at the same company, for Ask,
Network and Connections. Accounts whose name starts with "gmail-" get one application, for the
Gmail script.
AI is a stand-in with scripted answers, and job boards answer with recorded responses, so no
request leaves this computer. Uploads go to a temporary folder. Test code only.
"""

import asyncio
import json
import os
import secrets
import sys
import tempfile
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import uvicorn
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from psycopg import sql
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.transport import ChatReply, ChatRequest
from app.auth import passwords
from app.config import ConfigError, Settings, load_settings
from app.core.loop import new_event_loop
from app.core.redis import create_redis
from app.db.models import (
    Application,
    Company,
    File,
    Job,
    JobScore,
    ProfileVersion,
    Source,
    TrustCheck,
    User,
)
from app.db.roles import APP_ROLE
from app.db.session import create_engine, create_session_factory
from app.main import create_app
from app.setup_local import connect, ensure_login_role
from app.sources import safe_fetch
from app.sources.base import BoardNotFound
from app.sources.safe_fetch import Page
from app.trust.rules import RULES_VERSION
from tests.ai_helpers import SYNTHETIC_ANSWER, FakeTransport
from tests.matching_helpers import WordEmbedder
from tests.source_helpers import recorded

API_DIR = Path(__file__).resolve().parents[1]
PORT = 8100
ROLE = "nxtrole_app_e2e"
# Redis databases: 0 is development, 1 is pytest, 2 is this.
REDIS_NUMBER = 2


class RecordedBoards:
    """The one job board the browser tests know, answered from its recorded response."""

    async def get_json(self, url: str) -> Any:
        if "greenhouse.io/v1/boards/groww/" in url:
            return recorded("greenhouse", "groww")
        raise BoardNotFound


async def no_page(url: str) -> Page:
    """Web pages: the address is checked as usual, then nothing is fetched."""
    safe_fetch.check_url(url)
    raise safe_fetch.fetch_failed()


# What the stand-in AI answers, by the prompt it is asked with.
ANSWERS: dict[str, dict[str, Any]] = {
    "follow_up": {
        "subject": "Following up on my application",
        "body": "Hi [Recipient],\n\nI applied for the role and wanted to ask if there is news."
        "\n\nThanks,\n[Your name]",
    },
    "offer_clauses": {
        "clauses": [
            {
                "name": "Notice period",
                "quote": "Notice period: 90 days.",
                "plain": "Leaving takes three months. Ask whether it can be shorter.",
                "ask_hr": True,
            }
        ],
        "questions": ["Can the notice period be 60 days?"],
    },
    "interview_answers": {
        "answers": [
            {
                "number": 1,
                "topic": "Event loop",
                "better": "It runs one task, then every microtask, before the next task.",
                "improve": "Name tasks and microtasks.",
            }
        ]
    },
    "pack_write": {
        "bullets": [
            {"text": "Built web pages with React and TypeScript.", "facts": ["f2", "f3"]},
            {"text": "Worked as a Frontend Developer for 4 years.", "facts": ["f1", "f4"]},
        ],
        "note": "I build web pages with React and would like to help your team.",
        "why_role": "The role matches my React work.",
    },
    "pack_judge": {
        "verdicts": [{"number": n, "supported": True, "reason": ""} for n in range(1, 5)]
    },
    "company_summary": {"what": "", "quote": "", "questions": []},
    "draft": {
        "subject": "Application for the role",
        "body": "Hello [Recipient],\n\nI build web pages with React and would like to talk."
        "\n\n[Your name]",
    },
    "predict_questions": {
        "questions": [
            {
                "question": "How would you build a checkout screen?",
                "why": "The post is about checkout",
                "quote": "Own the checkout flow.",
            }
        ]
    },
    "mock_feedback": {
        "rating": "ok",
        "heard": "Clear and to the point.",
        "improve": "End with what changed because of your work.",
        "better": "I build web pages with React. [Your example]",
    },
}

ANSWERS["referral"] = {
    "message": "Hi {name},\n\nI build web pages with React and saw the role at your company. "
    "Would you be open to referring me?\n\n[Your name]"
}


def ask_plan(user: str) -> dict[str, str]:
    """Looks at the pipeline once; then suggests a note when asked for one; then answers."""
    empty = {"query": "", "id": "", "change": "", "value": "", "date": "", "time": ""}
    question = user.split("The question:")[1].split("Results so far:")[0]
    if "Nothing has been looked up." in user:
        return {"tool": "pipeline"} | empty
    if "note" in question and "A change now waits" not in user:
        return (
            {"tool": "propose"}
            | empty
            | {
                "change": "add_note",
                "id": "A1",
                "value": "Call back on Monday",
            }
        )
    return {"tool": "answer"} | empty


def ask_answer(user: str) -> str:
    if "A change now waits" in user:
        return "I suggest adding the note. Nothing changes until you approve it."
    return "You have one application, and it is waiting for a reply [S2]."


STUDIO_FACTS = [
    {"fact_id": "f1", "kind": "role", "value": "Frontend Developer", "source": "you"},
    {"fact_id": "f2", "kind": "skill", "value": "React", "source": "you"},
    {"fact_id": "f3", "kind": "skill", "value": "TypeScript", "source": "you"},
    {"fact_id": "f4", "kind": "experience_years", "value": "4 years", "source": "you"},
]


class ScriptedAI(FakeTransport):
    """Answers by prompt; anything else gets the answer about the synthetic resume."""

    async def complete(self, request: ChatRequest) -> ChatReply:
        name = request.prompt.split("@")[0]
        if name == "ask_answer":
            return ChatReply(content=ask_answer(request.user), tokens_in=100, tokens_out=50)
        answer = ask_plan(request.user) if name == "ask_plan" else ANSWERS.get(name)
        if answer is None:
            return await super().complete(request)
        return ChatReply(content=json.dumps(answer), tokens_in=100, tokens_out=50)


async def quiet_application(session: AsyncSession, user_id: uuid.UUID, name: str) -> None:
    """One application sent eight days ago, to a made-up company of the test database."""
    source = (await session.scalars(select(Source.id).where(Source.kind == "manual"))).one()
    company = Company(name=f"Quiet {name}", normalized_name=f"quiet {name}")
    session.add(company)
    await session.flush()
    job = Job(
        company_id=company.id,
        source_id=source,
        external_id=name,
        added_by_user_id=user_id,
        title="Frontend Developer",
        normalized_title="frontend developer",
        content_hash=name,
        fingerprint=name,
    )
    session.add(job)
    await session.flush()
    sent = datetime.now(UTC) - timedelta(days=8)
    session.add(
        Application(user_id=user_id, job_id=job.id, stage="applied", applied_at=sent, stage_at=sent)
    )


async def studio_account(session: AsyncSession, user_id: uuid.UUID, name: str) -> None:
    """An approved profile, and a job of a made-up company with an interview in two days."""
    resume = File(
        user_id=user_id,
        kind="resume",
        storage_path=name,
        original_name="resume.pdf",
        content_type="application/pdf",
        size_bytes=1,
        hidden_identity={"name": "Test Person", "emails": [f"{name}@example.com"]},
    )
    session.add(resume)
    await session.flush()
    now = datetime.now(UTC)
    session.add(
        ProfileVersion(
            user_id=user_id,
            version_no=1,
            status="approved",
            facts=STUDIO_FACTS,
            source_file_id=resume.id,
            approved_at=now,
        )
    )
    source = (await session.scalars(select(Source.id).where(Source.kind == "manual"))).one()
    company = Company(name=f"Desk {name}", normalized_name=f"desk {name}")
    session.add(company)
    await session.flush()
    job = Job(
        company_id=company.id,
        source_id=source,
        external_id=name,
        added_by_user_id=user_id,
        title="Checkout Developer",
        normalized_title="checkout developer",
        description_text="We build with React and TypeScript. Own the checkout flow.",
        content_hash=name,
        fingerprint=name,
    )
    session.add(job)
    await session.flush()
    interview = {
        "id": str(uuid.uuid4()),
        "kind": "technical",
        "date": (now + timedelta(days=2)).date().isoformat(),
        "time": "15:00",
        "tz": "Asia/Kolkata",
        "status": "scheduled",
        "outcome": "",
        "was": "",
    }
    session.add(
        Application(
            user_id=user_id,
            job_id=job.id,
            stage="interview",
            applied_at=now - timedelta(days=5),
            stage_at=now,
            rounds=[interview],
        )
    )


async def ask_account(session: AsyncSession, user_id: uuid.UUID, name: str) -> None:
    """An application sent three days ago and a strong match at the same made-up company."""
    resume = File(
        user_id=user_id,
        kind="resume",
        storage_path=name,
        original_name="resume.pdf",
        content_type="application/pdf",
        size_bytes=1,
        hidden_identity={"name": "Test Person", "emails": [f"{name}@example.com"]},
    )
    session.add(resume)
    await session.flush()
    now = datetime.now(UTC)
    profile = ProfileVersion(
        user_id=user_id,
        version_no=1,
        status="approved",
        facts=STUDIO_FACTS,
        source_file_id=resume.id,
        approved_at=now,
    )
    session.add(profile)
    source = (await session.scalars(select(Source.id).where(Source.kind == "manual"))).one()
    company = Company(name=f"Desk {name}", normalized_name=f"desk {name}")
    session.add(company)
    await session.flush()
    jobs = [
        Job(
            company_id=company.id,
            source_id=source,
            external_id=f"{name}-{number}",
            added_by_user_id=user_id,
            title=title,
            normalized_title=title.casefold(),
            description_text="We build with React and TypeScript.",
            content_hash=f"{name}-{number}",
            fingerprint=f"{name}-{number}",
        )
        for number, title in enumerate(("Platform Developer", "React Developer"))
    ]
    session.add_all(jobs)
    await session.flush()
    applied, match = jobs
    session.add(
        Application(
            user_id=user_id,
            job_id=applied.id,
            stage="applied",
            applied_at=now - timedelta(days=3),
            stage_at=now - timedelta(days=3),
        )
    )
    session.add(TrustCheck(job_id=match.id, rules_version=RULES_VERSION, level="high", signals=[]))
    session.add(
        JobScore(
            user_id=user_id,
            job_id=match.id,
            profile_version_id=profile.id,
            prompt_version="job_score@v1",
            input_hash="e2e",
            score=90,
            reasons=[],
            scored_at=now,
        )
    )


def prepare(storage: Path) -> Settings:
    base = load_settings()
    if base.test_database_url is None or base.test_redis_url is None:
        raise ConfigError("The browser tests need TEST_DATABASE_URL and TEST_REDIS_URL.")
    tests_url = make_url(base.test_database_url.get_secret_value())
    if not str(tests_url.database).endswith("_test"):
        raise ConfigError("TEST_DATABASE_URL must point to a database whose name ends in _test.")
    name = f"{str(tests_url.database).removesuffix('_test')}_e2e_test"
    owner = tests_url.set(database=name)

    # PostgreSQL's own "postgres" database always exists, so it is used to create ours.
    with connect(tests_url.set(database="postgres")) as connection:
        database = sql.Identifier(name)
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(database))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(database))

    config = Config(str(API_DIR / "alembic.ini"))
    config.attributes["database_url"] = owner.render_as_string(hide_password=False)
    command.upgrade(config, "head")

    password = secrets.token_hex(24)
    ensure_login_role(owner, ROLE, password)
    with connect(owner) as connection:
        connection.execute(
            sql.SQL("GRANT {} TO {}").format(sql.Identifier(APP_ROLE), sql.Identifier(ROLE))
        )

    redis_url = make_url(base.test_redis_url.get_secret_value()).set(database=str(REDIS_NUMBER))
    app_url = owner.set(username=ROLE, password=password)
    return Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
        database_url=SecretStr(app_url.render_as_string(hide_password=False)),
        migration_database_url=SecretStr(owner.render_as_string(hide_password=False)),
        redis_url=SecretStr(redis_url.render_as_string(hide_password=False)),
        jwt_secret=SecretStr(secrets.token_urlsafe(48)),
        # Every browser test signs in, all from this computer.
        login_rate_per_minute=10_000,
        storage_dir=storage,
        # The stand-in AI needs no real key; these switch the AI features on.
        groq_api_key=SecretStr("browser-tests-only"),
        groq_zdr_confirmed_on=date(2026, 11, 1),
        app_encryption_key=SecretStr(Fernet.generate_key().decode()),
        public_url="http://127.0.0.1:3100",
        ai_requests_per_minute=10_000,
        ai_requests_per_day=100_000,
        ai_tokens_per_minute=10_000_000,
        ai_tokens_per_day=100_000_000,
    )


async def seed(settings: Settings) -> None:
    redis = create_redis(settings.redis_url.get_secret_value())
    await redis.flushdb()
    await redis.aclose()

    password = os.environ["E2E_PASSWORD"]
    code = os.environ["E2E_RECOVERY_CODE"]
    engine = create_engine(settings.require_migration_database_url())
    async with create_session_factory(engine).begin() as session:
        for email in json.loads(os.environ["E2E_EMAILS"]):
            user = User(
                email=email,
                password_hash=await passwords.hash_password(password),
                recovery_code_hash=await passwords.hash_recovery_code(code),
            )
            session.add(user)
            if email.startswith(("pipeline-", "gmail-")):
                await session.flush()
                await quiet_application(session, user.id, email.split("@")[0])
            if email.startswith("studio-"):
                await session.flush()
                await studio_account(session, user.id, email.split("@")[0])
            if email.startswith("ask-"):
                await session.flush()
                await ask_account(session, user.id, email.split("@")[0])
    await engine.dispose()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="nxtrole-e2e-") as storage:
        try:
            settings = prepare(Path(storage))
        except ConfigError as error:
            print(error, file=sys.stderr)
            return 1
        asyncio.run(seed(settings), loop_factory=new_event_loop)
        uvicorn.run(
            create_app(
                settings,
                ai_transport=ScriptedAI(SYNTHETIC_ANSWER),
                source_client=RecordedBoards(),
                fetch_page=no_page,
                embedder=WordEmbedder(),
            ),
            host="127.0.0.1",
            port=PORT,
            loop="app.core.loop:new_event_loop",
            log_config=None,
            access_log=False,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
