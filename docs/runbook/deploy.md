# Putting NxtRole online

Do the first release in this order. Allow about two hours. Every service below has a free tier; check its current limits on its own pricing page before you start. The facts here were read in each service's documentation on 30 Nov 2026; their screens may have changed since.

**Not yet tried on a real host.** If a step does not match what you see, stop and note it.

## 0. Before you start

- The latest commit on `main` passes the checks in GitHub's Actions tab.
- The GitHub repository is **private**.
- Make an empty `api/.env.production` by copying `api/.env.production.example`. Git ignores it. You will fill it in as you go.

## 1. Supabase: database and files

1. Create a free project at supabase.com. Region: **Mumbai** (`ap-south-1`), next to the Vercel region `bom1`. Save the database password in a password manager.
2. **Switch the Data API off** (project Integrations, Data API). NxtRole talks to the database directly and never uses it.
3. Open **Connect** and note two addresses. Put them in `.env.production`, changing the start to `postgresql+psycopg://` and ending each with `?sslmode=require`:

   | Variable | Pooler | Port | Signed in as |
   |---|---|---|---|
   | `MIGRATION_DATABASE_URL` | Session pooler | 5432 | `postgres.<project ref>` |
   | `DATABASE_URL` | Transaction pooler | 6543 | `nxtrole_app.<project ref>` (step 3 below gives it a password) |

   Set `DATABASE_POOLED=true`. (A *pooler* shares a few real database connections between many short requests. The transaction pooler cannot keep "prepared statements", so this setting switches them off.)
4. **Storage:** create a bucket named `nxtrole-files`. Keep it **private**, with a file size limit of **5 MB**.
5. **Project settings, API keys:** copy a **secret** key (`sb_secret_...`) into `SUPABASE_SECRET_KEY` and the project URL into `SUPABASE_URL`. Set `STORAGE_BACKEND=supabase` and `STORAGE_BUCKET=nxtrole-files`. The secret key can do anything in your project: it goes to the API and the scheduled runs only, never to the web app.

## 2. Upstash: Redis

Create a free Redis database in a region close to Mumbai. Copy the address that starts with `rediss://` (two s: encrypted) into `REDIS_URL`.

## 3. The database structure and its limited user

In `api/`, in one PowerShell window:

```powershell
$env:NXTROLE_ENV_FILE = ".env.production"
uv run alembic upgrade head
uv run alembic current
```

The first line points every command in this window at production. **Close the window when you are done**, so that a later command does not reach production by accident.

Then, in Supabase's SQL editor, give the limited user a password (a long random one from your password manager, letters and digits only):

```sql
ALTER ROLE nxtrole_app LOGIN PASSWORD 'type-the-password-here';
```

Put the same password in `DATABASE_URL`. Delete the query from the editor's history.

For later releases, you can run migrations from GitHub instead: Actions, **Database migrations (production)**, Run workflow, type `migrate`. In the repository's Settings, Environments, create `production` and add yourself as a required reviewer.

## 4. The remaining settings

| Variable | What to put |
|---|---|
| `APP_ENV` | `production` |
| `LOG_LEVEL` | `INFO` |
| `JWT_SECRET` | New: `uv run python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `APP_ENCRYPTION_KEY` | New: `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Keep a copy: without it stored connections cannot be read |
| `PUBLIC_URL` | The web project's address, `https://...vercel.app` (known after step 7; use the name you plan to give the project) |
| `TRUSTED_PROXY_COUNT` | `1` to start. **Measure it in step 8** |
| `SEARCH_BY_MEANING` | `false` for the API (the search model does not fit the host). The scheduled runs leave it unset and use the model |
| `GROQ_API_KEY`, `GROQ_ZDR_CONFIRMED_ON` | As in `docs/DEPLOYMENT.md`; check that Zero Data Retention is on |
| `VAPID_*` | New pair: `uv run python -m app.cli generate-vapid`, plus `VAPID_SUBJECT` (`mailto:` and an address you choose) |
| Google, Sentry, Langfuse | Optional (`docs/DEPLOYMENT.md`, "Phase 12") |

## 5. Your account

```powershell
uv run python -m app.cli create-owner
```

It asks in the terminal and shows a recovery code once. Save it.

## 6. Check the settings

```powershell
uv run python -m app.cli check-config
```

Every line must pass, including the **Production** section. While `SEARCH_BY_MEANING=false` is in the file, the search model is simply off.

## 7. Vercel: the two projects

Import the repository twice at vercel.com. Both use the region in their `vercel.json` (`bom1`). Vercel's free Hobby plan is for non-commercial use.

| Project | Root directory | Environment variables (Production only) |
|---|---|---|
| API | `api` | Everything from steps 1 to 4 **except** `MIGRATION_DATABASE_URL` |
| Web | `web` | `API_URL` = the API project's address; `NEXT_PUBLIC_STORAGE_ORIGIN` = your `SUPABASE_URL`; `NEXT_PUBLIC_SENTRY_DSN` if used |

- Deploy the API first, then open `<API address>/api/health/ready`: it should answer `ok` for the database and Redis.
- Deploy the web, then set `PUBLIC_URL` in the API project to the web address exactly and redeploy the API.
- **Preview deployments** (made for branches) must not get production variables. Add the variables to the "Production" environment only. You work on `main`, so previews are rare.
- If the API build fails because it is too large (the limit is 500 MB), stop: see [incidents.md](incidents.md), "The API will not build".

## 8. Check the live site

1. **Visitor address** (stops a stranger locking you out of sign-in, KI-014). Sign in with a wrong password from your phone on mobile data until it says to wait, then sign in correctly from the laptop on Wi-Fi. The laptop must **not** be told to wait. If it is, change `TRUSTED_PROXY_COUNT` by one, redeploy and try again.
2. **Upload** a resume (a PDF near 5 MB too). It goes straight to Supabase; the browser's developer tools show the request to your Supabase address.
3. **Smoke test** (a quick check that the main things work), on laptop and phone: sign in, Today, Jobs, a job's page, add to pipeline and Undo, make and approve a pack, Ask one question, turn on alerts (one should arrive with the next run), export your data (Settings, Accounts).
4. A pack that stays "waiting" means the host stopped the work after answering. The next scheduled run finishes it (KI-066).
5. In the browser's developer tools, a page's response headers include `Content-Security-Policy` and `Strict-Transport-Security`.
6. Signing in should take about a second. The password check was tuned on the laptop only (KI-015): if it is slow, ask for it to be measured on the host.

## 9. Schedules, health check and backups (GitHub)

Repository Settings, **Secrets and variables**, Actions. Values are the same as in `.env.production`.

| Kind | Names |
|---|---|
| Secrets | `DATABASE_URL`, `MIGRATION_DATABASE_URL`, `REDIS_URL`, `SUPABASE_SECRET_KEY`, `GROQ_API_KEY`, `GROQ_ZDR_CONFIRMED_ON`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`, `APP_ENCRYPTION_KEY`; optional `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `SENTRY_DSN`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` |
| Variables | `DATABASE_POOLED` = `true`, `STORAGE_BACKEND` = `supabase`, `STORAGE_BUCKET`, `SUPABASE_URL`, `PUBLIC_URL`, `BACKUP_AGE_RECIPIENT` ([backup-restore.md](backup-restore.md)) |
| Switches (variables) | `NXTROLE_SCHEDULE` = `on`, `NXTROLE_BACKUPS` = `on` |

Then, in the Actions tab:

1. Run **Scheduled runs** by hand (kind `morning`). It should finish green, and Today should show a new brief.
2. Run **Health check** by hand. It should pass. To see that it alerts you, set `PUBLIC_URL` to a wrong address, run it, wait for GitHub's email, then put it back. (Turn on GitHub's email notifications for failed workflows.)
3. Run **Nightly backup** by hand and do the restore in [backup-restore.md](backup-restore.md) once.
4. If you use Sentry, switch on its alerts for a new issue and for a sudden rise in errors. Langfuse, if used, shows AI calls on its dashboard.
5. After a week, check Settings, Billing, Actions minutes. The free private allowance is 2,000 a month (KI-055). If it runs short, run the radar less often (edit the cron line in `schedule.yml`).

## 10. Every later release

1. Checks green on `main`.
2. New migration? Run **Database migrations (production)** *before* the new code is live. Migrations only add things ("expand"); removing old things waits for a later release ("contract"), so the old code keeps working.
3. Vercel deploys from `main` by itself. Smoke test the screens you changed.
4. New setting? Add it to Vercel, GitHub and `.env.production`, then redeploy.
