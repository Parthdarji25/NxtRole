"""The script's key, its signature, and the script itself (D-035, D-066).

The key is shown once, inside the script. The database keeps it encrypted, because the
signature of every request must be checked. A new key switches the old one off at once.
"""

import hashlib
import hmac
import json
import secrets
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.applications import board
from app.applications import service as pipeline
from app.config import Settings
from app.core.errors import AppError
from app.integrations import secrets as vault
from app.integrations.models import IntegrationKey

KIND = "gmail_script"
# A request older than this is refused, so that a recorded one cannot be sent again.
MOST_AGE_SECONDS = 300
# The scopes the script asks Google for: reading mail, calling NxtRole, and its timer.
SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/script.external_request",
    "https://www.googleapis.com/auth/script.scriptapp",
)
TEMPLATE = Path(__file__).with_name("script_template.gs")
ALERT_SENDERS = ("linkedin.com", "naukri.com", "instahyre.com")
MOST_COMPANIES = 25


def manifest() -> str:
    return json.dumps(
        {
            "timeZone": "Asia/Kolkata",
            "exceptionLogging": "STACKDRIVER",
            "runtimeVersion": "V8",
            "oauthScopes": list(SCOPES),
            "dependencies": {
                "enabledAdvancedServices": [
                    {"userSymbol": "Gmail", "serviceId": "gmail", "version": "v1"}
                ]
            },
        },
        indent=2,
    )


def script(settings: Settings, key_id: str, secret: str) -> str:
    return (
        TEMPLATE.read_text(encoding="utf-8")
        .replace("{{url}}", settings.public_url)
        .replace("{{key_id}}", key_id)
        .replace("{{secret}}", secret)
    )


async def live(db: AsyncSession, user_id: uuid.UUID) -> IntegrationKey | None:
    statement = select(IntegrationKey).where(
        IntegrationKey.user_id == user_id,
        IntegrationKey.kind == KIND,
        IntegrationKey.revoked_at.is_(None),
    )
    return (await db.scalars(statement)).first()


async def revoke(db: AsyncSession, user_id: uuid.UUID) -> bool:
    done = await db.execute(
        update(IntegrationKey)
        .where(IntegrationKey.user_id == user_id, IntegrationKey.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
        .returning(IntegrationKey.id)
    )
    return done.first() is not None


async def new(db: AsyncSession, settings: Settings, user_id: uuid.UUID) -> str:
    """Makes a key, switches off any earlier one, and returns the script holding it."""
    key_id = f"gk_{secrets.token_hex(8)}"
    secret = secrets.token_urlsafe(32)
    encrypted = vault.encrypt(settings, secret)
    await revoke(db, user_id)
    db.add(IntegrationKey(user_id=user_id, kind=KIND, key_id=key_id, secret_encrypted=encrypted))
    await db.flush()
    return script(settings, key_id, secret)


def signature(secret: str, time: str, body: bytes) -> str:
    return hmac.new(secret.encode(), time.encode() + b"." + body, hashlib.sha256).hexdigest()


def _refused(code: str, message: str) -> AppError:
    return AppError(code, message, 401)


async def verify(
    sessions: async_sessionmaker[AsyncSession],
    settings: Settings,
    key_id: str,
    time: str,
    signed: str,
    body: bytes,
    now: datetime,
) -> tuple[uuid.UUID, uuid.UUID]:
    """The key's row and owner. Refuses a stale, unsigned or switched-off request."""
    if not time.isdigit() or abs(now.timestamp() - int(time)) > MOST_AGE_SECONDS:
        raise _refused("stale_timestamp", "The request is too old, or the clock is wrong.")
    wrong = _refused("invalid_signature", "The signature is not valid. Use the newest script.")
    if not key_id or len(key_id) > 40:
        raise wrong
    async with sessions.begin() as db:
        found = (
            await db.execute(
                text("SELECT key_row, owner_id, secret_encrypted FROM gmail_key(:wanted)"),
                {"wanted": key_id},
            )
        ).first()
    if found is None:
        raise wrong
    expected = signature(vault.decrypt(settings, found.secret_encrypted), time, body)
    # Compared in constant time, so the answer does not leak how much matched.
    if not hmac.compare_digest(expected, signed.strip().lower()):
        raise wrong
    return found.key_row, found.owner_id


def _quoted(name: str) -> str:
    return '"' + name.replace('"', " ").strip() + '"'


async def search_query(db: AsyncSession, user_id: uuid.UUID) -> str:
    """The Gmail search the script runs: job-site alerts, and mail naming the companies
    with an open application. Nothing else is read."""
    cards = [c for c in await pipeline.shown(db, user_id) if c.stage != "closed"]
    places = await board.places(db, [c.job_id for c in cards])
    companies = list(dict.fromkeys(places[c.job_id].company for c in cards if c.job_id in places))[
        :MOST_COMPANIES
    ]
    senders = " ".join(f"from:{domain}" for domain in ALERT_SENDERS)
    wanted = f"{{{senders}}}"
    if companies:
        names = " ".join(_quoted(name) for name in companies)
        wanted = f"{{{senders} {names}}}"
    return f"newer_than:3d -in:spam -in:trash -in:sent {wanted}"
