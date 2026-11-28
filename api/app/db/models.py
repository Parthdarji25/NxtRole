"""Imports every model, so that migrations and tests know all the tables."""

from app.ai.usage import AiUsage
from app.auth.models import RefreshToken
from app.companies.models import Company, CompanyWatch
from app.core.idempotency import IdempotencyKey
from app.files.models import File
from app.history.models import Event, Proposal
from app.jobs.models import Job, JobContactKey, JobSighting, UserJobState
from app.matching.models import EvalLabel, EvalRun, JobScore, ProfileEmbedding
from app.preferences.models import SearchPreferences
from app.profile.models import ProfileVersion
from app.rules.models import Rule
from app.sources.models import Source
from app.trust.models import TrustCheck, TrustReport
from app.user_settings.models import UserSettings
from app.users.models import User
from app.worker.models import BackgroundJob

__all__ = [
    "AiUsage",
    "BackgroundJob",
    "Company",
    "CompanyWatch",
    "EvalLabel",
    "EvalRun",
    "Event",
    "File",
    "IdempotencyKey",
    "Job",
    "JobContactKey",
    "JobScore",
    "JobSighting",
    "ProfileEmbedding",
    "ProfileVersion",
    "Proposal",
    "RefreshToken",
    "Rule",
    "SearchPreferences",
    "Source",
    "TrustCheck",
    "TrustReport",
    "User",
    "UserJobState",
    "UserSettings",
]
