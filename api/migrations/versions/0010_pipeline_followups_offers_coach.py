"""the full pipeline, follow-up drafts, offer letters, the interview log, tasks and the coach

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-29
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"
OWN_ROWS = f"user_id = {CURRENT_USER}"

# Table -> what the app's database user may do with its own rows.
ACCESS = {
    "follow_up_drafts": "SELECT, INSERT, UPDATE, DELETE",
    "offer_letters": "SELECT, INSERT, UPDATE, DELETE",
    "interview_logs": "SELECT, INSERT, UPDATE, DELETE",
    "interview_questions": "SELECT, INSERT, UPDATE, DELETE",
    "tasks": "SELECT, INSERT, UPDATE, DELETE",
    "coach_advice": "SELECT, INSERT, UPDATE, DELETE",
}

KINDS_BEFORE = "'new_job', 'brief', 'ai_limits', 'run_failed'"
KINDS_AFTER = f"{KINDS_BEFORE}, 'follow_up', 'interview', 'offer'"

# Who a scheduled run has work for: from now also anyone with an open application.
ACTIVE_USERS = """
CREATE OR REPLACE FUNCTION active_user_ids() RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
AS $$
    SELECT id FROM users WHERE is_active AND id IN (
        SELECT user_id FROM company_watches
        UNION SELECT user_id FROM profile_versions WHERE status = 'approved'
        UNION SELECT added_by_user_id FROM jobs WHERE added_by_user_id IS NOT NULL
        UNION SELECT user_id FROM background_jobs
              WHERE user_id IS NOT NULL AND state IN ('queued', 'running')
        {more}
    )
    ORDER BY id
$$
"""
APPLYING = "UNION SELECT user_id FROM applications WHERE stage <> 'closed' AND NOT removed"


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


def of_application(*, unique: bool = False) -> sa.Column[Any]:
    return sa.Column(
        "application_id",
        sa.Uuid(),
        sa.ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        unique=unique,
    )


def jsonb(name: str, default: str | None = None) -> sa.Column[Any]:
    return sa.Column(
        name,
        postgresql.JSONB(),
        server_default=sa.text(default) if default else None,
        nullable=default is None,
    )


def number(name: str, default: int) -> sa.Column[Any]:
    return sa.Column(name, sa.Integer(), server_default=sa.text(str(default)), nullable=False)


def flag(name: str) -> sa.Column[Any]:
    return sa.Column(name, sa.Boolean(), server_default=sa.text("false"), nullable=False)


def words(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.Text(), server_default=None if nullable else "", nullable=nullable)


def upgrade() -> None:
    # The pipeline: one card per application.
    op.add_column("applications", words("closed_reason", nullable=True))
    op.add_column("applications", time_column("replied_at", nullable=True))
    op.add_column("applications", time_column("stage_at", default_now=True))
    op.add_column("applications", words("notes"))
    op.add_column("applications", jsonb("rounds", "'[]'::jsonb"))
    op.add_column("applications", jsonb("offer"))
    op.add_column("applications", jsonb("followup", "'{}'::jsonb"))
    # The profile that was approved when the application was sent.
    op.add_column("applications", sa.Column("profile_version", sa.Integer()))
    op.add_column(
        "applications",
        sa.Column(
            "reapply_of_id", sa.Uuid(), sa.ForeignKey("applications.id", ondelete="SET NULL")
        ),
    )
    op.add_column("applications", flag("removed"))
    op.create_check_constraint(
        "closed_reason",
        "applications",
        "closed_reason IN ('rejected', 'withdrawn', 'ghosted', 'declined', 'accepted')",
    )
    # A job can be applied to again once the earlier card is closed.
    op.drop_constraint("uq_applications_user_id_job_id", "applications", type_="unique")
    op.create_index(
        "uq_applications_open",
        "applications",
        ["user_id", "job_id"],
        unique=True,
        postgresql_where=sa.text("stage <> 'closed' AND NOT removed"),
    )
    op.create_index("ix_applications_user_id_stage", "applications", ["user_id", "stage"])
    # History about applications was filed under the job; it belongs to the card.
    op.execute(
        "UPDATE events SET target_id = a.id FROM applications a "
        "WHERE events.target_type = 'application' AND events.target_id = a.job_id "
        "AND events.user_id = a.user_id"
    )
    # Jobs saved earlier appear in the Saved column.
    op.execute(
        "INSERT INTO applications (user_id, job_id, stage) "
        "SELECT s.user_id, s.job_id, 'saved' FROM user_job_states s WHERE s.saved "
        "AND NOT EXISTS (SELECT 1 FROM applications a "
        "WHERE a.user_id = s.user_id AND a.job_id = s.job_id)"
    )

    op.create_table(
        "follow_up_drafts",
        *own_columns(),
        of_application(),
        sa.Column("kind", sa.Text(), nullable=False),
        words("subject"),
        words("body"),
        words("prompt_version"),
        words("model"),
        sa.CheckConstraint("kind IN ('nudge_1', 'nudge_2')", name="kind"),
        sa.UniqueConstraint(
            "application_id", "kind", name="uq_follow_up_drafts_application_id_kind"
        ),
    )

    op.create_table(
        "offer_letters",
        *own_columns(),
        of_application(unique=True),
        # The words of the letter with identity removed. The file itself is not kept.
        sa.Column("redacted_text", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        jsonb("clauses", "'[]'::jsonb"),
        jsonb("questions", "'[]'::jsonb"),
        words("prompt_version"),
        words("model"),
        sa.CheckConstraint("status IN ('done', 'waiting')", name="status"),
    )

    op.create_table(
        "interview_logs",
        *own_columns(),
        words("company"),
        words("role"),
        sa.Column("held_on", sa.Date(), nullable=False),
        words("round"),
        words("outcome"),
        words("feedback"),
        flag("removed"),
        number("version", 1),
        sa.CheckConstraint(
            "outcome IN ('waiting', 'upcoming', 'cleared', 'rejected')", name="outcome"
        ),
    )
    op.create_index("ix_interview_logs_user_id_held_on", "interview_logs", ["user_id", "held_on"])

    op.create_table(
        "interview_questions",
        *own_columns(),
        sa.Column(
            "log_id",
            sa.Uuid(),
            sa.ForeignKey("interview_logs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        number("position", 0),
        words("text"),
        words("answer"),
        words("better"),
        words("improve"),
        words("topic"),
        flag("improved"),
        number("version", 1),
    )
    op.create_index("ix_interview_questions_log_id", "interview_questions", ["log_id"])

    op.create_table(
        "tasks",
        *own_columns(),
        sa.Column("kind", sa.Text(), nullable=False),
        # What it is about, so asking twice makes one task.
        sa.Column("key", sa.Text(), nullable=False),
        words("title"),
        sa.Column("due_on", sa.Date()),
        flag("done"),
        flag("removed"),
        number("version", 1),
        sa.CheckConstraint("kind IN ('coach', 'learn')", name="kind"),
        sa.UniqueConstraint("user_id", "key", name="uq_tasks_user_id_key"),
    )

    op.create_table(
        "coach_advice",
        *own_columns(),
        sa.Column("week", sa.Date(), nullable=False),
        # The numbers the words were written from: new numbers need new words.
        sa.Column("numbers_hash", sa.Text(), nullable=False),
        words("headline"),
        words("advice"),
        words("model"),
        sa.UniqueConstraint("user_id", "week", name="uq_coach_advice_user_id_week"),
    )

    op.drop_constraint("kind", "notifications", type_="check")
    op.create_check_constraint("kind", "notifications", f"kind IN ({KINDS_AFTER})")

    op.execute(ACTIVE_USERS.format(more=APPLYING))

    for table, rights in ACCESS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_access ON {table} USING ({OWN_ROWS}) WITH CHECK ({OWN_ROWS})"
        )
        op.execute(f"GRANT {rights} ON {table} TO nxtrole_app")


def downgrade() -> None:
    op.execute(ACTIVE_USERS.format(more=""))
    for table in reversed(list(ACCESS)):
        op.drop_table(table)
    op.execute(f"DELETE FROM notifications WHERE kind NOT IN ({KINDS_BEFORE})")  # noqa: S608
    op.drop_constraint("kind", "notifications", type_="check")
    op.create_check_constraint("kind", "notifications", f"kind IN ({KINDS_BEFORE})")
    op.drop_index("ix_applications_user_id_stage", "applications")
    op.drop_index("uq_applications_open", "applications")
    # One card per job again: the newest is kept.
    op.execute(
        "DELETE FROM applications a USING applications b WHERE a.user_id = b.user_id "
        "AND a.job_id = b.job_id AND (a.created_at, a.id) < (b.created_at, b.id)"
    )
    op.create_unique_constraint(
        "uq_applications_user_id_job_id", "applications", ["user_id", "job_id"]
    )
    op.drop_constraint("closed_reason", "applications", type_="check")
    for column in (
        "removed",
        "reapply_of_id",
        "profile_version",
        "followup",
        "offer",
        "rounds",
        "notes",
        "stage_at",
        "replied_at",
        "closed_reason",
    ):
        op.drop_column("applications", column)
    op.execute(
        "UPDATE events SET target_id = a.job_id FROM applications a "
        "WHERE events.target_type = 'application' AND events.target_id = a.id "
        "AND events.user_id = a.user_id"
    )
