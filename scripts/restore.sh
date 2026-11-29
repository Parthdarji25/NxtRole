#!/bin/sh
# Restores an encrypted backup into an EMPTY database. It refuses any database that already
# has tables, so it cannot overwrite one. Needs psql, pg_restore and age.
#   RESTORE_DATABASE_URL   the new database's owner address
#   BACKUP_AGE_KEY_FILE    the file with your age private key
#   $1                     the backup file
set -eu
set -o pipefail
: "${RESTORE_DATABASE_URL:?is not set}" "${BACKUP_AGE_KEY_FILE:?is not set}"
file="${1:?say which backup file}"
url=$(printf '%s' "$RESTORE_DATABASE_URL" | sed 's/^postgresql+psycopg:/postgresql:/')

tables=$(psql "$url" -tAc "SELECT count(*) FROM information_schema.tables WHERE table_schema IN ('public', 'langgraph')")
if [ "$tables" != "0" ]; then
  echo "That database already has tables. Restore into a new, empty one." >&2
  exit 1
fi

# What the tables need and the dump does not carry.
psql "$url" --quiet -v ON_ERROR_STOP=1 \
  -c "CREATE EXTENSION IF NOT EXISTS vector" \
  -c "CREATE EXTENSION IF NOT EXISTS citext" \
  -c "DO \$\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nxtrole_app') THEN CREATE ROLE nxtrole_app NOLOGIN; END IF; END \$\$"

plain=$(mktemp)
trap 'rm -f "$plain" "$plain.list"' EXIT
age --decrypt --identity "$BACKUP_AGE_KEY_FILE" --output "$plain" "$file"
# The "public" schema exists in every new database. Default rights belong to the new host,
# and only the host may set them.
pg_restore --list "$plain" | grep -v -e " SCHEMA - public " -e " DEFAULT ACL " >"$plain.list"
pg_restore --no-owner --exit-on-error --use-list "$plain.list" --dbname "$url" "$plain"

# A host such as Supabase gives its public roles rights on every new table. Take them away
# again, as migration 0016 does.
psql "$url" --quiet -v ON_ERROR_STOP=1 <<'SQL'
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
$$;
SQL
echo "Restored. Check it with: uv run alembic current"
