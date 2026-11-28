"""vectors of meaning for jobs and profiles, and a column for searching by words

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"
OWN_ROWS = f"user_id = {CURRENT_USER}"
# The size of the vectors of BAAI/bge-small-en-v1.5 (D-034).
DIMENSIONS = 384
# A word in the title counts for more than one in the description. Kept up to date by
# PostgreSQL itself.
SEARCH = (
    "setweight(to_tsvector('english', title), 'A') || "
    "setweight(to_tsvector('english', description_text), 'B')"
)


def upgrade() -> None:
    op.add_column("jobs", sa.Column("embedding", Vector(DIMENSIONS)))
    # Which words and which model the vector was made from.
    op.add_column("jobs", sa.Column("embedded_hash", sa.Text()))
    op.add_column("jobs", sa.Column("embedded_with", sa.Text()))
    op.add_column(
        "jobs",
        sa.Column(
            "search",
            postgresql.TSVECTOR(),
            sa.Computed(SEARCH, persisted=True),
            nullable=False,
        ),
    )
    op.create_index("ix_jobs_search", "jobs", ["search"], postgresql_using="gin")
    # An HNSW index finds the nearest vectors without comparing with every one.
    op.create_index(
        "ix_jobs_embedding",
        "jobs",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    op.create_table(
        "profile_embeddings",
        sa.Column(
            "profile_version_id",
            sa.Uuid(),
            sa.ForeignKey("profile_versions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("embedding", Vector(DIMENSIONS), nullable=False),
        sa.Column("embedded_with", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_profile_embeddings_user_id", "profile_embeddings", ["user_id"])
    op.execute("ALTER TABLE profile_embeddings ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY profile_embeddings_access ON profile_embeddings "
        f"USING ({OWN_ROWS}) WITH CHECK ({OWN_ROWS})"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON profile_embeddings TO nxtrole_app")


def downgrade() -> None:
    op.drop_table("profile_embeddings")
    op.drop_index("ix_jobs_embedding", table_name="jobs")
    op.drop_index("ix_jobs_search", table_name="jobs")
    for column in ("search", "embedded_with", "embedded_hash", "embedding"):
        op.drop_column("jobs", column)
