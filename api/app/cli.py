"""Command-line tools:  uv run python -m app.cli <command>   (--help lists them)."""

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable, Coroutine
from pathlib import Path
from typing import Any

import httpx
import psycopg
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.ai.check import check_ai
from app.auth import admin
from app.config import ENV_FILE, SETUP_HINT, ConfigError, Settings, load_settings
from app.core.errors import AppError
from app.core.loop import new_event_loop
from app.core.redis import create_redis
from app.db.session import create_engine
from app.files.storage import storage_for
from app.files.supabase import SupabaseStorage
from app.health.service import CHECK_TIMEOUT_SECONDS, ping_redis
from app.jobs.command import fetch_jobs
from app.jobs.fetch import ADAPTERS
from app.matching.command import score_now
from app.notify.push import new_keys
from app.setup_local import setup_local
from app.worker.command import run_scheduled

CONTAINER_HINT = (
    "Are the containers running? From the repository root run:  wsl docker compose up -d\n"
    "         Then check them:  wsl docker compose ps   (see README, 'Troubleshooting')"
)


def describe_url(url: str) -> str:
    """Host, port and database only. The user name and password are never shown."""
    parsed = make_url(url)
    location = f"{parsed.host}:{parsed.port}"
    return f"{location}/{parsed.database}" if parsed.database else location


async def check_database(settings: Settings) -> str:
    engine = create_engine(
        settings.database_url.get_secret_value(), pooled=settings.database_pooled
    )
    try:
        async with engine.connect() as connection:
            version = await connection.scalar(text("SHOW server_version"))
            vector = await connection.scalar(
                text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            )
    finally:
        await engine.dispose()
    if vector is None:
        raise RuntimeError("connected, but migrations have not run: uv run alembic upgrade head")
    return f"PostgreSQL {version.split()[0]}, pgvector {vector}"


async def check_database_user(settings: Settings) -> str:
    """The API's own user must not be able to skip row-level security (D-039)."""
    engine = create_engine(
        settings.database_url.get_secret_value(), pooled=settings.database_pooled
    )
    try:
        async with engine.connect() as connection:
            unlimited = await connection.scalar(
                text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
    finally:
        await engine.dispose()
    if unlimited:
        raise RuntimeError(f"DATABASE_URL uses an unlimited database user. {SETUP_HINT}")
    return "limited, as it should be"


async def check_redis(settings: Settings) -> str:
    redis = create_redis(settings.redis_url.get_secret_value())
    try:
        await ping_redis(redis)
    finally:
        await redis.aclose()
    return "reachable"


def production_problems(settings: Settings) -> list[str]:
    """What must be true on a public host (docs/DEPLOYMENT.md). Values are never shown."""
    database = make_url(settings.database_url.get_secret_value())
    here = ("localhost", "127.0.0.1")
    groq_unconfirmed = settings.groq_api_key is not None and not settings.groq_zdr_confirmed_on
    rules = (
        (database.host in here, "DATABASE_URL points to this computer."),
        (
            database.query.get("sslmode") not in ("require", "verify-ca", "verify-full"),
            "DATABASE_URL must end with ?sslmode=require, so that the connection is encrypted.",
        ),
        (
            database.port == 6543 and not settings.database_pooled,
            "DATABASE_URL uses the transaction pooler: set DATABASE_POOLED=true.",
        ),
        (
            not settings.redis_url.get_secret_value().startswith("rediss://"),
            "REDIS_URL must start with rediss:// (encrypted).",
        ),
        (
            not settings.public_url.startswith("https://"),
            "PUBLIC_URL must be the https address of NxtRole.",
        ),
        (settings.jwt_secret is None, "JWT_SECRET is missing."),
        (settings.app_encryption_key is None, "APP_ENCRYPTION_KEY is missing."),
        (
            settings.storage_backend != "supabase",
            "STORAGE_BACKEND must be supabase: a host's own disk is not kept.",
        ),
        (
            settings.trusted_proxy_count < 1,
            "TRUSTED_PROXY_COUNT must count the host's forwarding servers (measure it).",
        ),
        (groq_unconfirmed, "GROQ_ZDR_CONFIRMED_ON is missing: AI would stay off."),
        (
            not (settings.vapid_public_key and settings.vapid_private_key),
            "The VAPID_ keys are missing: phone alerts would be off.",
        ),
        (settings.log_level == "DEBUG", "LOG_LEVEL must not be DEBUG."),
    )
    return [message for wrong, message in rules if wrong]


async def check_storage(settings: Settings) -> str:
    if settings.storage_backend == "supabase":
        store = storage_for(settings)
        assert isinstance(store, SupabaseStorage)  # noqa: S101  (chosen above)
        try:
            await store.list("nxtrole-check")
        except AppError as error:
            raise RuntimeError(
                f"the bucket {settings.storage_bucket} did not answer: check SUPABASE_URL, "
                "SUPABASE_SECRET_KEY and that the bucket exists"
            ) from error
        return f"the private bucket {settings.storage_bucket} answers"
    folder = settings.storage_dir

    def write() -> None:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".write-check"
        probe.write_bytes(b"ok")
        probe.unlink()

    try:
        await asyncio.to_thread(write)
    except OSError:
        raise RuntimeError(f"uploads cannot be written to {folder}") from None
    return "writable"


async def check_langfuse(settings: Settings) -> str:
    async with httpx.AsyncClient(timeout=CHECK_TIMEOUT_SECONDS) as client:
        response = await client.get(f"{settings.langfuse_host}/api/public/health")
    if response.status_code >= 300:
        raise RuntimeError(f"{settings.langfuse_host} answered {response.status_code}")
    return "reachable"


def features(settings: Settings) -> list[tuple[str, str]]:
    """What is switched on, and what to set for what is off. Values are never shown."""
    push = settings.vapid_public_key and settings.vapid_private_key and settings.vapid_subject
    google = settings.google_oauth_client_id and settings.google_oauth_client_secret
    trace = settings.langfuse_public_key and settings.langfuse_secret_key
    if settings.groq_api_key is None:
        ai = "off: set GROQ_API_KEY"
    elif settings.groq_zdr_confirmed_on is None:
        ai = "off for personal data: turn on Zero Data Retention, set GROQ_ZDR_CONFIRMED_ON"
    else:
        ai = "on (check with: uv run python -m app.cli check-ai)"
    if settings.app_encryption_key is None:
        gmail = f"off: APP_ENCRYPTION_KEY is missing. {SETUP_HINT}"
    elif settings.public_url.startswith("http://"):
        gmail = "ready, but Google cannot reach this computer: it works once deployed"
    else:
        gmail = f"on: the script posts to {settings.public_url}"
    calendar = (
        "on"
        if google and settings.app_encryption_key
        else "off: set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET"
    )
    return [
        ("AI", ai),
        ("Phone alerts", "on" if push else "off: set the three VAPID_ settings"),
        ("Gmail script", gmail),
        ("Google Calendar", calendar),
        ("Error reports", "on" if settings.sentry_dsn else "off (optional): set SENTRY_DSN"),
        ("AI tracing", "on" if trace else "off (optional): set the LANGFUSE_ keys"),
    ]


async def run_check(
    name: str, check: Callable[[Settings], Awaitable[str]], settings: Settings
) -> bool:
    try:
        detail = await asyncio.wait_for(check(settings), timeout=CHECK_TIMEOUT_SECONDS + 2)
    except RuntimeError as error:
        print(f"  [FAIL] {name}: {error}")
        return False
    except Exception as error:
        # Only the error type is shown: driver messages can include connection details.
        print(f"  [FAIL] {name}: could not connect ({type(error).__name__}).")
        print(f"         {CONTAINER_HINT}")
        return False
    print(f"  [ OK ] {name}: {detail}")
    return True


async def check_config(env_file: Path | None = ENV_FILE) -> int:
    try:
        settings = load_settings(env_file)
    except ConfigError as error:
        print(error)
        return 1

    database_url = settings.database_url.get_secret_value()
    redis_url = settings.redis_url.get_secret_value()
    print(f"Settings (from {env_file.name if env_file else 'the environment'})")
    print(f"  APP_ENV       = {settings.app_env}")
    print(f"  LOG_LEVEL     = {settings.log_level}")
    print(f"  DATABASE_URL  = set (hidden), points to {describe_url(database_url)}")
    print(f"  REDIS_URL     = set (hidden), points to {describe_url(redis_url)}")
    for name, secret in (
        ("MIGRATION_DATABASE_URL", settings.migration_database_url),
        ("JWT_SECRET", settings.jwt_secret),
        ("GROQ_API_KEY", settings.groq_api_key),
    ):
        print(f"  {name} = {'set (hidden)' if secret else 'MISSING'}")
    for name, value in (
        ("TEST_DATABASE_URL", settings.test_database_url),
        ("TEST_REDIS_URL", settings.test_redis_url),
    ):
        state = "set (hidden)" if value else "not set (only needed to run tests)"
        print(f"  {name} = {state}")

    print("Features")
    for feature, state in features(settings):
        print(f"  {feature}: {state}")

    problems = production_problems(settings) if settings.app_env == "production" else []
    if settings.app_env == "production":
        print("Production")
        for problem in problems:
            print(f"  [FAIL] {problem}")
        if not problems:
            print("  [ OK ] the settings suit a public host")

    print("Connections")
    results = [
        await run_check("database", check_database, settings),
        await run_check("redis", check_redis, settings),
    ]
    if results[0]:
        results.append(await run_check("database user", check_database_user, settings))
    results.append(await run_check("file storage", check_storage, settings))
    if settings.langfuse_public_key and settings.langfuse_secret_key:
        results.append(await run_check("langfuse", check_langfuse, settings))
    if settings.jwt_secret is None or settings.migration_database_url is None:
        print(f"  [FAIL] sign-in settings are missing. {SETUP_HINT}")
        results.append(False)
    if all(results) and not problems:
        print("All checks passed.")
        return 0
    print("Some checks failed.")
    return 1


def run_setup_local(env_file: Path = ENV_FILE) -> int:
    try:
        done = setup_local(env_file)
    except ConfigError as error:
        print(error)
        return 1
    except psycopg.Error as error:
        # Only the error type is shown: driver messages can include connection details.
        print(f"The database could not be changed ({type(error).__name__}).")
        print(f"         {CONTAINER_HINT}")
        return 1
    for line in done:
        print(f"  [ OK ] {line}")
    print("Next:  uv run alembic upgrade head")
    return 0


def run_check_ai(env_file: Path = ENV_FILE) -> int:
    try:
        settings = load_settings(env_file)
    except ConfigError as error:
        print(error)
        return 1
    return asyncio.run(check_ai(settings), loop_factory=new_event_loop)


def print_new_keys() -> int:
    """Shown once in this terminal; nothing is saved or sent."""
    public, private = new_keys()
    print("Put these two lines in api/.env, then restart the API:")
    print(f"VAPID_PUBLIC_KEY={public}")
    print(f"VAPID_PRIVATE_KEY={private}")
    print("Keep the private key secret. New keys switch off alerts on devices already set up.")
    return 0


def run_database_command(
    command: str,
    session_id: str | None = None,
    source: str | None = None,
    limit: int | None = None,
    kind: str | None = None,
    production: bool = False,
) -> int:
    """The commands that work on the database, with one set of plain error messages."""
    try:
        settings = load_settings()
        terminal = admin.Terminal()
        actions: dict[str, Callable[[], Coroutine[Any, Any, int | None]]] = {
            "create-owner": lambda: admin.create_owner(settings, terminal),
            "reset-password": lambda: admin.reset_password(settings, terminal),
            "list-sessions": lambda: admin.list_sessions(settings, terminal),
            "revoke-sessions": lambda: admin.revoke_sessions(settings, terminal, session_id),
            "fetch-jobs": lambda: fetch_jobs(settings, source),
            "score": lambda: score_now(settings, limit),
            "run": lambda: run_scheduled(
                settings, "radar" if kind == "radar" else "morning", production=production
            ),
        }
        outcome = asyncio.run(actions[command](), loop_factory=new_event_loop)
    except (ConfigError, admin.CommandError) as error:
        print(error)
        return 1
    except ProgrammingError:
        print("The database tables are missing. Run:  uv run alembic upgrade head")
        return 1
    except OperationalError as error:
        print(f"The database could not be reached ({type(error).__name__}).")
        print(f"         {CONTAINER_HINT}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Nothing was changed.")
        return 1
    return outcome or 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli", description="NxtRole command-line tools.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-config", help="show settings and test the database and Redis")
    commands.add_parser(
        "setup-local", help="create the app's database user and signing secret on this computer"
    )
    commands.add_parser("check-ai", help="test the Groq key and the chosen models")
    commands.add_parser("create-owner", help="create your account (asks in the terminal)")
    commands.add_parser("reset-password", help="set a new password and recovery code")
    commands.add_parser("list-sessions", help="show the devices that are signed in")
    revoke = commands.add_parser("revoke-sessions", help="sign out devices")
    revoke.add_argument("--session", help="only this one (the id shown by list-sessions)")
    fetch = commands.add_parser("fetch-jobs", help="read the watched companies' job boards now")
    fetch.add_argument("--source", choices=sorted(ADAPTERS), help="only this source")
    score = commands.add_parser("score", help="score the best jobs with AI now")
    score.add_argument(
        "--limit", type=int, choices=range(1, 101), metavar="1-100", help="the most jobs to score"
    )
    scheduled = commands.add_parser("run", help="one scheduled run: morning brief or radar")
    scheduled.add_argument("kind", choices=["morning", "radar"])
    scheduled.add_argument(
        "--production", action="store_true", help="allow running against production"
    )
    commands.add_parser("generate-vapid", help="make new phone alert keys to put in api/.env")
    args = parser.parse_args(argv)

    if args.command == "check-config":
        return asyncio.run(check_config(), loop_factory=new_event_loop)
    if args.command == "setup-local":
        return run_setup_local()
    if args.command == "check-ai":
        return run_check_ai()
    if args.command == "generate-vapid":
        return print_new_keys()
    return run_database_command(
        args.command,
        getattr(args, "session", None),
        getattr(args, "source", None),
        getattr(args, "limit", None),
        getattr(args, "kind", None),
        getattr(args, "production", False),
    )


if __name__ == "__main__":
    sys.exit(main())
