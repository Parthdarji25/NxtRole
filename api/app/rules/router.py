"""The owner's rules under /api/rules (FR-071 to FR-075)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.companies import repository as companies
from app.core.deps import CurrentUser
from app.core.errors import AppError
from app.history import service as history
from app.history.snapshot import not_found
from app.jobs import listing
from app.rules import filter as rule_filter
from app.rules import kinds, repository
from app.rules.models import Rule
from app.rules.target import values_of

router = APIRouter(prefix="/api/rules", tags=["rules"])

CHANGE = "rule"
# "Hid N jobs this month" counts the jobs that appeared in this time.
COUNTED = timedelta(days=30)
# A dismissed suggestion stays away this long (FR-073).
QUIET = timedelta(days=30)


class SkippedJob(BaseModel):
    job_id: uuid.UUID
    title: str
    company: str


class RuleOut(BaseModel):
    id: uuid.UUID
    kind: str
    # The rule in words.
    text: str
    # "you" (set by the owner) or "learned".
    origin: str
    status: str
    # False: NxtRole cannot check this kind of rule yet.
    checked: bool
    # False: it comes from the search settings and is changed there.
    editable: bool
    # Active: jobs of the last 30 days it hides. Suggested: jobs it would hide.
    hid_count: int
    value: dict[str, Any]
    # Why it was suggested: the reason and the skipped jobs.
    reason: str | None
    jobs: list[SkippedJob]
    version: int


class Rules(BaseModel):
    items: list[RuleOut]


class AddRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[
        "exclude_companies", "exclude_title_word", "exclude_city", "exclude_immediate_joiners"
    ]
    value: dict[str, Any] = Field(default_factory=dict)


class ChangeRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Confirm or dismiss a suggestion.
    status: Literal["active", "dismissed"] | None = None
    value: dict[str, Any] | None = None
    version: int = Field(ge=0)


class RuleSaved(BaseModel):
    rule: RuleOut | None
    # Undo with POST /api/events/{event_id}/undo. null when nothing changed.
    event_id: uuid.UUID | None


async def _out(db: AsyncSession, user_id: uuid.UUID, rule: Rule) -> RuleOut:
    hid = 0
    if rule.status in ("active", "suggested"):
        hid = await listing.count_hidden_by(
            db, user_id, rule_filter.hidden(user_id, [rule]), datetime.now(UTC) - COUNTED
        )
    evidence = rule.evidence or {}
    return RuleOut(
        id=rule.id,
        kind=rule.kind,
        text=kinds.describe(rule.kind, rule.value),
        origin=rule.origin,
        status=rule.status,
        checked=rule.kind not in kinds.NOT_CHECKED,
        editable=rule.kind not in kinds.PREFERENCE_KINDS or rule.origin == "learned",
        hid_count=hid,
        value=rule.value,
        reason=evidence.get("reason"),
        jobs=[SkippedJob.model_validate(job) for job in evidence.get("jobs", [])],
        version=rule.version,
    )


async def _checked(db: AsyncSession, kind: str, value: dict[str, Any]) -> dict[str, Any]:
    """The value in its shape; company names are taken from the database, not the browser."""
    try:
        value = kinds.checked_value(kind, value)
    except ValidationError:
        raise AppError("validation_error", "That rule is not complete.", 422) from None
    if kind == kinds.EXCLUDE_COMPANIES:
        named = []
        for wanted in value["companies"]:
            company = await companies.company(db, uuid.UUID(wanted["id"]))
            if company is None:
                raise AppError("validation_error", "That company is not known.", 422)
            named.append({"id": str(company.id), "name": company.name})
        value = {"companies": named}
    return value


async def _find(db: AsyncSession, user_id: uuid.UUID, rule_id: uuid.UUID) -> Rule:
    rule = await repository.one(db, user_id, rule_id)
    if rule is None or rule.removed:
        raise not_found()
    if rule.origin == "you" and rule.kind in kinds.PREFERENCE_KINDS:
        raise AppError(
            "change_in_search", "Change this rule in Settings, under Search.", status_code=409
        )
    return rule


@router.get("", response_model=Rules)
async def list_rules(current: CurrentUser) -> Rules:
    found = await repository.all_rules(current.db, current.user.id)
    shown = [rule for rule in found if rule.status != "dismissed"]
    # Questions waiting for the owner come first.
    shown.sort(key=lambda rule: rule.status != "suggested")
    return Rules(items=[await _out(current.db, current.user.id, rule) for rule in shown])


@router.post("", response_model=RuleSaved, status_code=201)
async def add(body: AddRule, current: CurrentUser) -> RuleSaved:
    db, user_id = current.db, current.user.id
    value = await _checked(db, body.kind, body.value)
    for existing in await repository.active(db, user_id):
        if existing.kind == body.kind and existing.value == value:
            return RuleSaved(rule=await _out(db, user_id, existing), event_id=None)
    rule_id = uuid.uuid4()
    event = await history.apply_change(
        db,
        user_id,
        CHANGE,
        rule_id,
        {"exists": True, "kind": body.kind, "value": value, "origin": "you", "status": "active"},
        expected_version=None,
    )
    rule = await repository.one(db, user_id, rule_id)
    assert rule is not None  # noqa: S101  (just added)
    return RuleSaved(rule=await _out(db, user_id, rule), event_id=event.id if event else None)


@router.patch("/{rule_id}", response_model=RuleSaved)
async def change(rule_id: uuid.UUID, body: ChangeRule, current: CurrentUser) -> RuleSaved:
    db, user_id = current.db, current.user.id
    rule = await _find(db, user_id, rule_id)
    values = values_of(rule)
    if body.value is not None:
        values["value"] = await _checked(db, rule.kind, body.value)
    if body.status is not None:
        if body.status == "dismissed" and rule.status != "suggested":
            raise AppError("validation_error", "Only a suggestion can be dismissed.", 422)
        values["status"] = body.status
        values["dismissed_until"] = (
            (datetime.now(UTC) + QUIET).isoformat() if body.status == "dismissed" else None
        )
    event = await history.apply_change(
        db, user_id, CHANGE, rule_id, values, expected_version=body.version
    )
    saved = await repository.one(db, user_id, rule_id)
    return RuleSaved(
        rule=await _out(db, user_id, saved) if saved else None,
        event_id=event.id if event else None,
    )


@router.delete("/{rule_id}", response_model=RuleSaved)
async def remove(rule_id: uuid.UUID, current: CurrentUser) -> RuleSaved:
    db, user_id = current.db, current.user.id
    rule = await _find(db, user_id, rule_id)
    event = await history.apply_change(
        db,
        user_id,
        CHANGE,
        rule_id,
        values_of(rule) | {"exists": False},
        expected_version=None,
    )
    return RuleSaved(rule=None, event_id=event.id if event else None)
