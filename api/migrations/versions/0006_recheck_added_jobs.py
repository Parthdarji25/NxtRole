"""the fetch may ask whose hand-added jobs to check again

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Jobs added by hand are private, yet their trust check goes out of date like any other.
# The fetch signs in as nobody: this function runs with the owner's rights and gives back
# user ids only (D-039). The fetch then reads each person's jobs signed in as that person.
JOB_ADDERS = """
CREATE OR REPLACE FUNCTION job_adder_ids() RETURNS SETOF uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
AS $$ SELECT DISTINCT added_by_user_id FROM jobs
      WHERE added_by_user_id IS NOT NULL AND closed_at IS NULL $$
"""


def upgrade() -> None:
    op.execute(JOB_ADDERS)
    op.execute("REVOKE ALL ON FUNCTION job_adder_ids() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION job_adder_ids() TO nxtrole_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS job_adder_ids()")
