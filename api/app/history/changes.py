"""What can be changed through history, and how each kind of record is read and written.

A feature that wants approval and undo adds two things here: a "target" (how to read and
write its records) and a "change" (what a proposal of that kind may set). Everything else,
such as versions, history rows and undo, is shared.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications.target import ApplicationTarget
from app.applications.values import ApplicationValues
from app.brief.target import DismissalTarget, DismissalValues
from app.companies.schemas import WatchValues
from app.companies.target import WatchTarget
from app.documents.target import DocumentTarget, DocumentValues
from app.evals.labels import LabelTarget, LabelValues
from app.history.snapshot import Snapshot, not_found
from app.jobs.state import JobStateTarget, JobStateValues
from app.network.target import ContactTarget, ContactValues
from app.notify.settings import AlertsTarget, AlertValues
from app.preferences.schemas import PreferenceValues
from app.preferences.target import PreferencesTarget
from app.profile.schemas import ProfileFacts
from app.profile.target import CareerProfileTarget
from app.progress.targets import (
    AnswerKept,
    InterviewLogTarget,
    InterviewQuestionTarget,
    LogValues,
    QuestionValues,
)
from app.rules.target import RuleTarget, RuleValues
from app.tasks.target import TaskTarget, TaskValues
from app.user_settings.agents import AgentsTarget, AgentValues
from app.user_settings.safety import SafetyTarget, SafetyValues
from app.users import repository as users
from app.users.schemas import DisplayName


class Target(Protocol):
    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        """The record now, locked until the transaction ends. Raises `not_found`."""
        ...

    async def write(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        target_id: uuid.UUID,
        values: dict[str, Any],
    ) -> None:
        """Sets these fields and moves the version on."""
        ...


class ProfileTarget:
    """The owner's account details (their name)."""

    fields: Collection[str] = ("display_name",)

    async def read(self, db: AsyncSession, user_id: uuid.UUID, target_id: uuid.UUID) -> Snapshot:
        user = await users.get(db, user_id, lock=True) if target_id == user_id else None
        if user is None:
            raise not_found()
        return Snapshot({name: getattr(user, name) for name in self.fields}, user.version)

    async def write(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        target_id: uuid.UUID,
        values: dict[str, Any],
    ) -> None:
        user = await users.get(db, user_id, lock=True) if target_id == user_id else None
        if user is None:
            raise not_found()
        for name in self.fields:
            if name in values:
                setattr(user, name, values[name])
        user.version += 1
        await db.flush()


class RenameProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName | None


@dataclass(frozen=True)
class Change:
    target_type: str
    # The name written into history.
    action: str
    # Every proposal and request of this kind is checked against this shape.
    payload: type[BaseModel]
    # True when a change names only the fields it sets. History then keeps only the fields
    # that really changed, so a later change to another field does not block undo.
    partial: bool = False
    # False when approving a suggestion cannot overwrite anything the owner changed since,
    # so a change to another field does not make the suggestion stale.
    checks_version: bool = True


TARGETS: dict[str, Target] = {
    "profile": ProfileTarget(),
    "career_profile": CareerProfileTarget(),
    "preferences": PreferencesTarget(),
    "company_watch": WatchTarget(),
    "job_state": JobStateTarget(),
    "safety_rules": SafetyTarget(),
    "rule": RuleTarget(),
    "job_label": LabelTarget(),
    "brief_dismissal": DismissalTarget(),
    "application": ApplicationTarget(),
    "alerts": AlertsTarget(),
    "interview_log": InterviewLogTarget(),
    "interview_question": InterviewQuestionTarget(),
    "task": TaskTarget(),
    "document": DocumentTarget(),
    "agents": AgentsTarget(),
    "contact": ContactTarget(),
}

CHANGES: dict[str, Change] = {
    "rename_profile": Change("profile", "profile.name_changed", RenameProfile),
    "profile_facts": Change("career_profile", "profile.facts_changed", ProfileFacts),
    "preferences": Change("preferences", "preferences.changed", PreferenceValues),
    "company_watch": Change("company_watch", "companies.watch_changed", WatchValues),
    "job_state": Change("job_state", "jobs.choice_changed", JobStateValues),
    "safety_rules": Change("safety_rules", "settings.safety_changed", SafetyValues),
    "rule": Change("rule", "rules.changed", RuleValues),
    "job_label": Change("job_label", "jobs.label_changed", LabelValues),
    "brief_dismissal": Change("brief_dismissal", "brief.not_today", DismissalValues),
    "application": Change("application", "applications.changed", ApplicationValues, partial=True),
    "interview_log": Change("interview_log", "interviews.changed", LogValues, partial=True),
    "interview_question": Change(
        "interview_question", "interviews.question_changed", QuestionValues, partial=True
    ),
    "interview_answer": Change(
        "interview_question", "interviews.answer_kept", AnswerKept, checks_version=False
    ),
    "task": Change("task", "tasks.changed", TaskValues, partial=True),
    "document": Change("document", "studio.changed", DocumentValues, partial=True),
    "agents": Change("agents", "settings.agents_changed", AgentValues),
    "alerts": Change("alerts", "settings.alerts_changed", AlertValues),
    "contact_asked": Change("contact", "network.asked", ContactValues, partial=True),
}
