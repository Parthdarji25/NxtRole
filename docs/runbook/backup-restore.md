# Backups and restores

A *backup* is a copy taken now. A *restore* is turning that copy back into a working database. A backup you have never restored is only a hope.

## What is backed up

| Data | Backed up | Notes |
|---|---|---|
| Database (every NxtRole table) | Yes, nightly at 02:00 IST | Encrypted with your public key as it is written; kept 30 days as a private GitHub artifact |
| Uploaded files (resumes, offer letters) | **No** | Keep your own originals, or use Settings, Accounts, **Export my data**, which includes them (KI-089) |
| The list of uploaded files | Yes | The database table `files` names every one |
| Settings and secrets | No | Your password manager holds them |

## Once: make your keys

*age* is a small encryption tool with two keys: the **public** one can only lock; the **private** one unlocks.

In Ubuntu (`wsl`):

```bash
sudo apt install age
age-keygen -o nxtrole-backup-key.txt
```

It prints `Public key: age1...`. Put that in the GitHub variable `BACKUP_AGE_RECIPIENT`. Move the whole key file into your password manager (or an encrypted drive) and delete the copy in Ubuntu. **If you lose it, no backup can ever be opened.** Never put it in the repository or GitHub.

Then set the variable `NXTROLE_BACKUPS` = `on`. From then on the **Health check** fails if no backup has succeeded for 36 hours.

## Restore

Restore only into a **new, empty** database (a new Supabase project). The script refuses one that has tables.

1. GitHub, Actions, **Nightly backup**, the run you want, download `database-backup` and unzip it.
2. Put the key file back on the computer for the moment.
3. In Ubuntu, from the repository folder (`cd "/mnt/c/.../NxtRole"`), type the new project's **session pooler** address when asked (it is not shown or saved):

```bash
read -rsp "New database address: " RESTORE_DATABASE_URL; echo; export RESTORE_DATABASE_URL
docker run --rm -e RESTORE_DATABASE_URL -e BACKUP_AGE_KEY_FILE=/key.txt \
  -v "$PWD/scripts:/scripts:ro" \
  -v "/path/to/nxtrole-backup-key.txt:/key.txt:ro" \
  -v "/path/to/nxtrole-DATE.dump.age:/backup.dump.age:ro" \
  postgres:17-alpine \
  sh -c 'apk add --quiet --no-cache age && sh /scripts/restore.sh /backup.dump.age'
unset RESTORE_DATABASE_URL
```

4. In the new project, give `nxtrole_app` a password ([deploy.md](deploy.md) step 3), create the private bucket, and check `uv run alembic current` shows the latest revision.
5. Delete the key file copy and the downloaded backup.

If Supabase moves to a newer PostgreSQL version than 17, change the image tag here and in `backup.yml`.

## Practise on the laptop

```powershell
cd api
uv run python -m tests.restore_drill
```

It uses the **test** database only: it adds made-up rows, backs them up with the same scripts, restores into a temporary database, compares every table's row count and removes what it made. Run on 30 Nov 2026: 56 tables, 114 rows, the same in both. A restore into a real Supabase project has not been tried.

**Once a month:** download the newest backup and restore it into a scratch project, or at least run the practice above.
