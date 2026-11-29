"""Personal access tokens for MCP (FR-178, FR-181, FR-183, D-035).

A token is shown once. Only its SHA-256 hash is stored, so a copy of the database cannot be
used to sign in. A switched-off token stops working at the next request.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.connections.models import McpCall, McpToken
from app.core.errors import AppError
from app.db.session import set_current_user
from app.history.snapshot import not_found

PREFIX = "nxr_live_"
SHOWN = len(PREFIX) + 5
MOST_TOKENS = 10
CALLS_SHOWN = 30

Scope = Literal["read:jobs", "read:pipeline", "read:notes", "read:brief", "write:draft"]
SCOPES: tuple[Scope, ...] = (
    "read:brief",
    "read:jobs",
    "read:pipeline",
    "read:notes",
    "write:draft",
)


@dataclass(frozen=True)
class Holder:
    """Who a token belongs to and what it may do."""

    token_id: uuid.UUID
    user_id: uuid.UUID
    scopes: frozenset[str]


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def create(
    db: AsyncSession, user_id: uuid.UUID, name: str, scopes: list[Scope]
) -> tuple[McpToken, str]:
    live = await db.scalar(
        select(func.count())
        .select_from(McpToken)
        .where(McpToken.user_id == user_id, McpToken.revoked_at.is_(None))
    )
    if (live or 0) >= MOST_TOKENS:
        raise AppError("too_many", "Switch off a token before making another.", 409)
    secret = PREFIX + secrets.token_urlsafe(32)
    row = McpToken(
        id=uuid.uuid4(),
        user_id=user_id,
        name=name,
        prefix=secret[:SHOWN],
        token_hash=digest(secret),
        scopes=sorted(set(scopes)),
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return row, secret


async def listed(db: AsyncSession, user_id: uuid.UUID) -> list[McpToken]:
    statement = (
        select(McpToken)
        .where(McpToken.user_id == user_id, McpToken.revoked_at.is_(None))
        .order_by(McpToken.created_at.desc(), McpToken.id)
    )
    return list((await db.scalars(statement)).all())


async def revoke(db: AsyncSession, user_id: uuid.UUID, token_id: uuid.UUID) -> None:
    result = await db.execute(
        update(McpToken)
        .where(
            McpToken.user_id == user_id,
            McpToken.id == token_id,
            McpToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
        .returning(McpToken.id)
    )
    if result.first() is None:
        raise not_found()


async def holder(sessions: async_sessionmaker[AsyncSession], secret: str) -> Holder | None:
    """Whose token this is, or None when it is unknown or switched off."""
    if not secret.startswith(PREFIX) or len(secret) > 200:
        return None
    async with sessions.begin() as db:
        found = (
            await db.execute(
                text("SELECT token_id, owner_id, token_scopes FROM mcp_token_owner(:wanted)"),
                {"wanted": digest(secret)},
            )
        ).first()
    if found is None:
        return None
    return Holder(found.token_id, found.owner_id, frozenset(found.token_scopes))


async def record(
    sessions: async_sessionmaker[AsyncSession],
    holder_: Holder,
    tool: str,
    status: str,
    duration_ms: int,
) -> None:
    """That a tool was used, never what was asked or answered (FR-181)."""
    async with sessions.begin() as db:
        await set_current_user(db, holder_.user_id)
        db.add(
            McpCall(
                user_id=holder_.user_id,
                token_id=holder_.token_id,
                tool=tool,
                status=status,
                duration_ms=duration_ms,
            )
        )
        await db.execute(
            update(McpToken)
            .where(McpToken.user_id == holder_.user_id, McpToken.id == holder_.token_id)
            .values(last_used_at=datetime.now(UTC))
        )


async def calls(db: AsyncSession, user_id: uuid.UUID) -> list[tuple[McpCall, str]]:
    statement = (
        select(McpCall, McpToken.name)
        .join(McpToken, McpToken.id == McpCall.token_id)
        .where(McpCall.user_id == user_id)
        .order_by(McpCall.created_at.desc(), McpCall.id)
        .limit(CALLS_SHOWN)
    )
    return [(call, name) for call, name in (await db.execute(statement)).all()]
