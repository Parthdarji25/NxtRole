"""Imports every model, so that migrations and tests know all the tables."""

from app.ai.usage import AiUsage
from app.applications.models import Application
from app.auth.models import RefreshToken
from app.brief.models import Brief
from app.chat.models import Chat, ChatMessage
from app.companies.models import Company, CompanyWatch
from app.connections.models import McpCall, McpToken
from app.core.idempotency import IdempotencyKey
from app.documents.models import Document, DocumentVersion
from app.files.models import File
from app.followups.models import FollowUpDraft
from app.history.models import Event, Proposal
from app.integrations.models import CalendarEvent, InboundEmail, IntegrationKey, OauthConnection
from app.jobs.models import Job, JobContactKey, JobSighting, UserJobState
from app.matching.models import EvalLabel, EvalRun, JobScore, ProfileEmbedding
from app.network.models import Contact
from app.notes.models import NoteChunk
from app.notify.models import Notification, PushSubscription
from app.offers.models import OfferLetter
from app.preferences.models import SearchPreferences
from app.prepare.models import CompanyBrief, MockInterview, PreparePlan
from app.profile.models import ProfileVersion
from app.progress.models import CoachAdvice, InterviewLog, InterviewQuestion
from app.rules.models import Rule
from app.sources.models import Source
from app.tasks.models import Task
from app.trust.models import TrustCheck, TrustReport
from app.user_settings.models import UserSettings
from app.users.models import User
from app.worker.models import BackgroundJob
from app.worker.run_models import AgentRun

__all__ = [
    "AgentRun",
    "AiUsage",
    "Application",
    "BackgroundJob",
    "Brief",
    "CalendarEvent",
    "Chat",
    "ChatMessage",
    "CoachAdvice",
    "Company",
    "CompanyBrief",
    "CompanyWatch",
    "Contact",
    "Document",
    "DocumentVersion",
    "EvalLabel",
    "EvalRun",
    "Event",
    "File",
    "FollowUpDraft",
    "IdempotencyKey",
    "InboundEmail",
    "IntegrationKey",
    "InterviewLog",
    "InterviewQuestion",
    "Job",
    "JobContactKey",
    "JobScore",
    "JobSighting",
    "McpCall",
    "McpToken",
    "MockInterview",
    "NoteChunk",
    "Notification",
    "OauthConnection",
    "OfferLetter",
    "PreparePlan",
    "ProfileEmbedding",
    "ProfileVersion",
    "Proposal",
    "PushSubscription",
    "RefreshToken",
    "Rule",
    "SearchPreferences",
    "Source",
    "Task",
    "TrustCheck",
    "TrustReport",
    "User",
    "UserJobState",
    "UserSettings",
]
