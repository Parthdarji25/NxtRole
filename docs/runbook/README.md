# Runbook

What to do, step by step, for putting NxtRole online and for when something goes wrong.

Status, 30 Nov 2026: **nothing here has been run against a real host.** The code, the workflows and the practice backup and restore are tested on the laptop. No cloud account exists yet.

| When | Page |
|---|---|
| Putting NxtRole online, and every later release | [deploy.md](deploy.md) |
| A release broke something | [rollback.md](rollback.md) |
| Backups, and getting data back | [backup-restore.md](backup-restore.md) |
| Something stopped working | [incidents.md](incidents.md) |
| Changing a key or password | [rotate-secrets.md](rotate-secrets.md) |

## Rules that always apply

- **You type every secret yourself**, into `api/.env.production` (git ignores it), Vercel or GitHub. Never paste one into a chat.
- **Practise on nothing real first.** A preview or a trial gets its own empty database, never the production one.
- After any change to settings, run `check-config` ([deploy.md](deploy.md) step 6). It names what is wrong and never prints a value.
