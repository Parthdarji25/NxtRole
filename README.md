# NxtRole

A personal AI job-search agent for India. It finds real jobs from official sources, checks them for scams, scores the fit against your real
profile with quoted proof, and helps you apply and follow up, without ever acting behind your back.

**Current state (30 Nov 2026):** every planned feature is built and tested on a laptop. It is **not yet online**: the production accounts,
real data and a real phone are still to be tried ([launch checklist](docs/launch/checklist.md)). No version is tagged yet.

![The NxtRole home page](web/e2e/visual/pictures/landing-desktop-light-win32.png)

| To | Read |
|---|---|
| Run it on your computer | Sections 1 to 3 below |
| Put it online | [Runbook](docs/runbook/README.md) |
| Launch it | [Launch checklist](docs/launch/checklist.md) |
| Keep it healthy | [Maintenance](docs/MAINTENANCE.md) |
| Know what is not finished | [Known issues](docs/KNOWN_ISSUES.md) |
| See what changed | [Changelog](CHANGELOG.md) |

| Folder | What is in it |
|---|---|
| `web/` | The screens: Next.js, TypeScript, Tailwind CSS |
| `api/` | The API and the scheduled runs: Python, FastAPI |
| `docker/`, `docker-compose.yml` | Local PostgreSQL (with pgvector) and Redis |
| `scripts/` | One-time setup helpers |
| `docs/` | Requirements, decisions, architecture, security, testing |

All commands below are for **Windows PowerShell**, run from the repository root unless a step says otherwise.

## 1. Install once

| Tool | Version | How to check |
|---|---|---|
| Git | any recent | `git --version` |
| Node.js | 22.14 or newer 22.x | `node -v` |
| pnpm | 12 | `pnpm -v` |
| uv (installs Python 3.13 for you) | current | `uv --version` |
| WSL 2 with Ubuntu | current | `wsl -l -v` |

Docker runs **inside Ubuntu** (Docker Desktop is not used, see D-041 in [docs/DECISIONS.md](docs/DECISIONS.md)).

1. Install Ubuntu (PowerShell **as Administrator**), restart if asked, then open Ubuntu once and create a Linux user:
   ```powershell
   wsl --install -d Ubuntu
   ```
2. Limit Linux's memory and keep it running while you work. This **creates** `.wslconfig`; if you already have one, edit it instead:
   ```powershell
   @"
   [wsl2]
   memory=3GB
   swap=2GB

   [general]
   instanceIdleTimeout=-1
   "@ | Set-Content -Encoding ascii "$env:USERPROFILE\.wslconfig"
   ```
3. Install Docker inside Ubuntu. Open the **Ubuntu** app and run (adjust the path if your repository is elsewhere):
   ```bash
   sudo bash "/mnt/c/Users/<your-windows-user>/Desktop/Projects/NxtRole/scripts/install-docker-ubuntu.sh"
   ```
   The script lets your Linux user run Docker without `sudo`. Docker warns that this group has root-level power inside Ubuntu.
4. Restart Linux:
   ```powershell
   wsl --shutdown
   ```

## 2. Set up the project

```powershell
# Local settings files with a random database password (never committed, never printed)
powershell -ExecutionPolicy Bypass -File scripts/new-local-env.ps1

# Database and Redis
wsl docker compose up -d
wsl docker compose ps            # wait until both show "healthy"

# API
cd api
uv sync
uv run python -m app.cli setup-local   # a limited database user and a signing secret, written to api/.env
uv run alembic upgrade head            # creates the database structure (a "migration")
uv run python -m app.cli check-config  # every line should say OK
uv run python -m app.cli create-owner  # your account: type a password, then save the recovery code
cd ..

# Web
cd web
pnpm install
pnpm exec playwright install chromium
cd ..

# Checks before every commit (optional but recommended)
uv run --project api pre-commit install
```

## 3. Run it

Use two PowerShell windows.

```powershell
# Window 1: API on http://127.0.0.1:8000  (API description at /api/docs, local only)
cd api
uv run python -m app.serve --reload
```

```powershell
# Window 2: web on http://127.0.0.1:3000
cd web
pnpm dev
```

Open <http://127.0.0.1:3000> for the landing page, or <http://127.0.0.1:3000/login> to sign in.
To check that the web app reaches the API, database and Redis, open <http://127.0.0.1:3000/api/health/ready>: it should show `{"database":"ok","redis":"ok"}`.

While `pnpm dev` runs, <http://127.0.0.1:3000/design> shows every component, and `/design/states` the loading, empty and error designs. Neither exists in production.

**See the design mocks:** `node scripts/mock-viewer/server.mjs`, then open <http://127.0.0.1:4173>.

Stop the database and Redis with `wsl docker compose down`. Your data is kept. Adding `-v` **deletes the local data**.

### Your account

There is no sign-up page. These commands run in `api/` and ask in the terminal; nothing you type is shown or saved to a file.

| Command | What it does |
|---|---|
| `uv run python -m app.cli create-owner` | Creates your account and shows the recovery code once |
| `uv run python -m app.cli reset-password` | New password and recovery code; signs every device out |
| `uv run python -m app.cli list-sessions` | Which devices are signed in |
| `uv run python -m app.cli revoke-sessions` | Signs every device out (`--session ID` for one) |

Forgot your password but have the recovery code? Open <http://127.0.0.1:3000/login/recover>.

### After pulling or finishing a new phase

```powershell
cd api
uv sync
uv run alembic upgrade head   # adds new tables to your database
cd ../web
pnpm install
```

Then restart the API and the web app.

### Jobs

Add the companies you want to watch in the app (**Settings → Sources and memory**). Their jobs are read at once. To read all of them again, in `api/`:

```powershell
uv run python -m app.cli fetch-jobs                      # every watched company
uv run python -m app.cli fetch-jobs --source greenhouse  # one kind of board
```

It prints what is new, updated, reposted and closed for each company, and any board that failed. With a Groq key it also checks up to 50 new descriptions for vagueness.
On your computer nothing runs by itself: see **Daily runs and alerts** below. Online, GitHub runs them on a schedule ([runbook](docs/runbook/deploy.md)).

### AI (Groq), needed to read a resume

1. Create a free key at <https://console.groq.com> under **API Keys**.
2. Under **Settings → Data Controls**, switch on **Zero Data Retention**.
3. Open `api/.env` yourself and fill in two lines (never share the key):

   ```
   GROQ_API_KEY=your key
   GROQ_ZDR_CONFIRMED_ON=the day you did step 2, as YYYY-MM-DD
   ```

4. In `api/`, run `uv run python -m app.cli check-ai`, then restart the API.

Without step 3 you can still upload a resume, but nothing is sent to AI. Uploaded files are kept in `api/var/uploads`, which is never committed.

After downloading a newer version of NxtRole, run `uv run alembic upgrade head` in `api/` before starting the API.

## 4. Scripts

| Where | Command | What it does |
|---|---|---|
| `api/` | `uv run ruff check .` | Lint (finds likely mistakes) |
| `api/` | `uv run ruff format .` | Format |
| `api/` | `uv run mypy app tests migrations` | Type check |
| `api/` | `uv run pytest` | All tests (needs the containers) |
| `api/` | `uv run pytest tests/unit` | Tests that need no containers |
| `api/` | `uv run pip-audit` | Known vulnerabilities in dependencies |
| `api/` | `uv run python -m app.cli check-ai` | Checks the Groq key, models and the privacy confirmation |
| `api/` | `uv run python -m tests.record_ai` | Records Groq's answer to the synthetic test resume |
| `web/` | `pnpm lint` | ESLint and Prettier |
| `web/` | `pnpm format` | Format |
| `web/` | `pnpm typecheck` | Type check |
| `web/` | `pnpm test` | Component tests |
| `web/` | `pnpm build` | Production build |
| `web/` | `pnpm e2e` | Browser tests (needs the containers; builds the web app, port 3100) |
| `web/` | `pnpm e2e:update-pictures` | Replace the approved screen pictures after an intended change |
| `web/` | `$env:ALL_BROWSERS="1"; pnpm e2e` | The journeys in Firefox and WebKit too (first `pnpm exec playwright install firefox webkit`) |
| `api/` | `$env:NXTROLE_PERF="1"; uv run pytest tests/integration/test_load.py -s` | Speed with 5,000 jobs |
| `api/`, `web/` | `uv run pytest --cov=app`, `pnpm exec vitest run --coverage` | Which lines the tests run |
| root | `node scripts/mock-viewer/review.mjs` | Build the mock-against-app page in `docs/visual-review/` |
| `web/` | `pnpm audit --audit-level high` | Known vulnerabilities in dependencies |

## 5. Settings

Every setting comes from an environment variable. The real files are never committed; the `*.example` files list every name.

| File | Used by | Template |
|---|---|---|
| `.env` | Docker containers | `.env.example` |
| `api/.env` | API, migrations, tests | `api/.env.example` |
| `web/.env.local` | Web app | `web/.env.example` |

**Putting it online** is described step by step in [docs/runbook/](docs/runbook/README.md). Production settings go in
`api/.env.production` (copy `api/.env.production.example`); nothing there has been tried on a real host yet.

## 6. Troubleshooting

| Problem | What to do |
|---|---|
| `check-config` says it cannot connect, or the page shows `database error` | Docker is not running. Run `wsl docker compose up -d`, then `wsl docker compose ps` |
| `docker: command not found` | Finish section 1, step 3 |
| `permission denied` for the Docker socket | Run `wsl --shutdown`, then try again (your new group membership needs a restart) |
| Containers stop on their own after a short while | Check that `.wslconfig` has `instanceIdleTimeout=-1`, run `wsl --shutdown`. If it still happens, keep one Ubuntu window open while you work |
| Port 5432 or 6379 is already in use | Set another number in `.env` (`POSTGRES_PORT` or `REDIS_PORT`) **and** in the matching addresses in `api/.env`, then `wsl docker compose up -d` |
| Port 8000 or 3000 is already in use | API: `uv run python -m app.serve --port 8001` and set `API_URL` in `web/.env.local` to match. Web: `pnpm exec next dev --port 3001` |
| "AI is not set up" when reading a resume | Follow "AI (Groq)" in section 3, then restart the API |
| `The database tables are missing` or an error right after updating | In `api/`: `uv run alembic upgrade head` |
| `JWT_SECRET is missing` or `MIGRATION_DATABASE_URL is missing` | In `api/`: `uv run python -m app.cli setup-local`, then `uv run alembic upgrade head` |
| `check-config` says the database user is unlimited | Same as above |
| Locked out after wrong passwords | Wait 15 minutes, or `uv run python -m app.cli reset-password` |
| `NxtRole cannot start because some settings are wrong` | The message names the variable. Compare with the `.env.example` file |
| `API_URL is missing` | Create `web/.env.local` (section 2, first command) |
| `powershell` is "not recognized" | You are already in PowerShell: run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force`, then `.\scripts\new-local-env.ps1`. Then fix your PATH (last row) |
| `pnpm e2e` finishes the tests but never exits | Windows `taskkill` is not on your PATH. Fix your PATH (last row), then close the stuck window |
| `sudo` is "not recognized" | `sudo` is a Linux command: run it in the Ubuntu app, or prefix it with `wsl -d Ubuntu` |
| Database password rejected after you recreated `.env` | The database keeps its first password. Delete the local data with `wsl docker compose down -v`, then `up -d` again |
| `winget`, `cmd` or a pre-commit step "not found" | Your Windows **PATH** is missing the system folders. Start menu → "Edit the system environment variables" → Environment Variables → under *System variables* select **Path** → Edit → add `C:\Windows\System32`, `C:\Windows`, `C:\Windows\System32\Wbem` and `C:\Windows\System32\WindowsPowerShell\v1.0\` → OK. Restart VS Code |

## Matching and scores (Phase 7)

1. After updating, run `uv run alembic upgrade head` in `api/` and restart the API.
2. `uv run python -m app.cli fetch-jobs` reads your companies. The first time it also downloads the local search model (about 200 MB).
3. Approve your profile, then `uv run python -m app.cli score` (start with `--limit 5`).
4. Mark jobs "Good fit" or "Not a fit"; after about 26 answers, `uv run python -m app.evals scoring` says how well the scores agree with you.

## Pipeline, follow-ups, offers and coach (Phase 9)

- **Pipeline** tracks each application from Saved to Closed, with interview rounds, notes, history and Undo.
- **Follow-ups** appear on day 7 and day 14 with a draft you copy and send yourself; NxtRole never sends.
- **Offer check** estimates monthly pay in hand from this year's tax table (an estimate, not tax advice) and points out clauses in the letter.
- **Progress** shows your funnel, a weekly coach, an interview log and what to learn.
- After updating, run `uv run alembic upgrade head` in `api/`.

## Ask, Network and connecting Claude (Phase 11)

- **Ask NxtRole** answers questions about your own jobs, applications, offers, notes and interviews, with sources. A change it suggests waits for
  your approval.
- **Network** imports your LinkedIn `Connections.csv` (Settings, Data privacy, "Get a copy of your data" on LinkedIn) and drafts referral asks
  without sending contacts to any AI.
- **Connect Claude Code (MCP):** in Settings, Connections, create a token. Save it as the environment variable `NXTROLE_TOKEN`, then run:
  `claude mcp add --transport http nxtrole http://localhost:3000/mcp --header "Authorization: Bearer $NXTROLE_TOKEN"`.
  Switch the token off in Settings to disconnect. Cursor and VS Code setups are shown on the same screen.
- After updating, run `uv sync` and `uv run alembic upgrade head` in `api/`, then restart both servers.

## Your data (Phase 14)

- Settings, Accounts: **Export my data** downloads a zip of your records and files. **Delete my account and data** removes them at once.
- Old chats, email facts and other records are removed on fixed periods, listed in Settings, Privacy.
- After updating, run `uv run alembic upgrade head` in `api/`.

## Gmail, Google Calendar and error reports (Phase 12)

- **Gmail script:** Settings, Connections shows a script for your own Google account. It reads (never changes) job emails: alerts add jobs, a
  clear rejection or interview invite moves the card with Undo, and anything unclear waits for you. No AI reads your email. It needs a public web
  address, so it works after deployment.
- **Google Calendar:** interview rounds appear in your calendar, with no guests invited.
- **Sentry and Langfuse** are optional and receive no personal data.
- After updating, run `uv sync`, `uv run python -m app.cli setup-local` and `uv run alembic upgrade head` in `api/`, and `pnpm install` in
  `web/`, then restart both. Setup steps: `docs/DEPLOYMENT.md`, "Phase 12".

## Application packs, Studio, resume and interview prep (Phase 10)

- On a job's page, **Make application pack** writes resume lines, a short note and screening answers from your approved facts only. Every line is
  checked; what your profile cannot answer is left blank. You fill the blanks, approve, copy, and apply on the company's page yourself.
- **Studio** holds every draft (cover letter, referral ask, replies, negotiation email) until you approve it.
- **Resume** builds versions from your facts, checks keywords and hiring-software rules, and exports PDF (print) and `.tex`.
- **Prepare** gathers the company brief (public pages only, with sources), rounds, likely questions, pay in similar posts and a typed mock interview.
- The morning run can draft packs for your 3 best trusted matches (switch in Settings, Agents).
- After updating, run `uv sync` and `uv run alembic upgrade head` in `api/`, then restart the API.

## Daily runs and alerts (Phase 8)

- `uv run python -m app.cli run morning` reads your companies, scores jobs and makes today's brief; `run radar` checks for new jobs.
- Phone alerts: see "Phase 8: schedule and phone alerts" in `docs/DEPLOYMENT.md`.
