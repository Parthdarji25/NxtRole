"""How the history engine reads and writes one person's watch of one company, so that adding,
pausing and removing can be undone."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.companies import repository
from app.companies.models import CompanyWatch
from app.companies.schemas import WatchValues
from app.history.snapshot import Snapshot, not_found
from app.users import repository as users


class WatchTarget:
    """The target id is the company's id."""

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        # Locking the user serialises changes, even before a watch exists.
        if await users.get(db, user_id, lock=True) is None:
            raise not_found()
        if await repository.company(db, target_id) is None:
            raise not_found()
        watch = await repository.watch_of(db, user_id, target_id)
        values = WatchValues(
            watched=watch is not None,
            alerts_on=watch.alerts_on if watch else True,
            paused=watch.paused if watch else False,
        )
        # A watch has no version: each change states every value.
        return Snapshot(values.model_dump(), 0)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        watch = await repository.watch_of(db, user_id, target_id)
        if not values.get("watched", watch is not None):
            if watch is not None:
                await db.delete(watch)
        else:
            if watch is None:
                watch = CompanyWatch(user_id=user_id, company_id=target_id)
                db.add(watch)
            for name in ("alerts_on", "paused"):
                if name in values:
                    setattr(watch, name, values[name])
        await db.flush()
