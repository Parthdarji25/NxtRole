"""Async SQLAlchemy engine and session factory. Creating the engine does not connect."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# Long enough for a free database that is waking and for many connections opened at once.
CONNECT_TIMEOUT_SECONDS = 10


def create_engine(url: str, *, pooled: bool = False) -> AsyncEngine:
    """`pooled`: reached through a transaction pooler, where a prepared statement may be
    run on another connection than the one that prepared it."""
    options: dict[str, object] = {"connect_timeout": CONNECT_TIMEOUT_SECONDS}
    if pooled:
        options["prepare_threshold"] = None
    return create_async_engine(
        url,
        # Check a pooled connection is alive before using it (free databases drop idle ones).
        pool_pre_ping=True,
        connect_args=options,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def set_current_user(session: AsyncSession, user_id: UUID) -> None:
    """Tells the database whose rows this transaction may see (row-level security, D-039).

    The setting ends with the transaction, so a reused connection starts with nobody.
    """
    await session.execute(
        text("SELECT set_config('app.user_id', :user_id, true)"), {"user_id": str(user_id)}
    )
