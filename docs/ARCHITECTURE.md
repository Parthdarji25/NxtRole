# Architecture

Status: **Phase 1 design, 27 Nov 2026.** Inputs: `docs/PRD.md`, `docs/DECISIONS.md` (D-001 to D-040), `docs/TECH_STACK.md`, `docs/DATABASE_SCHEMA.md`.
Nothing here is built yet. Phase 2 creates the repository structure in section 3; later phases fill it in.

## 1. Overview and principles

NxtRole is two programs and a set of scheduled jobs that share one database:

- **`web/`** is the screens (Next.js, TypeScript). It is installed on the phone as a web app.
- **`api/`** is the brain and the data gate (FastAPI, Python). It checks every request, talks to the database, and calls AI only through one gateway.
- **The worker** is the same Python code run in the background (locally in a terminal, in production by GitHub Actions). It does slow work: searching jobs, scoring, drafting, researching.

Principles that every design choice follows:

1. **The database is the memory.** Slow work is a row in `background_jobs`; progress and results are rows. A closed tab or a restarted server loses nothing (D-026, D-038).
2. **AI never writes to the database directly.** It creates a **proposal**. The owner approves it. One transaction applies it, writes a history row, and can be undone (section 12.2).
3. **One door for AI.** Every model call goes through `api/app/ai/gateway.py`, which removes identity first (D-025).
4. **Every query is scoped to the owner** in code *and* by PostgreSQL row-level security (D-028, D-039).
5. **Short requests.** The API assumes it has 10 seconds per request (D-038).
6. **Free tiers.** Nothing that costs money; every limit is a design input (`docs/TECH_STACK.md` section 5).

## 2. System diagram and components

```mermaid
flowchart LR
  subgraph Device["Owner's phone or laptop"]
    PWA["Installed web app (Next.js pages)"]
    SW["Service worker: offline shell and web push"]
  end
  subgraph Vercel["Vercel (free)"]
    NX["Next.js server: pages and /api rewrite (proxy.ts)"]
    API["FastAPI (Python 3.13)"]
  end
  subgraph Supabase["Supabase (free)"]
    PG[("PostgreSQL + pgvector")]
    ST[("Private file storage")]
  end
  RD[("Redis (Upstash): locks, rate limits")]
  subgraph GH["GitHub Actions (free)"]
    WK["Worker: morning run, hourly discovery, burst jobs, backup"]
  end
  GQ["Groq (AI models)"]
  SRC["Public job boards: Greenhouse, Lever, Ashby"]
  GM["Gmail script in the owner's Google account"]
  GC["Google Calendar API"]
  PUSH["Browser push service"]
  MCP["Other AI apps (Claude Code, Cursor, VS Code)"]

  PWA -->|"access token in memory"| NX
  NX -->|"rewrite /api/*"| API
  PWA -->|"signed upload URL, then direct upload"| ST
  API --> PG
  API --> RD
  API --> ST
  API -->|"through the gateway only"| GQ
  API -->|"repository_dispatch for burst jobs"| WK
  WK --> PG
  WK --> RD
  WK --> ST
  WK -->|"through the gateway only"| GQ
  WK --> SRC
  WK --> PUSH
  WK --> GC
  GM -->|"HMAC-signed webhook"| API
  MCP -->|"token with scopes"| API
  PUSH --> SW
```

| Component | Responsibility | Does **not** do | Built in |
|---|---|---|---|
| Next.js pages | Screens, forms, loading and error states, holds the access token in memory | Talk to the database or to AI; hold secrets | 3 and each phase |
| Next.js `proxy.ts` | Rewrites `/api/*` to FastAPI so the browser sees one origin; sets security headers | Decide who is signed in (the API does; the proxy is not the only guard) | 3 |
| FastAPI routers | Validate input (Pydantic), check auth, call a service, shape the answer and errors | Contain business rules or SQL | 4 and each phase |
| Services | Business rules: stage order, approval, scoring, trust, estimates | Know about HTTP | each phase |
| Repositories | All SQL, always scoped to the user, optimistic-lock checks | Business decisions | each phase |
| AI gateway | Removes identity, walks the model chain, retries, counts usage, validates answers, restores identity | Decide anything about the owner's data | 5 |
| Worker | Takes `background_jobs`, runs handlers, schedules the daily work | Serve web requests | 8 |
| Agents (LangGraph) | Multi-step tasks (pack, research, ask) that pause for approval; state saved in PostgreSQL | Write data except as proposals | 10 and 11 |
| MCP server | Read tools for other AI apps, one draft-note tool, token scopes | Send, delete, change settings, read email text | 11 |
| Gmail script | Posts job emails to the webhook with an HMAC signature | Run anywhere but the owner's Google account | 12 |
| Service worker | Caches the shell for offline reading, receives web push | Queue changes silently (E-33) | 8 |

## 3. Repository structure

Created in Phase 2: everything below marked with its phase already exists only if the phase is 2; the rest is added by the phase that needs it.

```
NxtRole/
├── web/                         Next.js app (TypeScript strict)                              (Phase 2)
│   ├── src/app/                 Routes: (public) landing, login, legal; (app) today, jobs, ...
│   ├── src/components/ui/       Radix-based parts styled to the mocks (D-048)               (Phase 3)
│   ├── src/features/<domain>/   Screen parts, hooks and zod schemas per domain (health: Phase 2)
│   ├── src/lib/                 api client, auth (token in memory), config, format (IST, LPA)
│   ├── src/styles/tokens.css    Copy of docs/mocks/design-tokens.css                         (Phase 2)
│   ├── public/                  Icons, manifest, service worker
│   ├── e2e/                     Playwright journeys, visual and accessibility checks         (Phase 2, D-044)
│   ├── next.config.ts           /api forwarding and basic security headers                   (Phase 2)
│   └── src/proxy.ts             Nonce-based content security policy                          (Phase 3, D-043)
├── api/
│   ├── app/
│   │   ├── main.py, serve.py    Creates the app; starts it locally                           (Phase 2)
│   │   ├── config.py            The one configuration module (environment variables only)    (Phase 2)
│   │   ├── core/                errors, logging (redaction), middleware, redis, event loop   (Phase 2);
│   │   │                        security (Argon2, JWT), idempotency, time (IST), rate limits
│   │   ├── db/                  engine, sessions, base model (Phase 2); RLS setup, models/
│   │   ├── ai/                  gateway, privacy, prompts/, budget, usage, transport, cassettes (Phase 5); evals later
│   │   ├── <domain>/            router.py, service.py, repository.py, schemas.py (health: Phase 2)
│   │   ├── worker/              loop.py, schedules.py, handlers/<kind>.py
│   │   └── cli.py               check-config (Phase 2); create-owner, reset-password, run-job
│   ├── migrations/              Alembic versions (0001: the vector extension)                (Phase 2)
│   └── tests/                   unit/, integration/ (real Postgres and Redis), contract/
├── tests/fixtures/              Recorded real responses, name = source_YYYY-MM-DD_what.json
├── docker-compose.yml           Local Postgres+pgvector and Redis                            (Phase 2)
├── docker/postgres/init/        Creates the separate test database                           (Phase 2)
├── .github/                     workflows/ci.yml, dependabot.yml (Phase 2); morning, discovery, burst, backup
├── scripts/                     new-local-env.ps1, install-docker-ubuntu.sh                  (Phase 2)
├── docs/                        This documentation set
├── CLAUDE.md  README.md  .env.example (root, api, web)  .gitignore  .pre-commit-config.yaml  .nvmrc
```

**Domains (one package each under `api/app/`)**: `auth`, `accounts`, `files`, `profile`, `preferences`, `sources`, `companies`, `jobs`, `trust`, `matching`, `rules`, `today`
(brief), `alerts`, `pipeline` (applications, rounds, notes), `followups`, `offers`, `coach`, `studio` (documents, packs), `agents`, `resume`, `prepare`, `ask`, `network`,
`mcp`, `integrations` (gmail, calendar), `settings`, `proposals`, `history`, `health`.

## 4. Request layers

```mermaid
flowchart LR
  R["HTTP request"] --> M["Middleware: request id, CORS, security headers, body-size limit"]
  M --> A["Auth dependency: verify access token, load user, set app.user_id for RLS"]
  A --> RT["Router: Pydantic validation, idempotency key"]
  RT --> SV["Service: rules, stage order, approval, calls AI gateway if needed"]
  SV --> RP["Repository: SQL scoped by user_id, version check"]
  RP --> DB[("PostgreSQL")]
  SV --> EV["Events and proposals (history, undo)"]
  RT --> ER["One error shape: {detail: {code, message}}"]
```

Rules: routers never run SQL; repositories never apply business rules; services never read the HTTP request; every error becomes
`{"detail": {"code": "...", "message": "..."}}` with a message in plain words (NFR-SEC-01).

## 5. Sign-in, token refresh and logout

```mermaid
sequenceDiagram
  participant B as Browser
  participant N as Next.js proxy
  participant A as FastAPI
  participant D as PostgreSQL
  participant R as Redis
  B->>N: POST /api/auth/login (email, password)
  N->>A: forward
  A->>R: check lockout counters
  A->>D: load user, verify Argon2 hash
  A->>D: create refresh token (hash), new family
  A-->>B: access token (15 min, JSON) + refresh cookie (HttpOnly, Secure, SameSite=Strict, Path=/api/auth)
  Note over B: access token kept in memory only
  B->>A: GET /api/today (Authorization: Bearer access)
  A-->>B: data
  Note over B: access token expires
  B->>A: POST /api/auth/refresh (cookie + X-NxtRole-CSRF header)
  A->>D: mark old token used, issue new one in the same family
  A-->>B: new access token + new cookie
  Note over B,A: if an already-used refresh token arrives, the whole family is revoked
  B->>A: POST /api/auth/logout
  A->>D: revoke the family
  A-->>B: cookie cleared
```

Two tabs: the browser takes the **Web Locks** lock so that one tab refreshes at a time, and the server also accepts a just-used token for 10 seconds without issuing another (D-050). A **BroadcastChannel** tells the other tabs about signing in and out. Every request checks that its sign-in is still alive, so signing out a device works at once. Recovery by code (`/login/recover`, D-027) revokes all sessions.

In the web app: `lib/session.ts` (the token, in memory), `lib/api.ts` (adds it, refreshes once, retries), `features/auth/RequireSignIn.tsx` (the screen guard).

## 6. The morning run

Starts at **00:00 UTC (05:30 IST)** (D-030) and must finish before 07:00 IST. Push is sent at or after 07:00 IST.

```mermaid
flowchart TD
  S["GitHub Actions starts the worker"] --> L{"Redis lock free?"}
  L -- no --> X["Exit: another run is active (E-21)"]
  L -- yes --> F["Fetch all sources in parallel (timeouts, retries, rate limits)"]
  F --> C["Clean: salary to rupees per year, city aliases, plain text"]
  C --> DD["De-duplicate by fingerprint; record sightings; mark closed jobs"]
  DD --> T["Trust check in code (AI only for 'specific description')"]
  T --> RU["Apply the owner's confirmed rules (hidden jobs are counted)"]
  RU --> E["Embeddings (fastembed) and keyword search rank the rest"]
  E --> TOP["Take the top N (default 30), skipping Risky jobs"]
  TOP --> SC["AI scores each job twice with three quoted reasons (budget-paced, section 10)"]
  SC --> Q["Code checks every quote appears in the post; drop bad reasons"]
  Q --> PK["Queue pack drafts for the top 3 High-trust jobs (Phase 10)"]
  PK --> BR["Save the brief; if AI limits were hit, mark 'drafts pending'"]
  BR --> FU["Follow-up check (day 7, 14, 21)"]
  FU --> CL["Clean-up: expired data, retention"]
  CL --> PU["Notification: held until 07:00 IST, then one push"]
  PU --> UL["Release lock, write run_log stats"]
```

If the run fails, Today shows the previous brief with a "stale" label and one push says so (E-22).

### 6.1 As built (Phase 8, D-062)

- A run is a command (`app.cli run morning|radar`), started by `.github/workflows/schedule.yml` or by hand. It takes a Redis lock with an expiry; a second
  run is skipped. A run left "running" by a crash is closed by the next one.
- The morning run: fetch → trust → AI description check → per person: waiting resume reading → score → brief → alerts → dispatch. The radar scores only new
  and waiting jobs and rebuilds an existing brief. One person's failure does not stop the others; a failed morning run queues one alert.
- Alerts are rows first (`notifications`, unique key), then sent when settings allow (quiet hours, cap, expiry). The service worker (`web/public/sw.js`)
  shows them and opens the app's page only.

## 7. Agents: pause, approve, resume (D-064; built in Phase 10)

An **agent** here is a graph of fixed steps. Some steps call the AI; the order, the tools, the checks and the limits are code.

### 7.1 Company research

```mermaid
flowchart LR
  P["Our job posts: count the stack (code)"] --> W["Careers and blog pages (safe fetch)"]
  W --> A["GitHub organisation and Hacker News (public APIs)"]
  A --> S["Summary by AI: public page text only"]
  S --> Q["Code keeps 'what they build' only if the quote is on the page"]
  Q --> B["company_briefs: shared, reused for 7 days"]
```

### 7.2 Application pack

```mermaid
flowchart LR
  C["company (reuse the brief, or research)"] --> F["facts from the approved profile, identity removed"]
  F --> W["write: bullets, note, why this role"]
  W --> K["check: code, then a second model"]
  K -- "failed, at most twice" --> W
  K --> D["draft version in documents"]
  D --> I["interrupt: wait for the owner"]
  I -- "approve" --> E["finish, forget saved steps"]
```

```mermaid
sequenceDiagram
  participant U as Owner
  participant W as Web app
  participant A as FastAPI
  participant G as Agent graph
  participant D as PostgreSQL
  U->>W: Make application pack
  W->>A: POST /api/documents/pack
  A->>D: document 'making' + agent run 'queued'
  A-->>W: 202
  A->>G: after the answer: claim the run
  G->>D: save progress after every step (schema langgraph)
  G->>D: draft version, run 'waiting_approval'
  W->>A: GET /api/documents/{id} every few seconds
  U->>W: fill the blanks, Approve pack
  W->>A: POST /api/documents/{id}/approve
  A->>D: one transaction: approved + history row (Undo)
  A->>G: resume past the interrupt, delete saved steps
```

- **Nothing is sent or submitted.** The owner copies the words and applies on the company's page.
- **Waiting, not failing:** when the free AI limit is used up, the run stays `queued` with its reason; "Retry now" or the next scheduled run carries
  on from the last saved step. A run cut off by a restart is treated the same after 10 minutes (E-44).
- **Limits per run:** 6 tool calls, 25 steps, 180 seconds, 40,000 tokens.
- The morning run drafts packs for the 3 best High-trust matches (it can be switched off in Settings).

## 8. Gmail script and Calendar (D-066; built in Phase 12)

```mermaid
sequenceDiagram
  participant S as Gmail script (owner's Google account)
  participant A as FastAPI webhook
  participant D as PostgreSQL
  S->>A: POST /api/webhooks/gmail (ping)
  A-->>S: 202 with the Gmail search to run
  S->>A: POST /api/webhooks/gmail (emails, key id, time, HMAC-SHA256 signature)
  A->>A: reject if older than 5 min, wrong signature, too large, or too often
  A->>D: claim each message id (a repeat does nothing)
  A->>A: rules in code read the email (no AI)
  alt job alert from LinkedIn, Naukri or Instahyre
    A->>D: add the owner's private jobs, then the trust check
  else clear rejection or certain invite for one application
    A->>D: one transaction: move the card, history row "Gmail", Undo
  else anything else about an application
    A->>D: a suggestion, or "which application?" / "have a look"
  end
  A-->>S: 202 with the next search
```

- The email's text is used in memory and forgotten. Kept for 30 days: sender domain, cut subject, time, kind and what was done.
- The script remembers which messages NxtRole accepted, so a failed run sends them again; the server ignores repeats.
- **Matching** is by company name or sender domain, narrowed by the job title. Two possible cards means the owner chooses.

**Calendar.** `integrations/calendar/sync.py` makes Google Calendar look like the pipeline: it lists the events there should be (future rounds
that are not cancelled), compares them with the events it made, and adds, changes or removes the difference. It runs after any request that may
change a round (after the answer is sent) and in the morning run, so a failed or undone change is put right later. If Google refuses the saved
sign-in the connection shows "Reconnect"; if Google is down, a **circuit breaker** (stop trying for a while after repeated failures) waits two
minutes. The pipeline never depends on either.

**Company radar (Phase 13).** The morning run checks each watched company at most once in 20 hours: its newest job post, and the public
careers page, blog, GitHub organisation and Hacker News, through the same safe fetch as research. The newest item of the last 14 days is kept on
the company. Interviews within 14 days get their company researched.

## 9. Background work and the free scheduler budget

**Queue.** `background_jobs` rows, taken with `select … for update skip locked`, with `run_after` for backoff, a dedupe key, and stale-lock reclaim (D-026).
**Locks and limits.** Redis keys with expiry: `lock:morning:{user}`, `lock:discovery`, per-provider rate counters. Redis down → the worker refuses to run scheduled work
(safe) and the API falls back to database-based rate limits for sign-in only (E: Redis down).
**Where the worker runs.** Locally: a terminal command. Production: GitHub Actions. Burst work started by the owner (a pack, research, an export) is launched by the API
with a `repository_dispatch` call (a fine-grained GitHub token limited to this repository's Actions, kept in Vercel's environment). Phase 15 measures whether Vercel
functions can run short steps inline; if so the burst start-up cost disappears (D-038).

| Workflow | Schedule (UTC) | IST | Notes |
|---|---|---|---|
| `morning.yml` | `0 0 * * *` | 05:30 | Section 6. Up to 15 minutes |
| `discovery.yml` | `30 1-15 * * *` | 07:00 to 21:00 hourly | 15 runs; the 07:00 run sends the morning push; also retries "Drafts pending"; light, cached dependencies |
| `burst.yml` | `repository_dispatch` | on demand | Packs, research, export, delete, calendar sync |
| `backup.yml` | `30 20 * * *` | 02:00 | Dump, upload to private storage, check |
| `security.yml` | weekly | Sunday | Dependency audit and secret scan |

**Estimated budget (private repository, 2,000 free Linux minutes a month, billed in whole minutes per job).** These are **estimates to be measured in Phases 8 and 15** (D-040).

| Item | Runs a month | Minutes each | Minutes |
|---|---|---|---|
| Morning run | 30 | 15 | 450 |
| Discovery (hourly, 07:00 to 21:00 IST, 15 a day) | 450 | 2 | 900 |
| Backup | 30 | 3 | 90 |
| Burst runs (about 2 a day on demand) | 60 | 3 | 180 |
| Weekly security job | 4 | 5 | 20 |
| **Total** | | | **1,640 (82%)** |

Levers if usage nears the limit, in this order: discovery every 2 hours (about 450 minutes saved); fewer top-N jobs; run bursts inline (if Phase 15 allows); make the
repository public (code is not secret; secrets live only in encrypted settings) for unlimited standard-runner minutes. Settings > Agents shows the month's estimated minutes (from `run_logs`).
Scheduled runs can start late (GitHub documents delay under load), so every run is idempotent and `health` reports "last run too old" (NFR-REL-02).

**Keeping the free database awake.** The hourly run touches the database, so the 7-day pause rule never triggers while the schedule works (E-21).

## 10. AI gateway (D-025, D-033, D-053; built in Phase 5)

Every AI call goes through one function, `Gateway.run` in `api/app/ai/gateway.py`. Nothing else talks to a provider.

```mermaid
flowchart TD
  CALL["Caller gives: a purpose, a prompt id@version, the data, a Pydantic answer type, the owner's identity"] --> LOCK{"Key set and Zero Data Retention confirmed?"}
  LOCK -- no --> STOP["Refused: nothing is sent"]
  LOCK -- yes --> RED["Privacy guard: replace identity with markers; fence outside text"]
  RED --> LEAK{"Any personal value still there?"}
  LEAK -- yes --> STOP
  LEAK -- no --> BUD{"Free limits: room this minute and today?"}
  BUD -- "no" --> NXT["Next model in the chain"]
  BUD -- ok --> SND["Groq official client, strict JSON schema, timeout"]
  SND -- "429 or server error" --> NXT
  SND --> OK{"Answer fits the type?"}
  OK -- no --> RET["Ask again, at most 2 more times"]
  RET --> SND
  OK -- yes --> USE["Count requests and tokens; return the answer"]
  NXT -- "no model left" --> WAIT["Say when to try again; the job waits"]
```

| Part | File | What it does |
|---|---|---|
| Purposes and models | `ai/models.py` | Each purpose names a role (`main`, `small`, `judge`), whether it carries personal data, and its limits. The chain per role comes from configuration: `openai/gpt-oss-120b` → `openai/gpt-oss-20b`; judge `qwen/qwen3.8-27b` (preview) → `openai/gpt-oss-20b` (D-053) |
| Provider | `ai/transport.py` | The only code that calls Groq. Provider errors become ours: rate limited, unavailable, bad answer, not set up, too large. Retries are the gateway's, not the client's |
| Privacy guard | `ai/privacy.py` | Removes emails, Indian and international phones, government ID numbers and private lines (date of birth, parents' names) always; name, links, address and extra words as the owner confirmed. Checks again before sending |
| Prompts | `ai/prompts/*.md` | One file per `name@vN`; outside text goes between `<untrusted_data>` tags with an instruction to ignore instructions inside |
| Limits | `ai/budget.py` | Counts per model per minute and per IST day in Redis and paces calls. If Redis is down, calls go ahead and the provider's own limit still applies |
| Usage | `ai/usage.py`, table `ai_usage` | Requests, tokens, errors and rate-limit hits per day and model. Status: normal, using backup, limits used, not set up, privacy not confirmed |
| Recordings | `ai/cassettes.py` | Record real answers once; tests replay them without the network |

**Not built yet:** agent traces, evaluation sets and the in-app "All limits used" banner (their phases).

### 10.1 Reading a resume (Phase 5)

```mermaid
sequenceDiagram
  participant W as Web app
  participant A as API
  participant S as Private storage
  participant G as AI gateway
  W->>A: POST /api/files/uploads
  A-->>W: one-file upload address (10 minutes)
  W->>S: PUT the file (through the API in local development)
  W->>A: POST /api/files/{id}/complete
  A->>A: check contents, read the text, find identity
  A-->>W: what will be hidden
  W->>A: POST /api/profile/parse (the confirmed list)
  A->>A: save a background_jobs row, answer 202
  A->>G: after the answer is sent
  G-->>A: facts with quotes
  A->>A: drop facts whose words are not in the resume; save a proposal
  W->>A: GET /api/profile (every 2 seconds while reading)
  W->>A: approve (possibly edited): a profile version and a history row
```

- The job runs **inside the API process** until the Phase 8 worker. A job cut off by a restart (running for 10 minutes, or never started for 2) shows as interrupted and can be started again.
- Storage is a small interface (`files/storage.py`): a private local folder now, Supabase Storage in Phase 15 (D-029).
- A long resume is cut at 30,000 characters and read in parts that fit the per-minute limit.

## 10a. Jobs: sources, cleaning and trust (D-056, D-057; built in Phase 6)

```mermaid
flowchart LR
  W["Watched companies"] --> A["Adapter (one per board type)"]
  A -->|"postings"| N["Clean for India: place, pay, experience, plain text"]
  M["Add a job: link or by hand"] --> N
  N --> S["Save: update, merge, repost, close"]
  S --> R["Trust rules in code"]
  R --> I["One AI opinion: is the description specific?"]
  R --> L["Jobs screen"]
  I --> L
```

| Part | Where | What it does |
|---|---|---|
| Adapter | `sources/{greenhouse,lever,ashby}.py` | Turns one board's answer into the same `Posting` shape. Adding a source means one new adapter |
| Source client | `sources/http.py` | Only the three job-board hosts; 1 request a second per host; 3 tries; honours `Retry-After` up to 30 seconds; 25 MB cap |
| Safe page fetch | `sources/safe_fetch.py` | For links a person pastes: the rules of `docs/SECURITY.md` 4.6 |
| Cleaning | `jobs/{text,places,salary,requirements,identity,normalize}.py` | Keeps jobs in India or open to it; never guesses a salary |
| Saving | `jobs/ingest.py` | Every listing is a sighting; same fingerprint merges; a new id within 60 days is a repost; closed after 2 readings without it |
| A run | `jobs/fetch.py` | One transaction and one lock per board, so a failing board never stops the others. A source is "paused" only when it fails and none of its boards worked |
| Trust | `trust/{rules,service,judge}.py` | Versioned rules give pass, warn or fail with the words behind it. A fail makes Risky, a warn makes Check first. The AI can only add a warning, and never sees a Risky job or contact details |
| Companies | `companies/{detect,service}.py` | Finds the board from an address, a careers page or the name; the owner confirms before anything is saved |

**Shared and private.** Companies and jobs from boards are shared rows; what a person does with them (watch, save, skip, hide) is private (row-level security).
A job added by hand is visible only to the person who added it.

**When it runs.** After a company is added or "Retry now" (inside the API process), and with `uv run python -m app.cli fetch-jobs`. The Phase 8 scheduler runs it hourly.

## 10b. Matching (D-034, D-060, D-061; built in Phase 7)

```mermaid
flowchart LR
  J["New or changed job"] --> E["Local vector (fastembed), in pieces"]
  P["Approved profile"] --> PV["Profile vector"]
  R["Confirmed rules"] --> F["Filter in the database"]
  E --> F
  F --> K["Rank: meaning + wanted titles + age (reciprocal rank fusion)"]
  PV --> K
  K --> T["Top 30, never Risky, plus up to 3 outside the rules"]
  T --> A["AI scores twice (main, then judge)"]
  A --> Q["Code checks every quote; drops bad ones"]
  Q --> S["job_scores: score, unsure, reasons"]
  S --> L["Owner labels test the scores (eval)"]
```

- **Rules** are database conditions (`app/rules/filter.py`), so the list, its counts, search results' notes and scoring agree. A detail a post does not state never hides it.
- **Search** merges full text and title/company matches with the nearest job vectors; without the model it searches words only.
- **Scoring** keeps one row per job, profile version and prompt; the same words and wishes are never scored twice. When AI limits run out, rows stay pending.
- **Suggestions** are made right after the third similar skip and wait for the owner (`app/rules/learn.py`).
- The model (about 200 MB on disk) loads on first use, runs two threads, and failure never breaks fetching or search.

## 10c. Pipeline, follow-ups, offers and coach (D-063; built in Phase 9)

```mermaid
flowchart LR
  A["Screen: a change with the card's version"] --> H["History engine: check version, change fields, write one event"]
  H --> C["applications (stage, rounds, offer, notes, follow-up)"]
  C --> N["Next step and Today (code)"]
  C --> F["Follow-up plan: day 7, 14, 21 (code)"]
  F --> D["Draft by the small model, without identity"]
  O["Offer terms"] --> T["Tax table of the year + code = pay in hand"]
  L["Offer letter text"] --> R["Identity removed"] --> M["Model lists clauses"] --> Q["Code keeps only quoted ones"]
  C --> K["Counts per group (code)"] --> W["Model words them; numbers checked"]
```

- **One version per card**: a stale tab gets `409`, and an Undo takes back everything one action set. History keeps only changed fields.
- **Money and counting are code.** The AI writes text only, and each text is checked (quotes in the letter, numbers in the counts, no links in drafts).
- The morning run drafts due follow-ups (at most 10), queues reminders for interviews, offers and follow-ups once each, and words the coach.

## 10d. Ask, notes, Network and MCP (D-065; built in Phase 11)

```mermaid
flowchart LR
  Q["Question"] --> P["Plan (small model): which tool?"]
  P -->|tool| T["Tool: code reads the owner's rows, gives lines with sources"]
  T --> P
  P -->|change asked| S["Proposal (nothing changes)"]
  P -->|enough| W["Answer (main model), streamed"]
  S --> W
  W --> C["Code: keep known citations, flag unknown numbers, save"]
  S -.-> O["Owner approves or rejects: history row, Undo"]
```

- **Limits:** 6 tools an answer, never the same one twice, 10 questions a minute, one answer at a time per chat. Older messages are summarised so a
  long chat still fits the free limit. Chats unused for 30 days are deleted.
- **Notes search (RAG):** notes → pieces of 600 characters → vectors on this computer; search merges exact words with closest meaning
  (reciprocal rank fusion). "RAG" means the answer is written from pieces found first.
- **Network:** CSV read in memory → emails dropped → companies matched by name → a referral written with `{name}`, filled in by code.
- **MCP:** a separate door for other AI apps. A bearer token → its owner and scopes (a database function that answers only for a hash) → the same
  read tools as Ask → a call log without words.

## 11. Local and production

```mermaid
flowchart LR
  subgraph Local["Local (Docker Engine in Ubuntu on WSL 2)"]
    LW["web: next dev :3000"] --> LA["api: uvicorn :8000"]
    LA --> LP[("Postgres + pgvector (container)")]
    LA --> LR[("Redis (container)")]
    LK["worker: python -m app.worker"] --> LP
    LK --> LR
    LS["Storage: local folder with the same signed-URL interface"]
  end
  subgraph Prod["Production (free tiers)"]
    PW["Vercel: web + API"] --> PP[("Supabase Postgres + Storage")]
    PW --> PR[("Upstash Redis")]
    PG2["GitHub Actions: worker"] --> PP
    PG2 --> PR
  end
```

| Concern | Local | Production |
|---|---|---|
| Database | Container, same major version and `vector` extension | Supabase; Data API **off**; connection through the pooler for the API, direct for migrations |
| Files | Local folder behind the same storage interface | Supabase private bucket with signed URLs |
| Worker | `uv run python -m app.worker` | GitHub Actions workflows |
| Config | `.env` files filled in by the owner (templates in `.env.example`) | Vercel environment and GitHub secrets (D-020) |
| Secrets | Never committed; `check-config` lists what is missing | Same |
| Domain | `localhost` | `*.vercel.app` over HTTPS |

### 11a. Production as prepared in Phase 15 (D-069; not yet on a real host)

- **Web and API:** two Vercel projects (`web/`, `api/`), region Mumbai. The API entry is `app.asgi:app`. The web forwards `/api/*` and `/mcp` to it.
- **Database:** Supabase; the API and the scheduled runs use the transaction pooler (no prepared statements), migrations and backups the session pooler.
- **Files:** private Supabase bucket; the browser uploads straight to it with a one-time address.
- **Search by meaning:** off on the API host (the model does not fit); the scheduled runs use it.
- **Background work:** done in the API process after the answer, as locally. If the host stops it, the scheduled runs finish it: waiting and cut-off
  agent runs, job fetching, calendar sync. There is no `burst.yml` and no GitHub dispatch token (section 9 describes the earlier plan).
- **Workflows:** `schedule.yml`, `deploy-migrations.yml` (by hand), `backup.yml` (nightly, encrypted), `healthcheck.yml` (site, schedule, last backup).

## 12. Cross-cutting design

### 12.1 Errors, validation and idempotency
One error shape; every input validated by Pydantic on the server and zod in forms; create endpoints accept an `Idempotency-Key` and store the response for 24 hours; updates send
`version` (or `If-Match`) and get `409 conflict` on mismatch (E-27).

### 12.2 Proposals, history and undo
```mermaid
flowchart LR
  AG["Agent, Ask, or Gmail rules"] --> PR["proposals: pending, with base_version"]
  PR --> OW{"Owner: Approve, Edit, Reject"}
  OW -- Reject --> RJ["status rejected; nothing changes"]
  OW -- Approve --> TX["One transaction: check base_version, apply change, insert events row with before and after"]
  TX --> UN["Undo: insert an inverse event if nothing blocks it; otherwise explain what blocks it (E-28)"]
```
The single exception (D-004): rules in code may apply a "clear rejection" or "clear interview invite" move directly, still through the same transaction, event row and undo.

### 12.3 Time, money and language
Stored in UTC and rupees; shown in IST with the zone named for other zones; LPA for yearly pay; English only in v1.

### 12.4 Observability
`structlog` JSON logs with a request id and a redaction filter; `run_logs` for scheduled runs; the in-app agent log reads `agent_runs` and `events`. Sentry (`observability/errors.py`, `web/src/lib/errorReports.ts`) and Langfuse (`observability/tracing.py`) are optional and off without keys. Error reports carry no user, request body, local values or trail, and text is scrubbed; traces carry counts only (D-066). `check-config` lists which features are switched on.

### 12.5 Configuration
One module `api/app/config.py` reads environment variables with Pydantic settings, fails at start-up with a clear message listing missing names, and exposes `check-config`.
`.env.example` lists every variable with no values. The web app reads only `NEXT_PUBLIC_*` values that are safe in a browser.

### 12.6 Offline and install
The service worker caches the shell and the last loaded read-only screens, shows an offline notice, disables actions, and never queues changes silently (E-33). A web manifest makes it installable; the same worker
receives web push (VAPID keys generated locally by the owner, D-020).

### 12.7 Performance
Today is built before the owner opens the app (the brief is a stored row), so the screen is one small read. Lists are cursor-paginated. Heavy pages (landing 3D, charts) load lazily. Target: Today under 2 seconds on a phone (NFR-PERF-01).
