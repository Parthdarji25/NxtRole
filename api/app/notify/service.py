"""Queues alerts once each and sends them when the owner's settings allow (FR-089 to FR-092).

An alert waits during quiet hours, is dropped when its kind is switched off, and new-job
alerts stop at the daily cap. A device that no longer exists is forgotten.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.time import IST
from app.db.session import set_current_user
from app.notify.models import Notification, PushSubscription
from app.notify.push import Device, Gone, Message, NotSent, Pusher
from app.notify.settings import AlertValues, current, is_quiet

MOST_ATTEMPTS = 3
BRIEF_NOT_BEFORE = time(7, 0)
# An alert not sent by now is no longer news.
STALE_AFTER = {"new_job": timedelta(hours=12), "brief": timedelta(hours=8)}
STALE_DEFAULT = timedelta(hours=24)


async def queue(
    db: AsyncSession,
    user_id: uuid.UUID,
    kind: str,
    dedupe_key: str,
    message: Message,
    now: datetime | None = None,
) -> bool:
    """Adds an alert unless the same one was ever added. The session must be the user's."""
    statement = (
        insert(Notification)
        .values(
            user_id=user_id,
            kind=kind,
            dedupe_key=dedupe_key,
            title=message.title[:120],
            body=message.body[:240],
            url=message.url,
            created_at=now or datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"])
        .returning(Notification.id)
    )
    return (await db.scalar(statement)) is not None


@dataclass
class Sent:
    sent: int = 0
    # Waiting for quiet hours to end, or to be tried again.
    waiting: int = 0
    skipped: int = 0


def _wanted(values: AlertValues, kind: str) -> bool:
    if kind == "new_job":
        return values.new_job
    if kind == "brief":
        return values.brief
    return True


def _too_early(kind: str, now: datetime) -> bool:
    """The morning brief is announced at 07:00 in India, not when it is made (D-030)."""
    return kind == "brief" and now.astimezone(IST).time() < BRIEF_NOT_BEFORE


async def _sent_today(db: AsyncSession, user_id: uuid.UUID, kind: str, now: datetime) -> int:
    midnight = datetime.combine(now.astimezone(IST).date(), time.min, IST)
    statement = select(func.count()).where(
        Notification.user_id == user_id,
        Notification.kind == kind,
        Notification.status == "sent",
        Notification.sent_at >= midnight,
    )
    return int(await db.scalar(statement) or 0)


async def _deliver(
    db: AsyncSession, pusher: Pusher, user_id: uuid.UUID, alert: Notification
) -> bool:
    """True when at least one device received it."""
    devices = (
        await db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id))
    ).all()
    delivered = False
    for stored in devices:
        try:
            await pusher.send(
                Device(stored.endpoint, stored.p256dh, stored.auth),
                Message(alert.title, alert.body, alert.url),
            )
            delivered = True
        except Gone:
            await db.execute(
                delete(PushSubscription).where(
                    PushSubscription.user_id == user_id, PushSubscription.id == stored.id
                )
            )
        except NotSent:
            continue
    return delivered


async def dispatch(
    sessions: async_sessionmaker[AsyncSession],
    pusher: Pusher | None,
    user_id: uuid.UUID,
    now: datetime | None = None,
) -> Sent:
    now = now or datetime.now(UTC)
    result = Sent()
    async with sessions.begin() as db:
        await set_current_user(db, user_id)
        values = await current(db, user_id)
        pending = (
            await db.scalars(
                select(Notification)
                .where(Notification.user_id == user_id, Notification.status == "pending")
                .order_by(Notification.created_at, Notification.id)
                .with_for_update()
            )
        ).all()
        devices = await db.scalar(select(func.count()).where(PushSubscription.user_id == user_id))
        new_jobs = await _sent_today(db, user_id, "new_job", now)
        for alert in pending:
            if now - alert.created_at > STALE_AFTER.get(alert.kind, STALE_DEFAULT):
                alert.status = "expired"
                result.skipped += 1
            elif (
                not _wanted(values, alert.kind)
                or not devices
                or (alert.kind == "new_job" and new_jobs >= values.max_per_day)
            ):
                alert.status = "skipped"
                result.skipped += 1
            elif is_quiet(values, now) or pusher is None or _too_early(alert.kind, now):
                result.waiting += 1
            elif await _deliver(db, pusher, user_id, alert):
                alert.status = "sent"
                alert.sent_at = now
                result.sent += 1
                new_jobs += alert.kind == "new_job"
            else:
                alert.attempts += 1
                if alert.attempts >= MOST_ATTEMPTS:
                    alert.status = "failed"
                    result.skipped += 1
                else:
                    result.waiting += 1
    return result
