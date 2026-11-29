"""Ask NxtRole chats, the note index, contacts, and MCP tokens and calls

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-29
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DIMENSIONS = 384
OWN_ROWS = "user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"
ACCESS = {
    "chats": "SELECT, INSERT, UPDATE, DELETE",
    "chat_messages": "SELECT, INSERT, UPDATE, DELETE",
    "note_chunks": "SELECT, INSERT, UPDATE, DELETE",
    "contacts": "SELECT, INSERT, UPDATE, DELETE",
    # A token is switched off, never deleted, so that its calls keep their name.
    "mcp_tokens": "SELECT, INSERT, UPDATE",
    "mcp_calls": "SELECT, INSERT, DELETE",
}

DOCUMENT_KINDS_BEFORE = (
    "'pack', 'resume', 'cover_letter', 'referral', 'recruiter_reply', 'manager_note', 'negotiation'"
)
DOCUMENT_KINDS_AFTER = f"{DOCUMENT_KINDS_BEFORE}, 'note'"

# Whose token this is, asked before anyone is signed in. It runs with the owner's rights
# and answers only for a hash the caller already holds (D-035).
OWNER_FUNCTION = """
CREATE FUNCTION mcp_token_owner(wanted text)
RETURNS TABLE (token_id uuid, owner_id uuid, token_scopes text[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
AS $$
    SELECT t.id, t.user_id, t.scopes
    FROM mcp_tokens t JOIN users u ON u.id = t.user_id
    WHERE t.token_hash = wanted AND t.revoked_at IS NULL AND u.is_active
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


def jsonb(name: str, default: str) -> sa.Column[Any]:
    return sa.Column(name, postgresql.JSONB(), server_default=sa.text(default), nullable=False)


def words(name: str, default: str = "") -> sa.Column[Any]:
    return sa.Column(name, sa.Text(), server_default=default, nullable=False)


def number(name: str, default: int) -> sa.Column[Any]:
    return sa.Column(name, sa.Integer(), server_default=sa.text(str(default)), nullable=False)


def upgrade() -> None:
    op.drop_constraint("kind", "documents", type_="check")
    op.create_check_constraint("kind", "documents", f"kind IN ({DOCUMENT_KINDS_AFTER})")

    op.create_table(
        "chats",
        *own_columns(),
        words("title"),
        # Older messages in a few words, so that a long chat still fits the AI's limit.
        words("summary"),
        sa.Column("summarised", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        time_column("last_used_at", default_now=True),
    )
    op.create_index("ix_chats_user_id_last_used_at", "chats", ["user_id", "last_used_at"])

    op.create_table(
        "chat_messages",
        *own_columns(),
        link("chat_id", "chats", nullable=False, delete="CASCADE"),
        # The order messages were written in.
        sa.Column("position", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        words("content"),
        words("status", "done"),
        # The tools used, and where the answer's facts came from.
        jsonb("steps", "'[]'::jsonb"),
        jsonb("sources", "'[]'::jsonb"),
        # A change waiting for the owner, and what its card shows.
        link("proposal_id", "proposals"),
        jsonb("card", "'{}'::jsonb"),
        words("problem"),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="role"),
        sa.CheckConstraint("status IN ('writing', 'done', 'stopped', 'failed')", name="status"),
    )
    op.create_index("ix_chat_messages_chat_id_position", "chat_messages", ["chat_id", "position"])

    op.create_table(
        "note_chunks",
        *own_columns(),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(DIMENSIONS)),
        sa.Column("embedded_with", sa.Text()),
        sa.CheckConstraint("source_kind IN ('card', 'interview')", name="source_kind"),
        sa.UniqueConstraint(
            "user_id", "source_kind", "source_id", "position", name="uq_note_chunks_user_id"
        ),
    )

    op.create_table(
        "contacts",
        *own_columns(),
        sa.Column("full_name", sa.Text(), nullable=False),
        words("first_name"),
        words("company_name"),
        # The company's name in one plain form, for matching.
        words("company_key"),
        words("title"),
        sa.Column("connected_on", sa.Date()),
        words("profile_url"),
        time_column("asked_at", nullable=True),
        words("asked_note"),
        # A referral message with "{name}" where the name goes, and the job it is about.
        words("draft"),
        link("draft_job_id", "jobs"),
        number("version", 1),
    )
    op.create_index("ix_contacts_user_id_company_key", "contacts", ["user_id", "company_key"])

    op.create_table(
        "mcp_tokens",
        *own_columns(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("prefix", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("scopes", postgresql.ARRAY(sa.Text()), nullable=False),
        time_column("last_used_at", nullable=True),
        time_column("revoked_at", nullable=True),
        sa.UniqueConstraint("token_hash", name="uq_mcp_tokens_token_hash"),
    )

    op.create_table(
        "mcp_calls",
        *own_columns(),
        link("token_id", "mcp_tokens", nullable=False, delete="CASCADE"),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        number("duration_ms", 0),
        sa.CheckConstraint("status IN ('ok', 'denied', 'error')", name="status"),
    )
    op.create_index("ix_mcp_calls_user_id_created_at", "mcp_calls", ["user_id", "created_at"])

    for table, rights in ACCESS.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_access ON {table} USING ({OWN_ROWS}) WITH CHECK ({OWN_ROWS})"
        )
        op.execute(f"GRANT {rights} ON {table} TO nxtrole_app")
    op.execute(OWNER_FUNCTION)
    op.execute("REVOKE ALL ON FUNCTION mcp_token_owner(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION mcp_token_owner(text) TO nxtrole_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS mcp_token_owner(text)")
    for table in reversed(list(ACCESS)):
        op.drop_table(table)
    op.execute("DELETE FROM documents WHERE kind = 'note'")
    op.drop_constraint("kind", "documents", type_="check")
    op.create_check_constraint("kind", "documents", f"kind IN ({DOCUMENT_KINDS_BEFORE})")
