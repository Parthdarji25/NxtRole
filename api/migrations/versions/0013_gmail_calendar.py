"""job emails from the Gmail script, and Google Calendar

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-29
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OWN_ROWS = "user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"
ACCESS = {
    "integration_keys": "SELECT, INSERT, UPDATE",
    "inbound_emails": "SELECT, INSERT, UPDATE, DELETE",
    "oauth_connections": "SELECT, INSERT, UPDATE, DELETE",
    "calendar_events": "SELECT, INSERT, UPDATE, DELETE",
}

# Whose key signed a request, asked before anyone is signed in. It answers only for the
# key id the caller sends; the secret stays encrypted (D-035, D-066).
KEY_OWNER = """
CREATE FUNCTION gmail_key(wanted text)
RETURNS TABLE (key_row uuid, owner_id uuid, secret_encrypted text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
AS $$
    SELECT k.id, k.user_id, k.secret_encrypted
    FROM integration_keys k JOIN users u ON u.id = k.user_id
    WHERE k.key_id = wanted AND k.revoked_at IS NULL AND u.is_active
$$
"""


def time_column(name: str, *, default_now: bool = False, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.now() if default_now else None,
        nullable=nullable,
    )


def own_columns() -> list[sa.Column[Any]]:
    return [
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        time_column("created_at", default_now=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
    ]


def link(name: str, table: str, *, nullable: bool = True, delete: str = "SET NULL") -> Any:
    return sa.Column(
        name, sa.Uuid(), sa.ForeignKey(f"{table}.id", ondelete=delete), nullable=nullable
    )


def words(name: str, default: str = "") -> sa.Column[Any]:
    return sa.Column(name, sa.Text(), server_default=default, nullable=False)


def jsonb(name: str, default: str) -> sa.Column[Any]:
    return sa.Column(name, postgresql.JSONB(), server_default=sa.text(default), nullable=False)


def upgrade() -> None:
    op.create_table(
        "integration_keys",
        *own_columns(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("key_id", sa.Text(), nullable=False),
        sa.Column("secret_encrypted", sa.Text(), nullable=False),
        time_column("last_seen_at", nullable=True),
        time_column("last_email_at", nullable=True),
        sa.Column("last_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        time_column("revoked_at", nullable=True),
        sa.CheckConstraint("kind = 'gmail_script'", name="kind"),
        sa.UniqueConstraint("key_id", name="uq_integration_keys_key_id"),
    )

    op.create_table(
        "inbound_emails",
        *own_columns(),
        sa.Column("message_id", sa.Text(), nullable=False),
        sa.Column("sender_domain", sa.Text(), nullable=False),
        # Cut short; the email's text is never stored (FR-188).
        words("subject"),
        time_column("received_at"),
        words("classification", "other"),
        link("application_id", "applications"),
        words("action", "ignored"),
        link("event_id", "events"),
        link("proposal_id", "proposals"),
        # The applications it could be about, when more than one.
        jsonb("candidates", "'[]'::jsonb"),
        words("note"),
        sa.Column("handled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        time_column("expires_at"),
        sa.CheckConstraint(
            "classification IN ('rejection', 'interview_invite', 'job_alert', "
            "'recruiter_message', 'offer', 'other')",
            name="classification",
        ),
        sa.CheckConstraint(
            "action IN ('auto_moved', 'proposed', 'job_added', 'needs_look', 'ignored')",
            name="action",
        ),
        sa.UniqueConstraint("user_id", "message_id", name="uq_inbound_emails_user_id"),
    )

    op.create_table(
        "oauth_connections",
        *own_columns(),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("scopes", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("refresh_token_encrypted", sa.Text(), nullable=False),
        words("status", "connected"),
        words("problem"),
        time_column("synced_at", nullable=True),
        sa.CheckConstraint("provider = 'google_calendar'", name="provider"),
        sa.CheckConstraint("status IN ('connected', 'needs_reconnect')", name="status"),
        sa.UniqueConstraint("user_id", "provider", name="uq_oauth_connections_user_id"),
    )

    op.create_table(
        "calendar_events",
        *own_columns(),
        link("application_id", "applications", nullable=False, delete="CASCADE"),
        sa.Column("round_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Text(), nullable=False),
        # A hash of what the event says, so that it is only changed when needed.
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.UniqueConstraint("user_id", "round_id", name="uq_calendar_events_user_id"),
    )

    for table, rights in ACCESS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_access ON {table} USING ({OWN_ROWS}) WITH CHECK ({OWN_ROWS})"
        )
        op.execute(f"GRANT {rights} ON {table} TO nxtrole_app")
    op.execute(KEY_OWNER)
    op.execute("REVOKE ALL ON FUNCTION gmail_key(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION gmail_key(text) TO nxtrole_app")
    op.execute(
        "INSERT INTO sources (kind, name) VALUES ('email_alert', 'Job alert emails') "
        "ON CONFLICT (kind) DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS gmail_key(text)")
    for table in reversed(list(ACCESS)):
        op.drop_table(table)
    op.execute(
        "DELETE FROM sources s WHERE s.kind = 'email_alert' "
        "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.source_id = s.id)"
    )
