"""sources, companies, jobs, trust checks, watched companies and job choices

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-28
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"
OWN_ROWS = f"user_id = {CURRENT_USER}"
SHARED_OR_OWN = f"added_by_user_id IS NULL OR added_by_user_id = {CURRENT_USER}"


def follows_its_job(table: str) -> str:
    # The query on jobs is itself limited by the jobs policy, so a private job's rows are
    # private too.
    # The table name is one of ours, written below.
    return f"EXISTS (SELECT 1 FROM jobs WHERE jobs.id = {table}.job_id)"  # noqa: S608


# Table -> (what the app's database user may do, which rows it may see and write).
ACCESS = {
    "sources": ("SELECT, UPDATE", "true"),
    "companies": ("SELECT, INSERT, UPDATE", "true"),
    "jobs": ("SELECT, INSERT, UPDATE", SHARED_OR_OWN),
    "job_sightings": ("SELECT, INSERT, UPDATE", follows_its_job("job_sightings")),
    "job_contact_keys": ("SELECT, INSERT, DELETE", follows_its_job("job_contact_keys")),
    "trust_checks": ("SELECT, INSERT, UPDATE", follows_its_job("trust_checks")),
    "company_watches": ("SELECT, INSERT, UPDATE, DELETE", OWN_ROWS),
    "user_job_states": ("SELECT, INSERT, UPDATE", OWN_ROWS),
    "trust_reports": ("SELECT, INSERT", OWN_ROWS),
    "user_settings": ("SELECT, INSERT, UPDATE", OWN_ROWS),
}

# Configuration, not data: the sources NxtRole has an adapter for (D-056).
SOURCES = (
    ("greenhouse", "Greenhouse"),
    ("lever", "Lever"),
    ("ashby", "Ashby"),
    ("manual", "Added by you"),
)


# The scheduled fetch signs in as nobody and may not see anyone's watches. This function
# runs with the owner's rights and gives back company ids only (D-039).
WATCHED_COMPANIES = """
CREATE FUNCTION watched_company_ids() RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT DISTINCT company_id FROM company_watches WHERE NOT paused $$
"""


# AI use is counted for a person. The fetch signs in as nobody, so it asks for one person
# who watches a company, to count its own calls against. Again, an id and nothing else.
A_WATCHER = """
CREATE FUNCTION a_watching_user_id() RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT user_id FROM company_watches WHERE NOT paused
      ORDER BY created_at, user_id LIMIT 1 $$
"""
FUNCTIONS = ("watched_company_ids", "a_watching_user_id")


def one_of(column: str, *values: str) -> str:
    return f"{column} IN (" + ", ".join(f"'{value}'" for value in values) + ")"


def id_column() -> sa.Column[Any]:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True)


def time_column(name: str, *, default_now: bool = False, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.now() if default_now else None,
        nullable=nullable,
    )


def created_columns() -> tuple[sa.Column[Any], sa.Column[Any]]:
    return id_column(), time_column("created_at", default_now=True)


def points_at(
    name: str, target: str, *, cascade: bool = True, nullable: bool = False, key: bool = False
) -> sa.Column[Any]:
    return sa.Column(
        name,
        sa.Uuid(),
        sa.ForeignKey(f"{target}.id", ondelete="CASCADE" if cascade else None),
        nullable=nullable,
        primary_key=key,
    )


def text_column(name: str, *, nullable: bool = False, default: str | None = None) -> sa.Column[Any]:
    return sa.Column(name, sa.Text(), server_default=default, nullable=nullable)


def flag_column(name: str, *, default: bool = False) -> sa.Column[Any]:
    value = sa.text("true" if default else "false")
    return sa.Column(name, sa.Boolean(), server_default=value, nullable=False)


def count_column(name: str, *, small: bool = False, default: int = 0) -> sa.Column[Any]:
    kind = sa.SmallInteger() if small else sa.Integer()
    return sa.Column(name, kind, server_default=sa.text(str(default)), nullable=False)


def upgrade() -> None:
    sources = op.create_table(
        "sources",
        *created_columns(),
        text_column("kind"),
        text_column("name"),
        text_column("status", default="ok"),
        time_column("last_run_at", nullable=True),
        time_column("last_ok_at", nullable=True),
        text_column("last_error", nullable=True),
        time_column("next_retry_at", nullable=True),
        sa.CheckConstraint(
            one_of("kind", "greenhouse", "lever", "ashby", "manual", "email_alert"), name="kind"
        ),
        sa.CheckConstraint(one_of("status", "ok", "paused", "error"), name="status"),
        sa.UniqueConstraint("kind", name="uq_sources_kind"),
        sa.UniqueConstraint("name", name="uq_sources_name"),
    )
    op.bulk_insert(sources, [{"kind": kind, "name": name} for kind, name in SOURCES])

    op.create_table(
        "companies",
        *created_columns(),
        text_column("name"),
        text_column("normalized_name"),
        text_column("domain", nullable=True),
        text_column("careers_url", nullable=True),
        text_column("feed_kind", nullable=True),
        text_column("feed_token", nullable=True),
        time_column("feed_checked_at", nullable=True),
        text_column("feed_error", nullable=True),
        sa.Column("open_jobs", sa.Integer()),
        sa.CheckConstraint(one_of("feed_kind", "greenhouse", "lever", "ashby"), name="feed_kind"),
        sa.CheckConstraint("(feed_kind IS NULL) = (feed_token IS NULL)", name="feed"),
        sa.UniqueConstraint("normalized_name", name="uq_companies_normalized_name"),
    )
    op.create_index(
        "uq_companies_feed_kind_feed_token",
        "companies",
        ["feed_kind", "feed_token"],
        unique=True,
        postgresql_where=sa.text("feed_kind IS NOT NULL"),
    )

    op.create_table(
        "jobs",
        *created_columns(),
        points_at("company_id", "companies", cascade=False),
        points_at("source_id", "sources", cascade=False),
        text_column("external_id"),
        points_at("added_by_user_id", "users", nullable=True),
        text_column("title"),
        text_column("normalized_title"),
        text_column("description_text", default=""),
        text_column("url", nullable=True),
        text_column("apply_url", nullable=True),
        text_column("location_raw", nullable=True),
        text_column("city", nullable=True),
        text_column("country", nullable=True),
        text_column("remote_type", default="unknown"),
        text_column("salary_text", nullable=True),
        sa.Column("salary_min_inr", sa.BigInteger()),
        sa.Column("salary_max_inr", sa.BigInteger()),
        text_column("salary_currency", nullable=True),
        sa.Column("experience_min", sa.SmallInteger()),
        sa.Column("experience_max", sa.SmallInteger()),
        text_column("notice_requirement", nullable=True),
        time_column("posted_at", nullable=True),
        time_column("first_seen_at", default_now=True),
        time_column("last_seen_at", default_now=True),
        time_column("closed_at", nullable=True),
        count_column("missed_runs", small=True),
        text_column("content_hash"),
        text_column("fingerprint"),
        count_column("repost_count"),
        sa.CheckConstraint(
            one_of("remote_type", "onsite", "hybrid", "remote", "unknown"), name="remote_type"
        ),
        sa.CheckConstraint("salary_min_inr <= salary_max_inr", name="salary_order"),
        sa.CheckConstraint("experience_min <= experience_max", name="experience_order"),
        sa.UniqueConstraint("source_id", "external_id", name="uq_jobs_source_id_external_id"),
    )
    op.create_index("ix_jobs_fingerprint", "jobs", ["fingerprint"])
    op.create_index("ix_jobs_company_id_posted_at", "jobs", ["company_id", "posted_at"])
    op.create_index(
        "ix_jobs_first_seen_at_open",
        "jobs",
        ["first_seen_at"],
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_index("ix_jobs_added_by_user_id", "jobs", ["added_by_user_id"])

    op.create_table(
        "job_sightings",
        *created_columns(),
        points_at("job_id", "jobs"),
        points_at("source_id", "sources", cascade=False),
        text_column("external_id"),
        text_column("url", nullable=True),
        time_column("seen_at", default_now=True),
        sa.UniqueConstraint(
            "source_id", "external_id", name="uq_job_sightings_source_id_external_id"
        ),
    )
    op.create_index("ix_job_sightings_job_id", "job_sightings", ["job_id"])

    op.create_table(
        "job_contact_keys",
        *created_columns(),
        points_at("job_id", "jobs"),
        text_column("kind"),
        text_column("value_hash"),
        sa.CheckConstraint(one_of("kind", "whatsapp", "phone", "email", "domain"), name="kind"),
        sa.UniqueConstraint(
            "job_id", "kind", "value_hash", name="uq_job_contact_keys_job_id_kind_value_hash"
        ),
    )
    op.create_index(
        "ix_job_contact_keys_kind_value_hash", "job_contact_keys", ["kind", "value_hash"]
    )

    op.create_table(
        "trust_checks",
        *created_columns(),
        points_at("job_id", "jobs"),
        text_column("rules_version"),
        text_column("level"),
        sa.Column("signals", postgresql.JSONB(), nullable=False),
        sa.Column("ai_signal", postgresql.JSONB()),
        time_column("checked_at", default_now=True),
        sa.CheckConstraint(one_of("level", "high", "check", "risky"), name="level"),
        sa.UniqueConstraint("job_id", "rules_version", name="uq_trust_checks_job_id_rules_version"),
    )

    op.create_table(
        "company_watches",
        *created_columns(),
        points_at("user_id", "users"),
        points_at("company_id", "companies"),
        flag_column("alerts_on", default=True),
        flag_column("paused"),
        sa.UniqueConstraint("user_id", "company_id", name="uq_company_watches_user_id_company_id"),
    )

    op.create_table(
        "user_job_states",
        points_at("user_id", "users", key=True),
        points_at("job_id", "jobs", key=True),
        time_column("seen_at", nullable=True),
        flag_column("saved"),
        flag_column("skipped"),
        text_column("skip_reason", nullable=True),
        flag_column("hidden"),
        text_column("hidden_by", nullable=True),
        flag_column("kept_despite_risky"),
        count_column("version", default=1),
        time_column("updated_at", default_now=True),
        sa.CheckConstraint(
            one_of(
                "skip_reason",
                "location",
                "pay",
                "company_type",
                "role_level",
                "notice_period",
                "other",
            ),
            name="skip_reason",
        ),
    )

    op.create_table(
        "trust_reports",
        *created_columns(),
        points_at("user_id", "users"),
        points_at("job_id", "jobs"),
        text_column("rule"),
        text_column("note", nullable=True),
        text_column("status", default="open"),
        sa.CheckConstraint("status IN ('open', 'test_added')", name="status"),
    )
    op.create_index("ix_trust_reports_user_id", "trust_reports", ["user_id"])

    op.create_table(
        "user_settings",
        points_at("user_id", "users", key=True),
        sa.Column(
            "safety_rules",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        count_column("version", default=1),
        time_column("updated_at", default_now=True),
    )

    for table, (rights, rows) in ACCESS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_access ON {table} USING ({rows}) WITH CHECK ({rows})")
        op.execute(f"GRANT {rights} ON {table} TO nxtrole_app")

    op.execute(WATCHED_COMPANIES)
    op.execute(A_WATCHER)
    for function in FUNCTIONS:
        op.execute(f"REVOKE ALL ON FUNCTION {function}() FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {function}() TO nxtrole_app")


def downgrade() -> None:
    for function in FUNCTIONS:
        op.execute(f"DROP FUNCTION IF EXISTS {function}()")
    # In reverse order, because later tables point at earlier ones. The policies of a job's
    # own tables refer to jobs, so those tables go first too.
    for table in reversed(list(ACCESS)):
        op.drop_table(table)
