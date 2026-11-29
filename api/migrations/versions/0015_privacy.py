"""delete my account, and retention clean-up

Two database functions run with the owner's rights, because the app's limited user may not
remove these rows itself. Each acts only on the signed-in user (D-068).

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ME = "NULLIF(current_setting('app.user_id', true), '')::uuid"

# Everything a person has cascades from their row: their jobs, files, chats and agent steps.
DELETE_ACCOUNT = f"""
CREATE FUNCTION delete_my_account() RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $$
DECLARE removed integer;
BEGIN
    DELETE FROM users WHERE id = {ME};
    GET DIAGNOSTICS removed = ROW_COUNT;
    RETURN removed = 1;
END
$$
"""  # noqa: S608  (a constant of ours)

# The periods of docs/DATABASE_SCHEMA.md section 5. Chats and email facts are removed by
# the app itself.
FORGET_OLD = f"""
CREATE FUNCTION forget_old_records(moment timestamptz) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $$
DECLARE
    me uuid := {ME};
    total integer := 0;
    found integer;
BEGIN
    IF me IS NULL THEN
        RETURN 0;
    END IF;
    DELETE FROM mcp_calls WHERE user_id = me AND created_at < moment - interval '90 days';
    GET DIAGNOSTICS found = ROW_COUNT;
    total := total + found;
    DELETE FROM ai_usage WHERE user_id = me AND day < (moment - interval '400 days')::date;
    GET DIAGNOSTICS found = ROW_COUNT;
    total := total + found;
    DELETE FROM agent_runs WHERE user_id = me AND created_at < moment - interval '180 days';
    GET DIAGNOSTICS found = ROW_COUNT;
    total := total + found;
    DELETE FROM idempotency_keys WHERE user_id = me AND expires_at < moment;
    GET DIAGNOSTICS found = ROW_COUNT;
    RETURN total + found;
END
$$
"""  # noqa: S608  (a constant of ours)

# The words of jobs closed for 60 days that nobody saved or applied to. The empty hash makes
# a job that is listed again be read afresh.
TRIM_JOBS = """
CREATE FUNCTION trim_closed_jobs(moment timestamptz) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
AS $$
DECLARE found integer;
BEGIN
    UPDATE jobs j
    SET description_text = '', content_hash = '', embedding = NULL, embedded_hash = NULL
    WHERE j.closed_at < moment - interval '60 days'
      AND j.description_text <> ''
      AND NOT EXISTS (SELECT 1 FROM applications a WHERE a.job_id = j.id)
      AND NOT EXISTS (SELECT 1 FROM user_job_states s WHERE s.job_id = j.id AND s.saved)
      AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.job_id = j.id);
    GET DIAGNOSTICS found = ROW_COUNT;
    RETURN found;
END
$$
"""

FUNCTIONS = (
    ("delete_my_account()", DELETE_ACCOUNT),
    ("forget_old_records(timestamptz)", FORGET_OLD),
    ("trim_closed_jobs(timestamptz)", TRIM_JOBS),
)


def upgrade() -> None:
    for name, statement in FUNCTIONS:
        op.execute(statement)
        op.execute(f"REVOKE ALL ON FUNCTION {name} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {name} TO nxtrole_app")


def downgrade() -> None:
    for name, _ in FUNCTIONS:
        op.execute(f"DROP FUNCTION IF EXISTS {name}")
