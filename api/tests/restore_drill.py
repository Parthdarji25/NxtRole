"""Practises a backup and a restore on this computer:  uv run python -m tests.restore_drill

It fills the TEST database with a few made-up rows, backs it up with scripts/backup.sh,
restores the encrypted file into a new database with scripts/restore.sh, compares every
table's row count, and removes what it made. The development database is never touched.
Needs the containers running (Docker inside WSL on Windows).
"""

import asyncio
import secrets
import shlex
import subprocess
import sys
from pathlib import Path

from alembic import command as alembic
from alembic.config import Config
from psycopg import sql
from sqlalchemy.engine import URL, make_url

from app.config import load_settings
from app.core.loop import new_event_loop
from app.setup_local import connect
from tests.integration.factories import one_row_in_every_table

API_DIR = Path(__file__).resolve().parents[1]
ROOT = API_DIR.parent
DOCKER = ["wsl", "docker"] if sys.platform == "win32" else ["docker"]
RESTORED = "nxtrole_restore_test"
COUNT = (
    "SELECT table_schema || '.' || table_name, (xpath('/row/c/text()', query_to_xml("
    "format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, ''))"
    ")[1]::text::bigint FROM information_schema.tables "
    "WHERE table_schema IN ('public', 'langgraph') ORDER BY 1"
)


def docker(*arguments: str, script: str | None = None) -> str:
    done = subprocess.run(  # noqa: S603  (our own fixed commands)
        [*DOCKER, *arguments],
        # Bytes, so that Windows does not add its own line endings to the script.
        input=script.encode() if script is not None else None,
        capture_output=True,
        cwd=ROOT,
        check=False,
    )
    if done.returncode != 0:
        # The scripts never print an address.
        problem = done.stderr.decode("utf-8", "replace").strip()[-2_000:]
        raise RuntimeError(problem or "docker failed")
    return done.stdout.decode("utf-8", "replace")


def in_wsl(path: Path) -> str:
    if sys.platform != "win32":
        return str(path)
    drive, rest = path.drive.rstrip(":").lower(), path.as_posix().split(":", 1)[1]
    return f"/mnt/{drive}{rest}"


def counts(url: URL) -> dict[str, int]:
    with connect(url) as connection:
        return {str(name): int(rows) for name, rows in connection.execute(COUNT).fetchall()}


def database(owner: URL, statement: str) -> None:
    with connect(owner.set(database="postgres")) as connection:
        connection.autocommit = True
        connection.execute(sql.SQL(statement).format(sql.Identifier(RESTORED)))


def migrate(owner: URL) -> None:
    """Brings the TEST database up to date. The address must be given through
    `attributes`: without it, migrations use the development database in api/.env."""
    config = Config(str(API_DIR / "alembic.ini"))
    config.attributes["database_url"] = owner.render_as_string(hide_password=False)
    alembic.upgrade(config, "head")


async def fill() -> None:
    settings = load_settings()
    assert settings.test_database_url is not None
    seeded = settings.model_copy(update={"migration_database_url": settings.test_database_url})
    for number in range(2):
        await one_row_in_every_table(seeded, f"drill-{number}-{secrets.token_hex(4)}@example.com")


def main() -> int:
    settings = load_settings()
    if settings.test_database_url is None:
        print("TEST_DATABASE_URL is needed (see api/.env.example).")
        return 1
    owner = make_url(settings.test_database_url.get_secret_value())
    if not str(owner.database).endswith("_test"):
        print("TEST_DATABASE_URL must point to a database whose name ends in _test.")
        return 1

    migrate(owner)
    asyncio.run(fill(), loop_factory=new_event_loop)
    before = counts(owner)

    database(owner, "DROP DATABASE IF EXISTS {} WITH (FORCE)")
    database(owner, "CREATE DATABASE {}")
    container = docker("compose", "ps", "-q", "postgres").strip()
    # Inside the database's own network, where it answers on its usual port.
    inside = owner.set(drivername="postgresql", host="127.0.0.1", port=5432)
    source = inside.render_as_string(hide_password=False)
    target = inside.set(database=RESTORED).render_as_string(hide_password=False)
    script = f"""set -eu
apk add --quiet --no-cache age
age-keygen -o /tmp/key.txt 2>/dev/null
export BACKUP_AGE_RECIPIENT=$(age-keygen -y /tmp/key.txt)
export BACKUP_DATABASE_URL={shlex.quote(source)}
export RESTORE_DATABASE_URL={shlex.quote(target)}
export BACKUP_AGE_KEY_FILE=/tmp/key.txt
sh /scripts/backup.sh /tmp/drill.dump.age
head -c 21 /tmp/drill.dump.age; echo
sh /scripts/restore.sh /tmp/drill.dump.age
sh /scripts/restore.sh /tmp/drill.dump.age 2>&1 && exit 9 || echo "A second restore was refused."
"""
    try:
        # The script goes in on standard input, so no password appears in a command line.
        output = docker(
            "run",
            "--rm",
            "-i",
            "--network",
            f"container:{container}",
            "-v",
            f"{in_wsl(ROOT / 'scripts')}:/scripts:ro",
            "postgres:17-alpine",
            "sh",
            "-s",
            script=script,
        )
        print(output.strip())
        after = counts(owner.set(database=RESTORED))
    finally:
        database(owner, "DROP DATABASE IF EXISTS {} WITH (FORCE)")

    different = {name for name in before | after if before.get(name) != after.get(name)}
    rows = sum(before.values())
    if different:
        print(f"FAILED: these tables differ: {', '.join(sorted(different))}")
        return 1
    print(f"Restore verified: {len(before)} tables, {rows} rows, the same in both.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
