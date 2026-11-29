import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class IntegrationKey(Record, Base):
    """The Gmail script's signing key, encrypted because signatures must be checked."""

    __tablename__ = "integration_keys"
    __table_args__ = (
        CheckConstraint("kind = 'gmail_script'", name="kind"),
        UniqueConstraint("key_id", name="uq_integration_keys_key_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    key_id: Mapped[str] = mapped_column(Text)
    secret_encrypted: Mapped[str] = mapped_column(Text)
    last_seen_at: Mapped[datetime | None]
    last_email_at: Mapped[datetime | None]
    last_count: Mapped[int] = mapped_column(server_default=text("0"))
    revoked_at: Mapped[datetime | None]


class InboundEmail(Record, Base):
    """The little kept about one job email: never its text (FR-188)."""

    __tablename__ = "inbound_emails"
    __table_args__ = (
        CheckConstraint(
            "classification IN ('rejection', 'interview_invite', 'job_alert', "
            "'recruiter_message', 'offer', 'other')",
            name="classification",
        ),
        CheckConstraint(
            "action IN ('auto_moved', 'proposed', 'job_added', 'needs_look', 'ignored')",
            name="action",
        ),
        UniqueConstraint("user_id", "message_id", name="uq_inbound_emails_user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    message_id: Mapped[str] = mapped_column(Text)
    sender_domain: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text, server_default="")
    received_at: Mapped[datetime]
    classification: Mapped[str] = mapped_column(Text, server_default="other")
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(Text, server_default="ignored")
    event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    proposal_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("proposals.id", ondelete="SET NULL")
    )
    candidates: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    note: Mapped[str] = mapped_column(Text, server_default="")
    handled: Mapped[bool] = mapped_column(server_default=text("false"))
    expires_at: Mapped[datetime]


class OauthConnection(Record, Base):
    __tablename__ = "oauth_connections"
    __table_args__ = (
        CheckConstraint("provider = 'google_calendar'", name="provider"),
        CheckConstraint("status IN ('connected', 'needs_reconnect')", name="status"),
        UniqueConstraint("user_id", "provider", name="uq_oauth_connections_user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(Text)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # Encrypted; never logged or sent to AI (FR-193).
    refresh_token_encrypted: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="connected")
    problem: Mapped[str] = mapped_column(Text, server_default="")
    synced_at: Mapped[datetime | None]


class CalendarEvent(Record, Base):
    """Which calendar event stands for which interview round."""

    __tablename__ = "calendar_events"
    __table_args__ = (UniqueConstraint("user_id", "round_id", name="uq_calendar_events_user_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    application_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE")
    )
    round_id: Mapped[uuid.UUID]
    event_id: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(Text)
