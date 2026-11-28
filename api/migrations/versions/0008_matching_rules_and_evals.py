"""scores, labels and test runs; rules made from the search settings; who can be scored

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-29
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"
OWN_ROWS = f"user_id = {CURRENT_USER}"

# Table -> what the app's database user may do with its own rows.
ACCESS = {
    "job_scores": "SELECT, INSERT, UPDATE",
    "eval_labels": "SELECT, INSERT, UPDATE, DELETE",
    "eval_runs": "SELECT, INSERT",
}
# Made from the search settings: one of each per person.
PREFERENCE_KINDS = (
    "'min_fixed_pay', 'work_modes', 'places', 'experience', 'notice_period', 'exclude_company_type'"
)

# Settings saved before this phase get the rules they describe (D-060).
BACKFILL = (
    """
    INSERT INTO rules (user_id, kind, value, origin)
    SELECT user_id, 'places', jsonb_build_object('places', to_jsonb(places)), 'you'
    FROM search_preferences WHERE cardinality(places) > 0
    ON CONFLICT DO NOTHING
    """,
    """
    INSERT INTO rules (user_id, kind, value, origin)
    SELECT user_id, 'experience',
           jsonb_build_object('min', experience_min, 'max', experience_max), 'you'
    FROM search_preferences
    WHERE experience_min IS NOT NULL OR experience_max IS NOT NULL
    ON CONFLICT DO NOTHING
    """,
    """
    INSERT INTO rules (user_id, kind, value, origin)
    SELECT user_id, 'notice_period', jsonb_build_object('days', notice_days), 'you'
    FROM search_preferences WHERE notice_days IS NOT NULL
    ON CONFLICT DO NOTHING
    """,
)

# The scoring command signs in as nobody. This runs with the owner's rights and gives back
# the ids of people with an approved profile, and nothing else (D-039).
PROFILED_USERS = """
CREATE FUNCTION profiled_user_ids() RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT user_id FROM profile_versions WHERE status = 'approved' ORDER BY user_id $$
"""


def own_columns() -> list[sa.Column[Any]]:
    return [
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
    ]


def job_column() -> sa.Column[Any]:
    return sa.Column(
        "job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "job_scores",
        *own_columns(),
        job_column(),
        sa.Column(
            "profile_version_id",
            sa.Uuid(),
            sa.ForeignKey("profile_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("input_hash", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), server_default="", nullable=False),
        sa.Column("score_a", sa.SmallInteger()),
        sa.Column("score_b", sa.SmallInteger()),
        sa.Column("score", sa.SmallInteger()),
        sa.Column("unsure", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("reasons", postgresql.JSONB(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column(
            "missing_skills", postgresql.JSONB(), server_default=sa.text("'[]'"), nullable=False
        ),
        sa.Column("outside_rules", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("score_a BETWEEN 0 AND 100", name="score_a"),
        sa.CheckConstraint("score_b BETWEEN 0 AND 100", name="score_b"),
        sa.CheckConstraint("score BETWEEN 0 AND 100", name="score"),
        sa.UniqueConstraint(
            "user_id",
            "job_id",
            "profile_version_id",
            "prompt_version",
            name="uq_job_scores_user_id_job_id_profile_version_id_prompt_version",
        ),
    )
    op.create_index("ix_job_scores_user_id_score", "job_scores", ["user_id", "score"])
    op.create_index("ix_job_scores_job_id", "job_scores", ["job_id"])
    op.create_table(
        "eval_labels",
        *own_columns(),
        job_column(),
        sa.Column("label", sa.Text(), nullable=False),
        sa.CheckConstraint("label IN ('good', 'not_for_me')", name="label"),
        sa.UniqueConstraint("user_id", "job_id", name="uq_eval_labels_user_id_job_id"),
    )
    op.create_table(
        "eval_runs",
        *own_columns(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("compared", sa.Integer(), nullable=False),
        sa.Column("agreed", sa.Integer(), nullable=False),
        sa.Column("passed", sa.Boolean()),
        sa.Column("prompt_version", sa.Text(), nullable=False),
    )
    op.create_index(
        "ix_eval_runs_user_id_kind_created_at", "eval_runs", ["user_id", "kind", "created_at"]
    )
    for table, rights in ACCESS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_access ON {table} USING ({OWN_ROWS}) WITH CHECK ({OWN_ROWS})"
        )
        op.execute(f"GRANT {rights} ON {table} TO nxtrole_app")

    # A removed rule is kept, so that Undo can bring it back.
    op.add_column(
        "rules",
        sa.Column("removed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    # One rule of each kind made from the search settings; any number of the others.
    op.drop_index("uq_rules_user_id_kind_you", table_name="rules")
    op.create_index(
        "uq_rules_user_id_kind_you",
        "rules",
        ["user_id", "kind"],
        unique=True,
        postgresql_where=sa.text(f"origin = 'you' AND kind IN ({PREFERENCE_KINDS})"),
    )
    for statement in BACKFILL:
        op.execute(statement)

    op.execute(PROFILED_USERS)
    op.execute("REVOKE ALL ON FUNCTION profiled_user_ids() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION profiled_user_ids() TO nxtrole_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS profiled_user_ids()")
    # Rules of kinds this phase added would break the old one-of-each index.
    # The list is written above, not taken from any input.
    op.execute(f"DELETE FROM rules WHERE kind NOT IN ({PREFERENCE_KINDS}) OR origin <> 'you'")  # noqa: S608
    op.execute("DELETE FROM rules WHERE kind IN ('places', 'experience', 'notice_period')")
    op.execute("DELETE FROM rules WHERE removed")
    op.drop_column("rules", "removed")
    op.drop_index("uq_rules_user_id_kind_you", table_name="rules")
    op.create_index(
        "uq_rules_user_id_kind_you",
        "rules",
        ["user_id", "kind"],
        unique=True,
        postgresql_where=sa.text("origin = 'you'"),
    )
    for table in reversed(list(ACCESS)):
        op.drop_table(table)
