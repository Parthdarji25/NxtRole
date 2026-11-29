"""The clean-up of old data (J10, FR-204). What is removed here cannot be brought back.

The periods are those of docs/DATABASE_SCHEMA.md section 5 and the Privacy notice: chats
30 days, email facts 30 days, repeated-request keys 24 hours, calls by connected apps 90
days, agent runs 180 days, AI counts 400 days, the words of jobs closed for 60 days that
nobody saved or applied to, and uploads that never finished.
"""

import uuid
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.chat import service as chats
from app.db.session import set_current_user
from app.files.models import File
from app.files.storage import Storage
from app.integrations.models import InboundEmail


async def for_user(
    sessions: async_sessionmaker[AsyncSession],
    storage: Storage | None,
    user_id: uuid.UUID,
    now: datetime,
) -> int:
    """How many old records were removed for one person."""
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        await chats.forget_old(db, user_id, now)
        emails = await db.execute(
            delete(InboundEmail)
            .where(InboundEmail.user_id == user_id, InboundEmail.expires_at < now)
            .returning(InboundEmail.id)
        )
        removed = len(emails.all())
        unfinished = (
            await db.scalars(
                select(File).where(
                    File.user_id == user_id,
                    File.status != "ready",
                    File.expires_at.is_not(None),
                    File.expires_at < now,
                )
            )
        ).all()
        for record in unfinished:
            if storage is not None:
                await storage.delete(record.storage_path)
            await db.delete(record)
        removed += len(unfinished)
        removed += int(await db.scalar(select(func.forget_old_records(now))) or 0)
    return removed


async def shared(sessions: async_sessionmaker[AsyncSession], now: datetime) -> int:
    """Old words of closed jobs, which belong to nobody."""
    async with sessions.begin() as db:
        return int(await db.scalar(select(func.trim_closed_jobs(now))) or 0)
