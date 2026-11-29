"""Which agents work while the owner is away (FR-137). Changes can be undone."""

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.history.snapshot import Snapshot, not_found
from app.user_settings.models import UserSettings
from app.users import repository as users

CHANGE = "agents"
router = APIRouter(tags=["settings"])


class AgentValues(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Read the watched companies' job boards and tell about strong new jobs.
    discovery: bool = True
    # Look for hiring signals of watched companies once a day.
    radar: bool = True
    # Take in job emails from the Gmail script.
    inbox: bool = True
    # Research a company when an interview with it is booked.
    research: bool = True
    # Draft follow-ups and remind when one is due. NxtRole never sends.
    follow_ups: bool = True
    # Draft packs for the three best trusted matches in the morning run (FR-135).
    overnight_packs: bool = True


def values_of(stored: UserSettings | None) -> AgentValues:
    return AgentValues.model_validate((stored.agents if stored else None) or {})


async def current_values(db: AsyncSession, user_id: uuid.UUID) -> AgentValues:
    return values_of(await db.get(UserSettings, user_id))


class AgentsTarget:
    """The target id is the owner's own id."""

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        if target_id != user_id or await users.get(db, user_id, lock=True) is None:
            raise not_found()
        stored = await db.get(UserSettings, user_id)
        return Snapshot(values_of(stored).model_dump(), stored.version if stored else 0)

    async def write(
        self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID, values: dict[str, Any]
    ) -> None:
        if target_id != user_id:
            raise not_found()
        wanted = AgentValues.model_validate(values)
        stored = await db.get(UserSettings, user_id)
        if stored is None:
            stored = UserSettings(user_id=user_id, safety_rules={}, version=0)
            db.add(stored)
        stored.agents = wanted.model_dump()
        stored.version += 1
        await db.flush()


class Agents(AgentValues):
    version: int


class SaveAgents(AgentValues):
    version: int = Field(ge=0)


class AgentsSaved(BaseModel):
    agents: Agents
    event_id: uuid.UUID | None


async def _shown(db: AsyncSession, user_id: uuid.UUID) -> Agents:
    stored = await db.get(UserSettings, user_id)
    return Agents(**values_of(stored).model_dump(), version=stored.version if stored else 0)


@router.get("/api/settings/agents", response_model=Agents)
async def agents(current: CurrentUser) -> Agents:
    return await _shown(current.db, current.user.id)


@router.put("/api/settings/agents", response_model=AgentsSaved)
async def save(body: SaveAgents, current: CurrentUser) -> AgentsSaved:
    from app.history import service as history  # history lists this module's target

    db, user_id = current.db, current.user.id
    event = await history.apply_change(
        db,
        user_id,
        CHANGE,
        user_id,
        body.model_dump(exclude={"version"}),
        expected_version=body.version,
    )
    return AgentsSaved(agents=await _shown(db, user_id), event_id=event.id if event else None)
