"""Tiny rows for tests, written by the database owner. Test code only, never part of the app."""

import secrets
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    AgentRun,
    AiUsage,
    Application,
    BackgroundJob,
    Brief,
    CalendarEvent,
    Chat,
    ChatMessage,
    CoachAdvice,
    Company,
    CompanyWatch,
    Contact,
    Document,
    DocumentVersion,
    EvalLabel,
    EvalRun,
    Event,
    File,
    FollowUpDraft,
    IdempotencyKey,
    InboundEmail,
    IntegrationKey,
    InterviewLog,
    InterviewQuestion,
    Job,
    JobContactKey,
    JobScore,
    JobSighting,
    McpCall,
    McpToken,
    MockInterview,
    NoteChunk,
    Notification,
    OauthConnection,
    OfferLetter,
    PreparePlan,
    ProfileEmbedding,
    ProfileVersion,
    Proposal,
    PushSubscription,
    RefreshToken,
    Rule,
    SearchPreferences,
    Source,
    Task,
    TrustCheck,
    TrustReport,
    User,
    UserJobState,
    UserSettings,
)
from app.db.session import create_engine, create_session_factory
from app.matching.embed import DIMENSIONS


async def add_job(session: AsyncSession, added_by: uuid.UUID | None = None, **values: Any) -> Job:
    """A job with its own company, one sighting, one contact key and one trust check."""
    token = secrets.token_hex(6)
    kind = "manual" if added_by else "greenhouse"
    source = (await session.scalars(select(Source.id).where(Source.kind == kind))).one()
    company = Company(name=f"Test company {token}", normalized_name=f"test company {token}")
    session.add(company)
    await session.flush()
    fields: dict[str, Any] = {
        "title": "Test role",
        "normalized_title": "test role",
        "content_hash": token,
        "fingerprint": token,
    }
    job = Job(
        company_id=company.id,
        source_id=source,
        external_id=token,
        added_by_user_id=added_by,
        **(fields | values),
    )
    session.add(job)
    await session.flush()
    session.add_all(
        [
            JobSighting(job_id=job.id, source_id=source, external_id=f"seen-{token}"),
            JobContactKey(job_id=job.id, kind="domain", value_hash=token),
            TrustCheck(job_id=job.id, rules_version="test", level="check", signals=[]),
        ]
    )
    await session.flush()
    return job


@asynccontextmanager
async def owner_session(settings: Settings) -> AsyncIterator[AsyncSession]:
    """A transaction as the database owner, who sees every row. Commits on success."""
    engine = create_engine(settings.require_migration_database_url())
    try:
        async with create_session_factory(engine).begin() as session:
            yield session
    finally:
        await engine.dispose()


async def one_row_in_every_table(settings: Settings, email: str) -> uuid.UUID:
    """A user with one row in each per-user table. Returns the user's id."""
    async with owner_session(settings) as session:
        user = User(email=email, password_hash="unused", recovery_code_hash="unused")
        session.add(user)
        await session.flush()
        job = await add_job(session)
        later = datetime.now(UTC) + timedelta(days=1)
        session.add_all(
            [
                RefreshToken(
                    user_id=user.id,
                    family_id=uuid.uuid4(),
                    token_hash=secrets.token_hex(32),
                    expires_at=later,
                ),
                IdempotencyKey(
                    user_id=user.id,
                    key=secrets.token_hex(8),
                    request_hash="hash",
                    status_code=201,
                    response={},
                    expires_at=later,
                ),
                Proposal(
                    user_id=user.id,
                    kind="rename_profile",
                    target_type="profile",
                    target_id=user.id,
                    payload={},
                    created_by="test",
                ),
                Event(
                    user_id=user.id,
                    actor="you",
                    action="profile.name_changed",
                    target_type="profile",
                    target_id=user.id,
                ),
                File(
                    user_id=user.id,
                    kind="resume",
                    storage_path="unused",
                    original_name="unused.pdf",
                    content_type="application/pdf",
                    size_bytes=1,
                ),
                BackgroundJob(user_id=user.id, kind="profile_extract"),
                ProfileVersion(
                    id=(version := uuid.uuid4()),
                    user_id=user.id,
                    version_no=1,
                    status="approved",
                    facts=[],
                ),
                SearchPreferences(user_id=user.id),
                Rule(user_id=user.id, kind="min_fixed_pay", value={}, origin="you"),
                AiUsage(user_id=user.id, day=date(2026, 11, 28), provider="groq", model="test"),
                CompanyWatch(user_id=user.id, company_id=job.company_id),
                UserJobState(user_id=user.id, job_id=job.id),
                TrustReport(user_id=user.id, job_id=job.id, rule="test"),
                UserSettings(user_id=user.id),
                AgentRun(user_id=user.id, kind="morning"),
                Brief(user_id=user.id, day=date(2026, 11, 29)),
                Application(id=(application := uuid.uuid4()), user_id=user.id, job_id=job.id),
                InterviewLog(
                    id=(log := uuid.uuid4()),
                    user_id=user.id,
                    company="x",
                    held_on=date(2026, 11, 28),
                    outcome="waiting",
                ),
                Task(user_id=user.id, kind="learn", key="learn:x", title="x"),
                CoachAdvice(user_id=user.id, week=date(2026, 11, 23), numbers_hash="x"),
                Document(id=(document := uuid.uuid4()), user_id=user.id, kind="cover_letter"),
                Chat(id=(chat := uuid.uuid4()), user_id=user.id),
                NoteChunk(
                    user_id=user.id,
                    source_kind="card",
                    source_id=uuid.uuid4(),
                    position=0,
                    content="x",
                    content_hash="x",
                ),
                Contact(user_id=user.id, full_name="x"),
                IntegrationKey(
                    user_id=user.id,
                    kind="gmail_script",
                    key_id=secrets.token_hex(8),
                    secret_encrypted="x",
                ),
                InboundEmail(
                    user_id=user.id,
                    message_id="x",
                    sender_domain="x",
                    received_at=datetime.now(UTC),
                    expires_at=datetime.now(UTC),
                ),
                OauthConnection(
                    user_id=user.id,
                    provider="google_calendar",
                    scopes=["x"],
                    refresh_token_encrypted="x",
                ),
                McpToken(
                    id=(token := uuid.uuid4()),
                    user_id=user.id,
                    name="x",
                    prefix="x",
                    token_hash=secrets.token_hex(16),
                    scopes=["read:brief"],
                ),
                PushSubscription(
                    user_id=user.id,
                    endpoint=f"https://fcm.googleapis.com/{secrets.token_hex(8)}",
                    p256dh="x",
                    auth="x",
                ),
                Notification(
                    user_id=user.id, kind="brief", dedupe_key="x", title="x", body="x", url="/"
                ),
            ]
        )
        await session.flush()
        # After the rows they point at.
        session.add_all(
            [
                FollowUpDraft(user_id=user.id, application_id=application, kind="nudge_1"),
                OfferLetter(
                    user_id=user.id,
                    application_id=application,
                    redacted_text="x",
                    status="waiting",
                ),
                InterviewQuestion(user_id=user.id, log_id=log),
                DocumentVersion(user_id=user.id, document_id=document, number=1),
                ChatMessage(user_id=user.id, chat_id=chat, role="user", content="x"),
                McpCall(user_id=user.id, token_id=token, tool="get_brief", status="ok"),
                MockInterview(user_id=user.id, application_id=application),
                CalendarEvent(
                    user_id=user.id,
                    application_id=application,
                    round_id=uuid.uuid4(),
                    event_id="x",
                    fingerprint="x",
                ),
                PreparePlan(user_id=user.id, application_id=application),
                ProfileEmbedding(
                    profile_version_id=version,
                    user_id=user.id,
                    embedding=[0.0] * DIMENSIONS,
                    embedded_with="test",
                ),
                JobScore(
                    user_id=user.id,
                    job_id=job.id,
                    profile_version_id=version,
                    prompt_version="test",
                    input_hash="test",
                ),
                EvalLabel(user_id=user.id, job_id=job.id, label="good"),
                EvalRun(
                    user_id=user.id, kind="scoring", compared=0, agreed=0, prompt_version="test"
                ),
            ]
        )
        return user.id
