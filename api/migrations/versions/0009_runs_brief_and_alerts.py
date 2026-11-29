"""scheduled runs, the daily brief, applications marked as sent, and phone alerts

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-29
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"
OWN_ROWS = f"user_id = {CURRENT_USER}"

# Table -> what the app's database user may do with its own rows.
ACCESS = {
    "agent_runs": "SELECT, INSERT, UPDATE",
    "briefs": "SELECT, INSERT, UPDATE",
    "applications": "SELECT, INSERT, UPDATE, DELETE",
    "push_subscriptions": "SELECT, INSERT, UPDATE, DELETE",
    "notifications": "SELECT, INSERT, UPDATE",
}

# A scheduled run signs in as nobody, then does each person's work as that person. This runs
# with the owner's rights and gives back ids only (D-039): everyone with work to do.
ACTIVE_USERS = """
CREATE FUNCTION active_user_ids() RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
AS $$
    SELECT id FROM users WHERE is_active AND id IN (
        SELECT user_id FROM company_watches
        UNION SELECT user_id FROM profile_versions WHERE status = 'approved'
        UNION SELECT added_by_user_id FROM jobs WHERE added_by_user_id IS NOT NULL
        UNION SELECT user_id FROM background_jobs
              WHERE user_id IS NOT NULL AND state IN ('queued', 'running')
    )
    ORDER BY id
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


def jsonb(name: str, default: str) -> sa.Column[Any]:
    return sa.Column(name, postgresql.JSONB(), server_default=sa.text(default), nullable=False)


def upgrade() -> None:
    op.create_table(
        "agent_runs",
        *own_columns(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="running", nullable=False),
        time_column("finished_at", nullable=True),
        jsonb("counts", "'{}'::jsonb"),
        # Plain words about what stopped it, never personal text.
        sa.Column("problem", sa.Text()),
        sa.CheckConstraint("kind IN ('morning', 'radar')", name="kind"),
        sa.CheckConstraint("status IN ('running', 'done', 'failed')", name="status"),
    )
    op.create_index("ix_agent_runs_user_id_created_at", "agent_runs", ["user_id", "created_at"])

    op.create_table(
        "briefs",
        *own_columns(),
        sa.Column("day", sa.Date(), nullable=False),
        jsonb("items", "'[]'::jsonb"),
        jsonb("stats", "'{}'::jsonb"),
        # Jobs set aside with "Not today", with the reason if one was given.
        jsonb("dismissed", "'[]'::jsonb"),
        time_column("made_at", default_now=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.UniqueConstraint("user_id", "day", name="uq_briefs_user_id_day"),
    )

    op.create_table(
        "applications",
        *own_columns(),
        sa.Column(
            "job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("stage", sa.Text(), server_default="applied", nullable=False),
        time_column("applied_at", nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "stage IN ('saved', 'applied', 'interview', 'offer', 'closed')", name="stage"
        ),
        sa.UniqueConstraint("user_id", "job_id", name="uq_applications_user_id_job_id"),
    )

    op.create_table(
        "push_subscriptions",
        *own_columns(),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.Text(), nullable=False),
        sa.Column("auth", sa.Text(), nullable=False),
        # The sign-in this device used: signing it out removes the subscription (FR-095).
        sa.Column("session_family", sa.Uuid()),
        sa.UniqueConstraint("endpoint", name="uq_push_subscriptions_endpoint"),
    )
    op.create_index("ix_push_subscriptions_user_id", "push_subscriptions", ["user_id"])

    op.create_table(
        "notifications",
        *own_columns(),
        sa.Column("kind", sa.Text(), nullable=False),
        # The same event never notifies twice (FR-092).
        sa.Column("dedupe_key", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("attempts", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        time_column("sent_at", nullable=True),
        sa.CheckConstraint("kind IN ('new_job', 'brief', 'ai_limits', 'run_failed')", name="kind"),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'skipped', 'failed', 'expired')", name="status"
        ),
        sa.UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_user_id_dedupe_key"),
    )
    op.create_index(
        "ix_notifications_user_id_status", "notifications", ["user_id", "status", "created_at"]
    )

    op.add_column("user_settings", jsonb("alerts", "'{}'::jsonb"))
    # What the last reading of each source brought (FR-032).
    op.add_column("sources", sa.Column("last_run_jobs", sa.Integer()))
    op.add_column("sources", sa.Column("last_run_errors", sa.Integer()))

    for table, rights in ACCESS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_access ON {table} USING ({OWN_ROWS}) WITH CHECK ({OWN_ROWS})"
        )
        op.execute(f"GRANT {rights} ON {table} TO nxtrole_app")
    op.execute(ACTIVE_USERS)
    op.execute("REVOKE ALL ON FUNCTION active_user_ids() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION active_user_ids() TO nxtrole_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS active_user_ids()")
    op.drop_column("sources", "last_run_errors")
    op.drop_column("sources", "last_run_jobs")
    op.drop_column("user_settings", "alerts")
    for table in reversed(list(ACCESS)):
        op.drop_table(table)
