# Deployment

Status: **production prepared in Phase 15 (30 Nov 2026), not yet deployed.** The step-by-step guides are in the [runbook](runbook/README.md). Phase 16 adds the launch and maintenance routine.
Rules (CLAUDE.md section 3 and D-020): secrets only in `.env` files or hosting secret stores **that you fill in yourself**; never paste a key in chat; never commit `.env`; this document lists **names and purposes only, never values**.

## 1. Local and production at a glance

| | Local (your laptop) | Production (free tiers) |
|---|---|---|
| Web and API | `next dev` on port 3000, `uvicorn` on port 8000 | Vercel (Hobby, non-commercial use only) at a `*.vercel.app` address |
| Database | PostgreSQL + pgvector in Docker | Supabase free project (Data API **off**) |
| Files | Local folder behind the same signed-URL interface | Supabase Storage, private bucket |
| Redis | Docker | Upstash free database |
| Worker and schedules | `uv run python -m app.cli run morning` (or `radar`) | GitHub Actions workflows |
| AI | Groq free key in `.env` | A key in Vercel and GitHub secrets |
| Search by meaning | On | Off on the API host, on in the scheduled runs (D-069) |
| Domain and HTTPS | `http://localhost` | Automatic HTTPS on `vercel.app` |

### Local setup (built in Phase 2)

The step-by-step guide is in [README.md](../README.md) sections 1 to 3. Summary:

| Part | How it runs locally |
|---|---|
| Linux | Ubuntu on WSL 2. `%USERPROFILE%\.wslconfig` limits memory to 3 GB and sets `instanceIdleTimeout=-1` so the containers keep running (verified on Windows 10) |
| Docker | Docker Engine and Compose inside Ubuntu (D-041), installed by `scripts/install-docker-ubuntu.sh` |
| Database and Redis | `wsl docker compose up -d`: `pgvector/pgvector:pg17` and `redis:7-alpine`, bound to `127.0.0.1` only, data in named volumes; a second database `nxtrole_test` is created on first start |
| Settings | `scripts/new-local-env.ps1` writes `.env`, `api/.env`, `web/.env.local` with a random password; then `uv run python -m app.cli setup-local` adds the limited database user and the signing secret; never committed |
| Structure | `uv run alembic upgrade head` |
| Check | `uv run python -m app.cli check-config`; `uv run python -m app.cli check-ai` (asks Groq which models your key can use) |
| API | `uv run python -m app.serve --reload` on `127.0.0.1:8000` |
| Web | `pnpm dev` on `127.0.0.1:3000` (forwards `/api/*` to the API) |

## 2. Accounts and keys checklist

"Phase" is when you create it (D-020). "Where the value goes" names the file or secret store and the **variable name**; you fill the value yourself.

| # | Service | What it is for | Cost | Phase | Where the value goes (variable names) | Notes |
|---|---|---|---|---|---|---|
| 1 | **Ubuntu on WSL 2 with Docker Engine** | Local Postgres and Redis | Free | 2 (done) | `.env` (created by the script) | Docker Desktop is not used (D-041) |
| 2 | **GitHub** repository (private) | Code, CI, scheduled runs | Free (2,000 Actions minutes a month, `docs/ARCHITECTURE.md` 9) | 2 | none locally | Make the repository private first |
| 3 | **Groq** | The only AI provider (D-024) | Free | 5 (**needed now**) | `api/.env`: `GROQ_API_KEY`, `GROQ_ZDR_CONFIRMED_ON`; later Vercel and GitHub secrets | console.groq.com: API Keys, create one; Settings, Data Controls, switch on **Zero Data Retention** and write that day's date (YYYY-MM-DD); read your numbers on the Limits page. Then `uv run python -m app.cli check-ai` |
| 4 | ~~Adzuna~~ | Not used (D-056) | - | none | no variable | Greenhouse, Lever and Ashby job boards need no key or account |
| 5 | **Cerebras** | Optional backup (off, D-024) | Trial credit needs a card | not planned | `api/.env`: `CEREBRAS_API_KEY` (leave empty) | Only if you decide to enable it later |
| 6 | **VAPID keys** (web push) | Phone alerts | Free (generated on your laptop) | 8 | `api/.env`: `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` (the web asks the API for the public key) | A command generates the pair; the private key never leaves secrets |
| 7 | **App secrets** (generated on your laptop) | JWT signing; data encryption later | Free | 4 (done by `setup-local`) | `api/.env`: `JWT_SECRET`; `APP_ENCRYPTION_KEY` from Phase 12 | Long random values; different for local and production |
| 8 | **Google Cloud project** with an OAuth client (testing mode) | Calendar connection (D-023, D-031) | Free | 12 | `api/.env`: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` | Add yourself as the test user; scope `calendar.events.owned` only. Steps in section "Phase 12" |
| 9 | **Google Apps Script** (in your own account) | Gmail script (D-019) | Free | 12 | The script holds the key id and secret that NxtRole shows you once | Created from Settings > Connections |
| 10 | **Sentry** | Error reports | Free, optional | 12 | `api/.env`: `SENTRY_DSN`; `web/.env.local`: `NEXT_PUBLIC_SENTRY_DSN` | Off until set; scrubbing rules first |
| 11 | **Langfuse** | AI call tracing | Free, optional | 12 | `api/.env`: `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | Off until set; redacted data only |
| 12 | **Supabase** | Production PostgreSQL + Storage | Free | 15 | `api/.env.production`, Vercel, GitHub: `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`; not Vercel: `MIGRATION_DATABASE_URL` | Mumbai region; Data API **off**; private bucket; a free project pauses after about a week unused |
| 13 | **Upstash** | Production Redis | Free | 15 | `REDIS_URL` | 500K commands a month |
| 14 | **Vercel** | Hosting for web and API | Free (non-commercial) | 15 | Environment variables of the two projects | Region `bom1` |
| 15 | **age** key pair (made on your laptop) | Locks the nightly backups | Free | 15 | GitHub variable `BACKUP_AGE_RECIPIENT`; the private key in your password manager | [runbook](runbook/backup-restore.md) |
| 16 | **GitHub secrets and variables** | Scheduled runs, migrations, backups, health check | Free | 15 | The list in [runbook step 9](runbook/deploy.md) | Never visible to fork builds |

## 3. Environment variables

Every setting comes from environment variables through **one module** (`api/app/config.py`); a missing variable stops start-up with a message naming it. The `*.example` files list **names only**. For production see `api/.env.production.example`.

| Group | Variables (names only) |
|---|---|
| Core | `APP_ENV` (`local`, `production`), `LOG_LEVEL`, `PUBLIC_URL` (the web address you open) |
| Database | `DATABASE_URL` (the limited user `nxtrole_app`), `MIGRATION_DATABASE_URL` (the owner: migrations, account commands, backups), `DATABASE_POOLED` |
| Redis | `REDIS_URL` |
| Auth and limits | `JWT_SECRET`, `APP_ENCRYPTION_KEY`, `LOGIN_RATE_PER_MINUTE`, `WRITES_PER_MINUTE`, `TRUSTED_PROXY_COUNT` |
| Storage | `STORAGE_BACKEND` (`local` or `supabase`), `STORAGE_BUCKET`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `STORAGE_DIR` (local only) |
| AI and search | `GROQ_API_KEY`, `GROQ_ZDR_CONFIRMED_ON`; optional `AI_MAIN_MODEL`, `AI_SMALL_MODEL`, `AI_JUDGE_MODEL`, `AI_REQUESTS_PER_MINUTE`, `AI_REQUESTS_PER_DAY`, `AI_TOKENS_PER_MINUTE`, `AI_TOKENS_PER_DAY`, `SCORE_LIMIT`, `SEARCH_BY_MEANING`, `EMBEDDING_CACHE_DIR` |
| Sources | none: the job boards need no key |
| Push | `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` |
| Google | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` |
| Observability | `SENTRY_DSN`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` |
| Tests only | `TEST_DATABASE_URL`, `TEST_REDIS_URL` |
| Web app | `API_URL`, `NEXT_PUBLIC_SENTRY_DSN`, `NEXT_PUBLIC_STORAGE_ORIGIN` (production) |
| Which file | `NXTROLE_ENV_FILE` (for example `.env.production`) points the API's commands at another settings file |

## 4. Releases and rollback

1. Every push to `main`: lint, types, tests, migration check, audits and secret scan (`docs/TESTING.md` section 5).
2. If there is a new migration, run **Database migrations (production)** by hand, *before* the new code is live (expand then contract, `docs/DATABASE_SCHEMA.md` section 7).
3. Vercel builds `web` and `api` from `main`. Smoke test what changed.
4. Scheduled runs use the new code from their next start.

Full steps: [deploy.md](runbook/deploy.md). **Rollback:** Vercel's previous deployment; no down-migrations on production ([rollback.md](runbook/rollback.md)).

## 5. Operations

| Topic | How |
|---|---|
| Backups | `backup.yml`, 02:00 IST, encrypted, 30 days; database only. Restore: [backup-restore.md](runbook/backup-restore.md) |
| Health | `GET /api/health/ready` and `/api/health/schedule`; `healthcheck.yml` asks every two hours in the day, also checks last night's backup, and GitHub emails on failure |
| Free-tier limits | Supabase: 500 MB database, 1 GB files, pause after a week unused. Upstash: 500K commands a month. GitHub: 2,000 minutes. Groq: daily tokens (Settings, AI models) |
| Incidents | [incidents.md](runbook/incidents.md) |
| Monitoring | Sentry and Langfuse if keys exist; the Agent log in the app |
| Your data | Settings, Accounts: export and delete |

## 6. Rotating a secret

See [rotate-secrets.md](runbook/rotate-secrets.md): where each secret lives and what changing it does.

## 7. Launch checklist (Phase 16; mirrors ROADMAP H)

- [ ] All phase acceptance criteria accepted
- [ ] Full tests, evals and accessibility checks green
- [ ] Security review done; no critical or high issue open
- [ ] Production accounts created; `check-config` passes every line
- [ ] `nxtrole_app` given a password; `DATABASE_URL` uses it, not the owner
- [ ] Visitor address measured on the host and `TRUSTED_PROXY_COUNT` set (KI-014); password hashing time re-measured
- [ ] Migrations run; pgvector enabled; Data API off
- [ ] Secrets only in Vercel and GitHub; nothing in git
- [ ] HTTPS and security headers confirmed
- [ ] Sentry and Langfuse receiving events (if enabled)
- [ ] Daily backup runs; one restore tested
- [ ] Runbook and rollback tried once
- [ ] Smoke test of every core journey on desktop and phone
- [ ] Privacy notice live; export and delete work

## Phase 7 settings

- `EMBEDDING_CACHE_DIR` (optional): where the local search model (about 200 MB) is kept; the first fetch downloads it once.
- `SCORE_LIMIT` (optional, default 30): the most jobs the AI scores in one run.
- Run `uv run python -m app.cli score` after fetching (Phase 8 schedules both).

## Phase 8: schedule and phone alerts

1. **Alert keys:** `uv run python -m app.cli generate-vapid`, copy the two lines into `api/.env` (and later into Vercel and GitHub secrets). Optionally set
   `VAPID_SUBJECT` (`mailto:` with an address you choose). Restart the API, then "Turn on alerts" on each device (iPhone: add to the home screen first).
2. **Run by hand:** `uv run python -m app.cli run morning` or `run radar`.
3. **Schedule (after production exists, Phase 15):** in the GitHub repository add the secrets `DATABASE_URL`, `REDIS_URL`, `GROQ_API_KEY`,
   `GROQ_ZDR_CONFIRMED_ON`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`, then the repository variable `NXTROLE_SCHEDULE` = `on`.
   GitHub may start runs late; every run is safe to repeat. Watch the minutes used (KI-055).

## Phase 9: after updating

- Run `uv run alembic upgrade head` in `api/` (adds migration `0010`), then restart the API.
- Nothing new to configure: no new keys.
- **Every April, after the Budget:** add the new year's file in `api/app/offers/tax_tables/` (see D-063) and check one example by hand.

## Phase 10: after updating

- In `api/`: `uv sync` (adds LangGraph), then `uv run alembic upgrade head` (adds migration `0011`, including the schema `langgraph`), then restart.
- Nothing new to configure: no new keys. Agents use the same Groq key.
- Production: agent runs happen in the API process after the answer is sent, and the checkpointer connects with the app's database login.
  Check both on the host (KI-066).

## Phase 11: after updating

- In `api/`: `uv sync` (adds the MCP library and rapidfuzz), `uv run alembic upgrade head` (migration `0012`), restart the API and the web app.
- Nothing new to configure.
- Production: the web app forwards `/mcp` to the API; check that the host streams server-sent events and allows answers of up to a
  few minutes (KI-071).

## Phase 15: after updating

- In `api/`: `uv run alembic upgrade head` (migration `0016`), restart. Nothing new to configure locally.

## Phase 14: after updating

- In `api/`: `uv run alembic upgrade head` (migration `0015`), restart.
- Optional: `WRITES_PER_MINUTE` (default 120).

## Phase 13: after updating

- In `api/`: `uv sync`, `uv run alembic upgrade head` (migration `0014`), restart. In `web/`: `pnpm install`, restart.
- CI now runs the browser tests in three browsers and takes longer; "Live AI evaluations" is run by hand from the Actions tab.

## Phase 12: after updating

1. In `api/`: `uv sync`, then `uv run python -m app.cli setup-local` (adds `APP_ENCRYPTION_KEY` to `api/.env` if missing), then
   `uv run alembic upgrade head` (migration `0013`). In `web/`: `pnpm install`. Restart both servers.
2. `uv run python -m app.cli check-config` now ends with a "Features" list: what is on, and what each missing one needs.

Everything below is optional. NxtRole works without it.

**Gmail script.** The script runs on Google's computers, so it can only reach NxtRole at a **public https address**: set `PUBLIC_URL` to it
(after Phase 15, your Vercel address). A `localhost` address cannot be reached. Then Settings, Connections, "Show my script", and follow the
steps on screen at script.google.com (including pasting the manifest and switching on the Gmail service it lists).

**Google Calendar** (works locally too):
1. console.cloud.google.com: create a project; enable the **Google Calendar API**.
2. Set up the consent screen as **External**, leave it in **Testing**, and add your own address as a test user.
3. Create an **OAuth client** of type *Web application*. Authorised redirect address: `PUBLIC_URL` followed by
   `/api/integrations/calendar/callback` (locally `http://localhost:3000/api/integrations/calendar/callback`).
4. Put the client id and secret in `api/.env` as `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`. Restart, then Settings,
   Connections, "Connect Google Calendar". Open NxtRole at exactly the `PUBLIC_URL` address, or the sign-in is refused.
   In testing mode Google may ask you to reconnect after about a week.

**Sentry:** create a project for the API and one for the web (or use one), then set `SENTRY_DSN` (`api/.env`) and
`NEXT_PUBLIC_SENTRY_DSN` (`web/.env.local`).
**Langfuse:** set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and, if not the default EU cloud, `LANGFUSE_HOST`.
