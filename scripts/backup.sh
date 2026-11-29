#!/bin/sh
# Dumps NxtRole's tables and encrypts them as they are written: no readable copy is ever on
# disk. Needs pg_dump and age. Never prints the database address.
#   BACKUP_DATABASE_URL    the owner's address (the session pooler in production)
#   BACKUP_AGE_RECIPIENT   your age public key (age1...)
#   $1                     the file to write
set -eu
set -o pipefail
: "${BACKUP_DATABASE_URL:?is not set}" "${BACKUP_AGE_RECIPIENT:?is not set}"
out="${1:?say which file to write}"
url=$(printf '%s' "$BACKUP_DATABASE_URL" | sed 's/^postgresql+psycopg:/postgresql:/')

pg_dump --format=custom --no-owner --schema=public --schema=langgraph "$url" |
  age --recipient "$BACKUP_AGE_RECIPIENT" --output "$out.part"
mv "$out.part" "$out"
echo "Backup written and encrypted: $(wc -c <"$out") bytes."
