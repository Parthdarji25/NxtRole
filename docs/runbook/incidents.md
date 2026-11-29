# When something stops working

Start here: open `<your address>/api/health/ready` and `/api/health/schedule`. Then look at the **Agent log** (top bar; what the last runs did), Vercel's Logs, and GitHub's Actions tab. Logs never contain resume text, email addresses or keys.

| What you see | Meaning |
|---|---|
| `/ready` says the database is unreachable | "Database paused" below |
| `/ready` says Redis is unreachable | "Redis down" |
| `/schedule` says `schedule_late` | "The schedule is not running" |
| `/schedule` says `never` | No scheduled run has finished yet |

## The backup check fails

The health check fails with "No backup has succeeded" or "too long ago": open Actions, **Nightly backup**, and read the last run. Common causes: `BACKUP_AGE_RECIPIENT` or `MIGRATION_DATABASE_URL` missing, the database paused, or a newer PostgreSQL version than the image in `backup.yml`. Fix, then **Run workflow**.

## AI limits used up

**Signs:** banners say drafts or scores are waiting; Settings, AI models, shows the day's use.
**Do:** nothing. The free allowance returns the next day and scheduled runs finish the waiting work. Everything that does not need AI keeps working. If it happens most days, ask for fewer packs, or lower `SCORE_LIMIT`.

## A job source is paused

**Signs:** "Source paused" on Jobs.
**Do:** wait for the next run, or press **Retry now**. If it stays paused, open the company's job board in a browser: if the address changed, remove the company and add it again; if the company left that job system, remove it. Never work around a block (golden rule 5).

## The database is paused or unreachable

**Cause:** a free Supabase project pauses after about a week without use. The scheduled runs normally keep it awake.
**Do:** Supabase dashboard, **Restore project**; wait a few minutes; check `/ready`. Then find out why the schedule stopped. If the address or password changed, update it in Vercel and GitHub and redeploy.

## Redis down

**Signs:** sign-in or actions answer "try again", runs stop at the start.
**Do:** check the Upstash dashboard and the month's command count (500,000 free). NxtRole keeps its data in PostgreSQL, so nothing is lost. If the limit is used up, run the radar less often until the month ends, or create a new free database and change `REDIS_URL`.

## Phone alerts do not arrive

1. Settings, Notifications: is the alert you expect switched on? 2. On the phone: is NxtRole allowed to notify? On iPhone it must be added to the home screen. 3. Quiet hours hold alerts until the morning. 4. Turn alerts off and on again on that device. 5. If you changed the `VAPID_` keys, every device must turn alerts on again.

## The schedule is not running

1. GitHub, Actions, **Scheduled runs**. A red run: open it, read the last lines. A missing setting is named there.
2. No runs at all: is `NXTROLE_SCHEDULE` = `on`? GitHub switches scheduled workflows off after 60 days without any repository activity: enable the workflow again.
3. Minutes used up (Billing): wait for the next month or run less often.
4. GitHub starts runs late at busy times; a delay of an hour is normal. Use **Run workflow** to run now; repeating a run is safe.

## Uploads fail

Check `NEXT_PUBLIC_STORAGE_ORIGIN` equals `SUPABASE_URL` (otherwise the browser blocks the upload), that the bucket exists, is private and allows 5 MB, and that the project is not paused. `check-config` says whether the bucket answers. "File too large" is correct above 5 MB.

## Gmail script or Calendar stopped

Gmail: script.google.com, Executions, read the error; if the key was changed, Settings, Connections, "Show my script" and paste it again. Calendar: press "Connect Google Calendar" again (while Google's app is in testing, this can be needed about weekly).

## The API will not build

If the host says the function is too large, the likely cause is the search packages. They are not needed on the API host (`SEARCH_BY_MEANING=false`): moving `fastembed` into its own dependency group, installed only by the scheduled runs, removes them. Ask Claude Code to make that change and test it.

## You think a secret leaked

Change it at once ([rotate-secrets.md](rotate-secrets.md)), sign out every device (`uv run python -m app.cli revoke-sessions`), and read the logs of the service concerned. Removing a secret from git history is not enough: a leaked secret must be replaced.
