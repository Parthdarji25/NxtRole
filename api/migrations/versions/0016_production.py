"""for production: nothing for the host's public roles, and when the last run finished

Supabase gives its public roles (`anon`, `authenticated`) rights on new tables. NxtRole
never uses them, so they are taken away (the Data API is switched off as well). The health
check asks when the last scheduled run finished.

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0016"
down_revision: str | Sequence[str] | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CLOSE_PUBLIC_ROLES = """
DO $$
DECLARE
    public_role text;
    area text;
BEGIN
    FOREACH public_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = public_role) THEN
            FOREACH area IN ARRAY ARRAY['public', 'langgraph'] LOOP
                EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM %I', area, public_role);
                EXECUTE format(
                    'REVOKE ALL ON ALL SEQUENCES IN SCHEMA %I FROM %I', area, public_role);
                EXECUTE format(
                    'REVOKE ALL ON ALL FUNCTIONS IN SCHEMA %I FROM %I', area, public_role);
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES IN SCHEMA %I REVOKE ALL ON TABLES FROM %I',
                    area, public_role);
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES IN SCHEMA %I REVOKE ALL ON FUNCTIONS FROM %I',
                    area, public_role);
            END LOOP;
        END IF;
    END LOOP;
END
$$
"""

# A time only: nothing about anyone.
LAST_RUN = """
CREATE FUNCTION last_scheduled_run() RETURNS timestamptz
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
AS $$
    SELECT max(finished_at) FROM agent_runs
    WHERE kind IN ('morning', 'radar') AND status = 'done'
$$
"""


def upgrade() -> None:
    op.execute(CLOSE_PUBLIC_ROLES)
    op.execute(LAST_RUN)
    op.execute("REVOKE ALL ON FUNCTION last_scheduled_run() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION last_scheduled_run() TO nxtrole_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS last_scheduled_run()")
