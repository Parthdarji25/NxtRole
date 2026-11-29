"""agents: saved progress, drafts and their versions, company research, mock interviews

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-29
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from langgraph.checkpoint.postgres.base import BasePostgresSaver
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"
OWN_ROWS = f"user_id = {CURRENT_USER}"
ACCESS = {
    "documents": "SELECT, INSERT, UPDATE, DELETE",
    "document_versions": "SELECT, INSERT, UPDATE, DELETE",
    "mock_interviews": "SELECT, INSERT, UPDATE, DELETE",
    "prepare_plans": "SELECT, INSERT, UPDATE, DELETE",
}
CHECKPOINT_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
# A saved step belongs to whoever owns the run it is about.
OWN_RUN = (
    # Our own constants only: nothing from outside is joined into this.
    "EXISTS (SELECT 1 FROM public.agent_runs r "  # noqa: S608
    f"WHERE r.id::text = thread_id AND r.user_id = {CURRENT_USER})"
)
# Deleting a run (or its owner's account) deletes the saved steps with it.
FORGET = """
CREATE FUNCTION forget_agent_steps() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $$
BEGIN
    DELETE FROM langgraph.checkpoint_writes WHERE thread_id = OLD.id::text;
    DELETE FROM langgraph.checkpoint_blobs WHERE thread_id = OLD.id::text;
    DELETE FROM langgraph.checkpoints WHERE thread_id = OLD.id::text;
    RETURN OLD;
END
$$
"""

KINDS_BEFORE = "'morning', 'radar'"
KINDS_AFTER = f"{KINDS_BEFORE}, 'pack', 'research'"
STATUS_BEFORE = "'running', 'done', 'failed'"
STATUS_AFTER = f"{STATUS_BEFORE}, 'queued', 'waiting_approval', 'cancelled'"
DOCUMENT_KINDS = (
    "'pack', 'resume', 'cover_letter', 'referral', 'recruiter_reply', 'manager_note', 'negotiation'"
)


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


def jsonb(name: str, default: str) -> sa.Column[Any]:
    return sa.Column(name, postgresql.JSONB(), server_default=sa.text(default), nullable=False)


def words(name: str, default: str = "") -> sa.Column[Any]:
    return sa.Column(name, sa.Text(), server_default=default, nullable=False)


def number(name: str, default: int) -> sa.Column[Any]:
    return sa.Column(name, sa.Integer(), server_default=sa.text(str(default)), nullable=False)


def upgrade() -> None:
    op.drop_constraint("kind", "agent_runs", type_="check")
    op.create_check_constraint("kind", "agent_runs", f"kind IN ({KINDS_AFTER})")
    op.drop_constraint("status", "agent_runs", type_="check")
    op.create_check_constraint("status", "agent_runs", f"status IN ({STATUS_AFTER})")
    # What an agent was asked, the steps it took, and the tokens it used.
    op.add_column("agent_runs", jsonb("input", "'{}'::jsonb"))
    op.add_column("agent_runs", jsonb("steps", "'[]'::jsonb"))
    op.add_column("agent_runs", number("tokens", 0))
    # When an agent last took the run, so that one cut off by a restart can be picked up.
    op.add_column("agent_runs", time_column("claimed_at", nullable=True))

    op.create_table(
        "company_briefs",
        sa.Column(
            "company_id",
            sa.Uuid(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        # Public information only, shared by everyone who looks at the company.
        jsonb("brief", "'{}'::jsonb"),
        jsonb("sources", "'[]'::jsonb"),
        number("tool_calls", 0),
        time_column("made_at", default_now=True),
    )
    # Public information: anyone signed in may read it and refresh it, nobody else.
    signed_in = f"{CURRENT_USER} IS NOT NULL"
    op.execute("ALTER TABLE company_briefs ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY company_briefs_access ON company_briefs "
        f"USING ({signed_in}) WITH CHECK ({signed_in})"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON company_briefs TO nxtrole_app")

    op.create_table(
        "documents",
        *own_columns(),
        sa.Column("kind", sa.Text(), nullable=False),
        link("job_id", "jobs", delete="CASCADE"),
        link("application_id", "applications", delete="CASCADE"),
        words("title"),
        words("status", "draft"),
        words("tone", "warm"),
        # The version shown now.
        number("current", 1),
        link("run_id", "agent_runs"),
        sa.Column("removed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        number("version", 1),
        sa.CheckConstraint(f"kind IN ({DOCUMENT_KINDS})", name="kind"),
        sa.CheckConstraint(
            "status IN ('making', 'draft', 'approved', 'sent', 'failed')", name="status"
        ),
        sa.CheckConstraint("tone IN ('warm', 'formal', 'brief')", name="tone"),
    )
    op.create_index("ix_documents_user_id_status", "documents", ["user_id", "status"])
    # One live pack per job.
    op.create_index(
        "uq_documents_pack",
        "documents",
        ["user_id", "job_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'pack' AND NOT removed AND status <> 'failed'"),
    )

    op.create_table(
        "document_versions",
        *own_columns(),
        link("document_id", "documents", nullable=False, delete="CASCADE"),
        sa.Column("number", sa.Integer(), nullable=False),
        jsonb("body", "'{}'::jsonb"),
        jsonb("checks", "'{}'::jsonb"),
        words("made_by", "you"),
        words("model"),
        sa.UniqueConstraint("document_id", "number", name="uq_document_versions_document_id"),
    )

    op.create_table(
        "mock_interviews",
        *own_columns(),
        link("application_id", "applications", nullable=False, delete="CASCADE"),
        jsonb("questions", "'[]'::jsonb"),
        # [{index, answer, feedback}], one per question answered.
        jsonb("answers", "'[]'::jsonb"),
        number("version", 1),
    )

    op.create_table(
        "prepare_plans",
        *own_columns(),
        link("application_id", "applications", nullable=False, delete="CASCADE"),
        # The sections of the brief the owner has read.
        jsonb("done", "'[]'::jsonb"),
        jsonb("predicted", "'[]'::jsonb"),
        sa.UniqueConstraint("application_id", name="uq_prepare_plans_application_id"),
    )

    op.add_column("user_settings", jsonb("agents", "'{}'::jsonb"))

    for table, rights in ACCESS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_access ON {table} USING ({OWN_ROWS}) WITH CHECK ({OWN_ROWS})"
        )
        op.execute(f"GRANT {rights} ON {table} TO nxtrole_app")

    # Where agents save their progress: the library's own tables, in a schema of their own.
    # "CREATE INDEX CONCURRENTLY" cannot run inside a transaction.
    op.execute("CREATE SCHEMA langgraph")
    op.execute("GRANT USAGE ON SCHEMA langgraph TO nxtrole_app")
    with op.get_context().autocommit_block():
        op.execute("SET search_path = langgraph, public")
        for step, statement in enumerate(BasePostgresSaver.MIGRATIONS):
            op.execute(statement)
            record = "INSERT INTO langgraph.checkpoint_migrations (v) VALUES"
            op.execute(f"{record} ({step})")
        op.execute("SET search_path = public")
    for table in CHECKPOINT_TABLES:
        name = f"langgraph.{table}"
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_access ON {name} USING ({OWN_RUN}) WITH CHECK ({OWN_RUN})"
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {name} TO nxtrole_app")
    op.execute("GRANT SELECT ON langgraph.checkpoint_migrations TO nxtrole_app")
    op.execute(FORGET)
    op.execute("REVOKE ALL ON FUNCTION forget_agent_steps() FROM PUBLIC")
    op.execute(
        "CREATE TRIGGER agent_runs_forget_steps AFTER DELETE ON agent_runs "
        "FOR EACH ROW EXECUTE FUNCTION forget_agent_steps()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER agent_runs_forget_steps ON agent_runs")
    op.execute("DROP FUNCTION forget_agent_steps()")
    op.execute("DROP SCHEMA langgraph CASCADE")
    op.drop_column("user_settings", "agents")
    for table in ("prepare_plans", "mock_interviews", "document_versions", "documents"):
        op.drop_table(table)
    op.drop_table("company_briefs")
    for column in ("claimed_at", "tokens", "steps", "input"):
        op.drop_column("agent_runs", column)
    op.execute(f"DELETE FROM agent_runs WHERE kind NOT IN ({KINDS_BEFORE})")  # noqa: S608
    op.execute(
        f"UPDATE agent_runs SET status = 'failed' WHERE status NOT IN ({STATUS_BEFORE})"  # noqa: S608
    )
    op.drop_constraint("status", "agent_runs", type_="check")
    op.create_check_constraint("status", "agent_runs", f"status IN ({STATUS_BEFORE})")
    op.drop_constraint("kind", "agent_runs", type_="check")
    op.create_check_constraint("kind", "agent_runs", f"kind IN ({KINDS_BEFORE})")
