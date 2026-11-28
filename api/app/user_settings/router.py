"""Settings > Safety rules under /api/settings/safety (FR-060)."""

import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.deps import CurrentUser, SignedInUser
from app.history import service as history
from app.jobs import service as jobs
from app.user_settings import safety
from app.user_settings.safety import Action, RuleName, SaveSafety

router = APIRouter(prefix="/api/settings", tags=["safety"])


class Rule(BaseModel):
    rule: RuleName
    label: str
    action: Action


class HiddenJob(BaseModel):
    job_id: uuid.UUID
    title: str
    company: str
    why: str


class Safety(BaseModel):
    rules: list[Rule]
    version: int
    # Jobs these rules hide now.
    hidden: list[HiddenJob]


class SafetySaved(BaseModel):
    safety: Safety
    event_id: uuid.UUID | None


async def shown(current: SignedInUser) -> Safety:
    stored = await safety.row(current.db, current.user.id)
    values = safety.values_of(stored).model_dump()
    hidden = []
    for row in await jobs.hidden_by_safety(current.db, current.user.id):
        reasons = [
            signal.label
            for signal in (jobs.signals_of(row.check) if row.check else [])
            if signal.status in safety.hiding_statuses(signal.rule)
            and values.get(signal.rule) == "hide"
        ]
        hidden.append(
            HiddenJob(
                job_id=row.job.id,
                title=row.job.title,
                company=row.company,
                why=" · ".join(reasons),
            )
        )
    return Safety(
        rules=[
            Rule(rule=rule, label=label, action=values[rule])
            for rule, (label, _) in safety.SAFETY_RULES.items()
        ],
        version=stored.version if stored else 0,
        hidden=hidden,
    )


@router.get("/safety", response_model=Safety)
async def read(current: CurrentUser) -> Safety:
    return await shown(current)


@router.put("/safety", response_model=SafetySaved)
async def save(body: SaveSafety, current: CurrentUser) -> SafetySaved:
    event = await history.apply_change(
        current.db,
        current.user.id,
        "safety_rules",
        current.user.id,
        body.model_dump(exclude={"version"}),
        expected_version=body.version,
    )
    return SafetySaved(safety=await shown(current), event_id=event.id if event else None)
