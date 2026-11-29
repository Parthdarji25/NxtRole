# Testing

Status: **Phase 1 design, 27 Nov 2026.** Inputs: `docs/ROADMAP.md` G, `docs/PRD.md` (Appendix A edge cases, NFRs), `docs/SECURITY.md` (threat tests), `docs/TECH_STACK.md`.
Phase 2 builds the test tooling; every phase adds its tests; Phase 13 runs the full suite.

**What a test is.** A small program that runs part of NxtRole with known input and checks the result. "A feature that compiles is not done" (CLAUDE.md section 6): a feature is done when its tests ran and passed.

## 1. Test layers

| Layer | Tool | What it proves | Real services? | When it runs |
|---|---|---|---|---|
| Unit (Python) | pytest | One function: salary parsing, trust rules, token rotation, quote check, redaction, stage order, tax maths | No | Every task, every push |
| Integration (API + database) | pytest + pytest-asyncio, real PostgreSQL (with pgvector) and Redis in Docker | Router + service + repository + migrations, row-level security, locks, queue | **Yes**, never mocks of the database | Every API task, every push |
| Contract | pytest (checks real responses against `docs/API_DOCUMENTATION.md` shapes and the OpenAPI file) | The API still matches its documented contract | Yes | Every push |
| Component (web) | Vitest + Testing Library | Each screen part: states (loading, empty, error, success), keyboard, labels | No | Every UI task |
| End to end | Playwright (Chromium, Firefox, WebKit; desktop 1440 and phone 390 sizes) | Whole journeys as a user (UJ-1 to UJ-9) | Yes (app, API, database) | End of each feature phase; full suite in Phase 13 |
| Visual | Playwright full-page screenshots compared with approved pictures of the app (checked against the mocks by eye) | Screens do not change by accident | Yes | From Phase 3, on the founder's laptop only (D-046) |
| Accessibility | `@axe-core/playwright` + keyboard-only runs + contrast script | WCAG 2.2 AA basics (NFR-A11Y) | Yes | Every UI phase |
| AI evaluation | pytest evaluation sets built from the owner's labelled jobs and recorded model answers | Scores agree with labels at least 85%, 0 invented facts, Ask answers at least 90%, tool choice at least 18 of 20 | Recorded answers by default; live model on demand | Phases 7, 10, 11; in CI from 13 |
| Security | pytest + Playwright (cross-user, SSRF table, injection set, CSP, headers, webhook replay) | Controls in `docs/SECURITY.md` | Yes | From Phase 4; full in Phase 14 |
| Performance | Lighthouse (mobile profile), a small load test, query-plan checks | NFR-PERF targets | Yes | Phases 13 and 14 |
| Migration | CI job: apply all migrations to an empty database, `alembic check`, run the row-level-security test | The schema and models agree | Yes | Every push |
| Restore drill | `uv run python -m tests.restore_drill`: back up the test database, restore into an empty one, compare row counts | FR-216 | By hand | Phase 15 (done), then monthly |

## 1a. How to run the tests (Windows PowerShell)

Start the containers first (`wsl docker compose up -d`) for anything marked "needs containers".

| From | Command | Runs | Needs containers |
|---|---|---|---|
| `api/` | `uv run pytest tests/unit` | Unit tests | no |
| `api/` | `uv run pytest` | Unit and integration tests (uses `nxtrole_test` and Redis database 1; tests empty them) | yes |
| `api/` | `uv run ruff check .` · `uv run ruff format --check .` · `uv run mypy app tests migrations` | Lint, format, types | no |
| `web/` | `pnpm test` | Component tests | no |
| `web/` | `pnpm lint` · `pnpm typecheck` · `pnpm build` | Lint, types, build | no |
| `web/` | `pnpm e2e` | All browser tests. Builds the web app (port 3100) and starts an API (port 8100) on a **throw-away database** named `…_e2e_test`, so your account is never touched; `pnpm dev` can keep running | yes |
| `web/` | `pnpm e2e:update-pictures` | Replaces the approved screen pictures after an intended change; look at them before committing | yes |
| root | `node scripts/mock-viewer/screenshots.mjs` then `node scripts/mock-viewer/review.mjs` | Builds `docs/visual-review/index.html`: every mock beside the app | no |

Integration tests refuse to run unless the test database name ends in `_test`.

## 1b. Screen tests added in Phase 3

| File | What it checks |
|---|---|
| `web/e2e/smoke.spec.ts` | Landing leads to sign-in; the API answers through `/api`; security headers; no console errors |
| `web/e2e/accessibility.spec.ts` | Every route, at 1440 and 390 px, light and dark: axe (WCAG 2.2 AA rules), one visible `h1`, correct theme, no sideways scrolling |
| `web/e2e/shell.spec.ts` | 320 px and 200% zoom, long headings, icon-only side menu, phone tabs, keyboard reach, theme without a flash, reduced motion, slow network, one primary button, 404, no showroom in production |
| `web/e2e/visual/routes.spec.ts` | 28 routes × 2 sizes × 2 themes = 112 pictures. Today's date is replaced with fixed words |
| `web/src/styles/tokens.test.ts` | The tokens equal the mock file; every text colour pair reaches 4.5:1 in both themes |

Automated checks do not replace a person: a screen-reader pass (NFR-A11Y-05) is still to be done in Phase 13.

## 1c. Sign-in and history tests added in Phase 4

| File | What it checks |
|---|---|
| `api/tests/unit/test_passwords_and_tokens.py`, `test_api_rules.py`, `test_setup_local.py` | Hashing, token forgery, password rules, pages, rate limits, body size, settings |
| `api/tests/integration/test_login.py`, `test_sessions.py`, `test_account.py` | Sign-in, lockout, refresh rotation and reuse, sign-out, recovery, password change, devices |
| `api/tests/integration/test_history.py`, `test_idempotency.py` | History, undo, proposals, repeated requests |
| `api/tests/integration/test_row_level_security.py`, `test_every_route_is_protected.py` | Users cannot see each other's rows; no address works without sign-in |
| `api/tests/integration/test_account_commands.py` | `create-owner`, `reset-password`, sessions commands |
| `web/src/lib/api.test.ts`, `safeNext.test.ts`, `features/auth/*.test.tsx`, `features/account/*.test.tsx` | One shared refresh, tabs, the sign-in guard, forms, Undo |
| `web/e2e/auth.spec.ts`, `account.spec.ts` | Sign in, reload, two tabs, sign out, lockout, expired token, passwords, devices, recovery, name and Undo |

The browser tests make new passwords for every run. `api/tests/e2e_server.py` builds their database.

## 1d. Resume, profile and AI tests added in Phase 5

| File | What it checks |
|---|---|
| `api/tests/unit/test_privacy.py` | Every phone format, emails, ID numbers, private lines, names; what is left alone |
| `api/tests/unit/test_transport.py`, `test_check_ai.py` | The request to Groq, its errors, recordings, logs, `check-ai` |
| `api/tests/unit/test_resume_text.py`, `test_profile_facts.py` | Reading PDF and Word; scanned, locked, huge, long files; the quote check; preference rules |
| `api/tests/integration/test_gateway.py` | Fallback, retries, pacing, daily limits, privacy locks |
| `api/tests/integration/test_files.py`, `test_profile.py`, `test_preferences.py` | Upload, duplicates, suggest, approve, versions, undo, rules, other users |
| `api/tests/integration/test_recorded_ai.py` | The synthetic resume read with Groq's recorded answer. Recorded 28 Nov 2026 |
| `web/src/features/**/*.test.ts(x)` | Comparing facts, typed values, every state of step 1, step 2, Search, Privacy, rules, the gate |
| `web/e2e/profile.spec.ts` | Real browser: upload to version 2 with undo, rules, refused and large files, phone flow, accessibility of each state |

**The stand-in AI.** Tests never call Groq. API tests use `tests/ai_helpers.FakeTransport` (it answers what the test says, and remembers what it was sent); the browser tests give it one fixed answer about the synthetic resume.

**Recorded answers (cassettes).** `uv run python -m tests.record_ai` sends the **synthetic** resume (identity removed) to Groq once with the key in `api/.env` and saves each answer in `api/tests/fixtures/ai/` as `prompt__model__date__hash.json`. Tests replay a file only when the request is exactly the same, so changing a prompt means recording again. Never record from a real resume.

## 1e. Jobs and trust tests added in Phase 6

| File | What it checks |
|---|---|
| `api/tests/unit/test_adapters.py`, `test_detect.py` | The three adapters on recorded boards; finding a company's board |
| `api/tests/unit/test_job_cleaning.py` | Salary, places, experience, notice, plain text, matching keys |
| `api/tests/unit/test_trust_rules.py` | Every rule true and false, including harmless sentences about money and WhatsApp |
| `api/tests/unit/test_safe_fetch.py`, `test_source_client.py` | Hostile links; request pacing, retries, `Retry-After`, size limits |
| `api/tests/integration/test_job_tables.py`, `test_fetch_jobs.py`, `test_trust.py`, `test_jobs_api.py` | Row-level security, merging, reposts, closing, failures, the command, the AI check, every route |
| `web/src/features/jobs/jobs.test.tsx` | The connected screens: what is sent, Undo, empty, error and not-found states |
| `web/e2e/jobs.spec.ts` | Real browser: watch a company, read jobs, check one, skip and undo, add a scam by hand, safety rules, the phone flow |

**Recorded boards.** `uv run python -m tests.record_sources` saves real public board answers in `api/tests/fixtures/sources/` as `source_YYYY-MM-DD_board.json`, with contact details removed.
Tests and browser tests answer from these files and never call a job board.

## 1f. Matching tests added in Phase 7

| File | What it checks |
|---|---|
| `unit/test_embed.py`, `unit/test_matching.py` | Text pieces, loading the local model once and again after failure, rank fusion, quote checking, rule words. One test runs the real model when its files are present |
| `integration/test_embeddings.py` | Vectors for new and changed jobs only, private jobs stay private, search column follows edits, profile vectors |
| `integration/test_rules.py` | Every rule kind hides only what clearly breaks it; saved and added jobs stay; add, edit, delete, undo; suggestions after 3 skips, 30-day dismissal |
| `integration/test_search.py` | Words and meaning, falls back without the model, only the owner's open jobs |
| `integration/test_scoring.py` | Two passes, bad quotes retried and dropped, unsure cases, risky never scored, cache, limits leave jobs pending, injection fenced, new profile version, outside rules, match sort, labels, eval and commands (stand-in AI) |
| `integration/test_recorded_ai.py` | Replays a real Groq scoring made with the invented profile (`tests/record_scores.py`) |
| `web/src/features/jobs/matching.test.tsx`, `web/e2e/jobs.spec.ts` | Scores, "Why it fits" states, labels, search, rules and AI settings on screen |

## 1g. Background runs, Today and alerts (Phase 8)

| File | What it checks |
|---|---|
| `integration/test_worker.py` | Morning and radar runs end to end, lock, safe repeats, crashed runs, AI limits, push timing, caps, quiet hours, gone devices, failures, the schedule and India dates |
| `integration/test_today.py` | Brief contents, "Not today" and "I applied" with undo, earlier days, devices and sign-out, push address checks, alert settings, agent log |
| `unit/test_push.py` | Keys, allowed push services, failure kinds, message contents, quiet hours |
| `web/src/features/today/today.test.tsx`, `web/e2e/today.spec.ts` | Today states, Apply and Not today, Fresh, alerts, agent log, setup steps, install files |

## 1h. Pipeline, follow-ups, offers and coach (Phase 9)

| File | What it checks |
|---|---|
| `integration/test_pipeline.py` | Cards from "I applied" and Saved, allowed moves, versions, double clicks, undo and what blocks it, rounds, offers, reapply, delete, another person's card, Today's week, note search |
| `integration/test_follow_ups_and_offers.py` | Due days, drafts once and without identity, mark sent, snooze, reply, ghosted, offer figures, missing tax year, compare, letter redaction and quote checks |
| `integration/test_progress.py` | Coach "too few", overview, tasks, made-up numbers refused, interview suggestions kept or dismissed, what to learn, morning reminders once |
| `unit/test_follow_up_rules.py`, `test_tax.py`, `test_pipeline_words.py`, `test_coach_and_letters.py` | Day maths, tax examples worked by hand, time zones and wording, group counting, letter checks |
| `web/src/features/pipeline/pipeline.test.tsx`, `progress/progress.test.tsx`, `web/e2e/pipeline.spec.ts` | Screens and forms; rollback and reload on conflict; the whole journey on desktop and phone with accessibility checks |

The browser journey cannot move the server's clock, so the test server gives its `pipeline-` accounts one application sent eight days earlier. Exact day
boundaries are tested in `test_follow_up_rules.py`.

## 1i. Agents, Studio, resume and preparation (Phase 10)

| File | What it checks |
|---|---|
| `integration/test_agents.py` | Pack to approval, blanks, invented claims rewritten then removed, the second model's veto, waiting for the AI, resume after a restart, token budget, one pack per job, risky and closed jobs, edits kept, research sources and namesakes, message drafts, agent settings, privacy of runs |
| `integration/test_resume_and_prepare.py` | Built resume, versions, ATS, keywords, `.tex`, wording review, PDF reading, interview list, predicted questions, pay, mock interview |
| `unit/test_agent_rules.py` | Claim checks, skill words, LaTeX escaping, ATS rules, page reading |
| `web/src/features/studio/agents.test.tsx`, `web/e2e/studio.spec.ts` | Screens and forms; the journey on desktop and phone with accessibility checks |

The AI and the web are stand-ins in these tests. The model's real behaviour is measured by the tailoring check below.

**Tailoring check (live).** `uv run python -m tests.eval_packs report.json` writes packs for 20 public job posts, read that day, from the **invented**
facts of `tests/record_scores.py`, with the real models. It counts removed and kept lines and any skill or number in a kept line that no fact states;
read the kept lines too, because code cannot judge meaning. It uses much of the free daily allowance.

**Results, 29 Nov 2026** (real models: `openai/gpt-oss-120b` writing, `qwen/qwen3.8-27b` judging):

| Run | Facts used | Packs | Resume lines kept | Skills or numbers not in the facts (counted by code) | What reading the lines showed |
|---|---|---|---|---|---|
| 1 | 7 bare facts (a role, years, skills) | 20 of 20 | 35 | 0 | The writer described work nobody stated; the judge removed most of it and also rejected most cover notes for naming the company. Some unproven lines passed |
| 2 (improved prompts, letters checked sentence by sentence) | The 20 facts the model read from the invented resume | 8 of 8 | 34 (1 note left blank) | 0 | 25 lines stayed within the facts. 9 tacked on a reading of a fact ("…, ensuring reliable releases") |

After run 2 a code check was added that removes such tacked-on endings. Applied to the saved results of run 2 it catches those 9 lines and none of
the other 25; it has **not** been run live since. Cover-note sentences rely on the second model's judgement, and a few readings of facts passed it, so
read a pack before you approve it (KI-069).

## 1j. Ask, notes, Network and MCP (Phase 11)

| File | What it checks |
|---|---|
| `integration/test_chat.py` | Tools and sources, redaction in streams, suggestions (edit, approve, undo, reject, refused), tool budget, limits, stop, privacy, 30-day clean-up |
| `integration/test_notes.py`, `test_network.py`, `unit/test_connections_csv.py` | Notes by words and meaning, index freshness; imports in many forms, matches, referral privacy, undo, deletion |
| `integration/test_connections.py` | Tokens, scopes, revocation, rate limit, call log, every MCP tool |
| `integration/test_gateway.py` | Streaming: markers, backup model, failures |
| `web/src/features/ask/ask.test.tsx`, `web/e2e/ask.spec.ts` | Screens; the journey on desktop and phone with accessibility checks, including an MCP call through the web address |

**Ask check (live).** In `api/`: set `NXTROLE_LIVE_EVAL=report.json`, then `uv run pytest tests/integration/test_eval_ask_live.py -s`. It asks 20
questions over invented records with the real models and prints tool choice and answer checks. Read the answers too.

**Results, 29 Nov 2026** (real models: `openai/gpt-oss-20b` choosing tools, `openai/gpt-oss-120b` answering; invented records):

| Run | Questions | Right tool | Answer passed | What changed after it |
|---|---|---|---|---|
| 1 | 20 | 16 | 13 | The planner failed some calls with no backup, answered record questions without looking, suggested changes for "send" and "delete", and two tools gave too little. Prompts, a backup model for the planner and both tools were fixed |
| 2 | the 9 that needed work | 8 | 8 | The planner now also falls back when its answer cannot be read; answers add no general advice |
| 3 | 20 | **20** | **19** | The miss: a source mark written as `[ S2 ]` was dropped; code now accepts it |

Targets (at least 18 of 20 tools, at least 90% of answers) are met on this small invented set. The founder's own questions are still the real test.

## 1k. Gmail, Calendar and error reports (Phase 12)

| File | What it checks |
|---|---|
| `unit/test_gmail_rules.py` | Rejections, invites with certain and uncertain times, receipts, offers, alert layouts, matching. The emails are made up (KI-075) |
| `integration/test_gmail.py` | Signature, age, size, key replacement, replay, auto-move with Undo, suggestions, choosing a card, alert jobs, retention, privacy |
| `integration/test_calendar.py` | Add, change, remove, Undo, no guests, encryption, reconnect, Google down, refused sign-ins, PKCE (against a stand-in Google) |
| `unit/test_observability.py` | Scrubbing, off without keys, traces without words, the circuit breaker |
| `web/src/features/integrations/integrations.test.tsx` | Script screen, suggestions on cards, Calendar states, browser error scrubbing |
| `web/e2e/integrations.spec.ts` | Desktop and phone: make the script, post a signed rejection, see the card move, undo, accessibility |

Nothing here reaches Google, Sentry or Langfuse (KI-076 to KI-079).

## 1l. Quality assurance (Phase 13)

| Suite | Command | What it checks |
|---|---|---|
| Requirements | `docs/qa/traceability.md` | Every requirement and the tests that cover it; the table is built by a script that fails on a missing test |
| API | `uv run pytest` (in `api/`) | Unit and integration tests, including `test_audit_gaps.py`, `test_signals.py` |
| AI evaluations | `uv run pytest tests/unit/test_ai_evals.py` | Recorded real answers graded again: Ask tool choice at least 18 of 20, answers at least 18 of 20, no unknown skill or number in pack lines, tacked-on results caught |
| Web | `pnpm test` (in `web/`) | Screens and helpers |
| Browser, Chromium | `pnpm e2e` | Journeys, accessibility of every screen, pictures, tablet widths (`layout.spec.ts`), keyboard (`keyboard.spec.ts`), failures mid-task (`resilience.spec.ts`), speed on a slowed phone (`performance.spec.ts`) |
| Browser, all three | `pnpm exec playwright install firefox webkit`, then set `ALL_BROWSERS=1` and run `pnpm e2e` | The journeys again in Firefox and WebKit, with accounts of their own |
| Data volume | set `NXTROLE_PERF=1`, then `uv run pytest tests/integration/test_load.py -s` | Main reads with 5,000 jobs and 300 applications: p95 under 300 ms |
| Coverage | `uv run pytest --cov` and `pnpm exec vitest run --coverage` | Which lines tests run. 29 Nov 2026: API 96%, web 74% |
| Live AI | GitHub, Actions, "Live AI evaluations" | The real models; by hand |
| By hand | `docs/qa/manual-test-script.md` | Real phone, screen reader, your own data |

Not covered by any test: a real phone receiving an alert, real Google and Gmail, and judgement of the AI's writing on your own facts.

## 1m. Security, privacy and load (Phase 14)

| File | What it checks |
|---|---|
| `integration/test_privacy_controls.py` | Export (everything, nobody else's, no secrets), deletion (no rows, no files, no sign-in), clean-up periods, change and webhook limits, encrypted alert key |
| `integration/test_idor.py` | Every address with a record id, tried by another user; the list comes from the API's description |
| `integration/test_security.py` | Hostile words, paths in ids, cross-origin, security headers |
| `integration/test_load.py` (`NXTROLE_PERF=1`) | Main reads with 5,000 jobs, 200 requests 20 at a time, the morning run |
| `web/e2e/privacy.spec.ts` | Export and delete on desktop and phone |

Results, 30 Nov 2026, development laptop: with 5,000 jobs every main read under 225 ms at the 95th percentile; 200 requests, 20 at a time:
none failed, 8 a second, 95th percentile 3.8 s (one API process); the morning run 62 s. The attack list is
`docs/security/pentest-2026-11-30.md`.

## 1n. Production preparation (Phase 15)

| Check | What it covers |
|---|---|
| `unit/test_production.py` | The Supabase file store (against a stand-in), which store is chosen, each unsafe production setting, `check-config` in production mode, the pooled database, search without the model, the streamed download |
| `integration/test_production_api.py` | Schedule health (never, late, ok), a file sent straight to the store and refused for its size, the host's public roles losing their rights |
| `unit/test_restore_drill.py` | The practice restore can only reach the test database |
| `uv run python -m tests.restore_drill` | Backup, encryption and restore with the real scripts: 30 Nov 2026, 56 tables and 114 rows the same in both; a second restore refused. Needs the containers |
| actionlint | The workflow files |

Not tested: anything on a real host (Vercel, Supabase, Upstash), the GitHub production workflows, rollback.

## 2. Folder layout

```
api/tests/
  unit/<domain>/test_*.py
  integration/<domain>/test_*.py       (real Postgres + Redis)
  contract/test_contract_*.py
  security/test_*.py                   (cross-user, ssrf, injection, headers)
  ai_evals/                            (evaluation sets, runner, reports)
web/src/**/*.test.tsx                  (component tests next to the code)
web/e2e/<journey>.spec.ts              (Playwright, D-044)
web/e2e/routes.json                    (every route with its mock names; used by tests and the review page)
web/e2e/visual/                        (screenshot test; approved pictures in visual/pictures/)
tests/
  fixtures/                            (recorded real responses; see section 4)
```

## 3. Naming and style

- Python: `test_<area>_<behaviour>` for example `test_auth_reused_refresh_token_revokes_family`. One behaviour per test, arranged as Given / When / Then in comments when it helps.
- Web: `describe('<Component>')` + `it('shows the empty state with a next step')`.
- Playwright: one file per user journey, named after the PRD id (`uj-2-morning.spec.ts`).
- Every test that covers an edge case from the register carries its id in the name or a marker (`@E-24`), so the register can be checked automatically.
- Tests are independent: each makes its own rows, scoped to its own user, and cleans up. No test depends on another's order.
- A failing test is investigated and fixed; **a test is never weakened to pass**, and nobody claims a test passed unless it was run and seen to pass.

## 4. Fixtures policy (golden rule 1)

- **No invented data in the app.** Test data lives only in `api/tests/fixtures/` (and inside test code for tiny inputs and stand-ins).
- Fixtures are **recorded real responses** (a real job board JSON, a real Groq answer, a real email subject line with identifiers removed). The file name carries source and date:
  `greenhouse_2026-12-01_board-jobs.json`, `groq_2026-12-04_score-job.json`.
- A fixture is recorded by a script (`scripts/record_fixture.py`) that strips identifiers and secrets, and the commit message says where and when it came from.
- A **hostile fixture** (a job post with a script tag, an injection sentence, a private-address link) is hand-written because the real world rarely provides one; it lives in `tests/fixtures/hostile/` and is labelled "synthetic hostile input" in its name.
- Resume and offer test files are **the founder's own documents with identity removed**, or a clearly synthetic file labelled as such; they are never committed if they contain real personal data.
- The mocks' example people and companies are never copied into fixtures or code.

## 5. CI gates (every push and pull request)

1. Lint and type checks: `ruff`, `mypy` (strict on `app/`), `eslint`, `tsc --noEmit`.
2. Unit, integration, contract and component tests.
3. Migrations apply to an empty database; `alembic check`; row-level-security test.
4. Dependency audits (`pip-audit`, `pnpm audit`) and the secret scan (D-036).
5. Security tests (cross-user matrix on every endpoint, SSRF table, header test).
6. End-to-end smoke journey (UJ-1 sign-in and Today) on Chromium; the full browser matrix runs nightly and in Phase 13.
7. Accessibility checks on built screens.
A failing gate blocks the phase. Coverage is reported but is **not** the goal; the register and the journeys are.

## 6. AI evaluation sets (D-033)

| Set | Built from | Pass mark | Phase |
|---|---|---|---|
| Scoring agreement | Jobs the owner labelled Good or Not for me (FR-069), with recorded model scores | At least 85% agreement | 7 |
| Quote integrity | Model answers with deliberately wrong quotes | 100% of wrong quotes detected and dropped | 7 |
| Claim checking | Pack drafts with planted invented facts | 0 invented facts pass | 10 |
| Injection | Hostile posts and notes (T-LLM-1) | 0 behaviour changes | 7, 10, 11 |
| Ask answers | 30 questions on the owner's own data | At least 90% correct with sources | 11 |
| Ask tool choice | 20 questions with a known right tool | At least 18 of 20 | 11 |
| Redaction | Seeded identity in resume, notes and offers | 0 leaks in gateway requests, logs and traces | 5 |
Evaluations run on **recorded** answers in CI (free, repeatable); a live run against Groq is a manual command that stays inside the daily token budget (D-033).

## 7. Performance targets (NFR-PERF)

Today under 2 s on a mid-range phone (measured with Playwright, D-067; see KI-087 for very slow networks); API reads under 500 ms at the 95th percentile; the hourly run under 10 minutes; the morning run before 7:00 AM IST; search under 500 ms. Query plans are checked for the jobs list, today and search (indexes in `docs/DATABASE_SCHEMA.md`).

## 8. Definition of done for a test task

The test exists; it fails first when the behaviour is removed (checked once); it passes; it is named with its register id; the register row below is updated with the real test name and status.

---

## 9. Edge-case register

Seeded from PRD Appendix A (E-01 to E-55), the Phase 1 checklist (E-56 to E-70), the Phase 2 checklist (E-71 to E-75) Phase 3 (E-76 to E-79), Phase 4 (E-80 to E-83) Phase 5 (E-84 to E-92) Phase 6 (E-93 to E-102) and Phase 7 (E-103 to E-109). **Status:** `planned` until the owning phase writes the test; then `written`, then `passing`. The "Planned test" column is the intended name (the phase may refine it).

| ID | Edge case | Phase | Expected behaviour | Planned test | Status |
|---|---|---|---|---|---|
| E-01 | First run with no data | 3, 8 | Every screen shows a "what to do next" empty state; no example data | `@E-01 empty-state wording` (component); `today.spec.ts` on a new account | passing |
| E-02 | No approved profile | 5 | Scoring, packs, drafts, tailoring blocked with "Approve your profile" | `test_profile_unapproved_blocks_scoring_and_packs` | passing for Resume and Studio (`preferences.test.tsx`, `profile.spec.ts`); scoring and packs in Phases 7 and 10 |
| E-03 | No sources and no watched companies | 6 | Today and Jobs say how to add one | `jobs.test.tsx`: says what to do when no company is watched | passing: Jobs; Today `guides a new owner to set up` |
| E-04 | No rules yet | 7 | Nothing hidden; Memory invites a first rule | `preferences.test.tsx`: says how to make the first rule; `test_before_saving_nothing_is_filtered` | passing |
| E-05 | Push not allowed or app not installed | 8 | Settings explain why and how; app still works | `says plainly when the browser blocks alerts` (today.test.tsx) | passing |
| E-06 | All AI limits used | 5, 8 | Banner "All limits used"; non-AI work continues; drafts "pending", retried at discovery runs; one push | `test_ai_all_limits_queue_and_banner` | passing: `test_ai_all_limits_queue_and_banner`, `test_when_all_limits_are_used_the_work_waits_and_nothing_is_lost`, `test_ai_limits_leave_scores_pending_and_still_make_the_brief`; banner `marks an old brief and shows the AI banner` |
| E-07 | One AI model in the chain fails or is slow | 5 | Next model answers; banner "Using backup" | `test_gateway_falls_back_down_chain` | passing: `test_gateway_falls_back_down_chain`; Today shows “Using backup” |
| E-08 | AI returns invalid or unparseable output | 5, 7 | Schema validation, 2 retries, then "unsure" or "pending" | `test_gateway_malformed_output_retries_then_pending` | passing: `test_gateway_malformed_output_retries_then_pending`; scoring in Phase 7 |
| E-09 | AI quotes text not in the post | 7 | Reason dropped; with none left the job is "unsure" | `test_scoring_drops_unverified_quotes`, `test_with_no_real_quote_the_score_is_unsure` | passing |
| E-10 | The same job on several sites | 6 | One job with sightings and "also found on" | `test_ingest_dedupes_same_job_listed_twice` | passing for one job listed twice on a board; the same job from several sources cannot merge until alert emails (Phase 12) and hand-added jobs are not merged (KI-039) |
| E-11 | Scam posts (fee, WhatsApp only, no company contact) | 6 | Risky; not scored; no pack; can be hidden with similar posts | `test_trust_fee_post_is_risky_and_unscored`, `test_posts_sharing_a_contact_are_hidden_together` | passing; packs refused in Phase 10 |
| E-12 | Reposted jobs | 6 | Repost count; level at most Check | `test_trust_repost_count_and_level`, `test_the_same_job_under_a_new_id_is_a_repost_within_60_days` | passing |
| E-13 | Closed or removed jobs | 6 | Marked Closed; snapshot kept; link may say it closed | `test_ingest_marks_closed_and_keeps_snapshot` | passing |
| E-14 | Salary in LPA, monthly, ranges, USD or missing | 6 | Normalised to rupees per year or "Not stated" | `test_salary_parser_formats` | passing |
| E-15 | City aliases, hybrid, several locations | 6 | One normalised place; hybrid and remote flags kept | `test_city_normalisation_aliases`, `test_jobs_in_india_or_open_to_it_are_kept` | passing |
| E-16 | Job text with markup, scripts or huge text | 6 | Plain text; long text cut with "show more" | `test_html_becomes_plain_text_without_code`, `test_long_text_is_cut_between_words` | passing |
| E-17 | Prompt-injection text in a post, email or note | 7, 10, 11, 12 | Treated as data; no change in scores or behaviour | `test_words_that_look_like_code_stay_as_words` | posts stored as text (Phase 6); AI injection set in Phase 7 |
| E-18 | Pasted link: invalid, http, private, redirect, huge, timeout, login wall | 6 | Clear message; by-hand form opens with the link kept | `test_fetcher_ssrf_and_limits_table`, `test_an_unusable_link_is_explained` | passing |
| E-19 | A job added by hand already exists | 6 | Duplicate found; owner offered the existing job | `test_add_job_duplicate_offered` | passing |
| E-20 | A source changes format or hits a rate limit (429) | 6 | That source "paused"; others continue; error logged | `test_one_failing_board_never_stops_the_others`, `test_when_a_source_asks_for_quiet_its_other_boards_wait` | passing |
| E-21 | Two runs overlap, or the free database is paused | 8, 15 | Lock stops overlap; a paused database is retried, then reported | `test_a_second_run_at_the_same_time_is_skipped`, `test_a_run_cut_off_earlier_is_closed_by_the_next` | passing (database retry untested against a real paused database) |
| E-22 | The morning run fails | 8 | Today shows the last brief with "stale" and one push | `test_a_failed_morning_run_says_so_once`, `today.test.tsx`: marks an old brief | passing |
| E-23 | Two tabs refresh the session together | 4 | One refresh succeeds; both tabs continue | `test_two_tabs_racing_both_continue`, `test_simultaneous_refreshes_create_one_new_token`, `@E-23 two tabs` (browser) | passing |
| E-24 | A used refresh token is presented again | 4 | Whole family revoked; sign-in needed | `test_auth_reused_refresh_token_revokes_family` | passing |
| E-25 | Forgotten password | 4 | Recovery code works; no email needed; new code issued | `test_recover_with_code_rotates_code`, `@E-25` (browser) | passing |
| E-26 | Too many failed sign-ins (lockout) | 4 | Rate-limit message; same wording for every failure | `test_auth_lockout_after_five_failures`, `wrong details … five tries lock` (browser) | passing |
| E-27 | Two tabs edit the same card | 9 | Second save rejected with 409 and "this card changed, reload" | `test_a_change_based_on_an_old_version_is_a_conflict` (profile, Phase 4); `test_pipeline_stale_version_returns_409` (Phase 9) | passing: profile and cards |
| E-28 | Undo after later changes | 4, 9 | Safe revert, or explains what blocks it | `test_undo_blocked_explains_dependency`, `test_undo_after_a_second_round_says_what_blocks_it`, `test_notes_written_later_do_not_block_undoing_a_move` | passing |
| E-29 | A move out of order, or Interview without a round | 9 | Refused with a plain message | `test_pipeline_invalid_moves_refused` | passing |
| E-30 | Interview times in other time zones or unclear | 9, 12 | Zone shown; unclear times become proposals | `test_an_unclear_round_time_is_refused`, `test_a_new_york_time_is_shown_in_india_time_with_theirs_beside_it`, `test_an_invite_that_is_not_certain_gives_no_time`, `test_an_uncertain_invite_only_asks_the_owner` | passing |
| E-31 | Gmail: same email twice, unclear email, unknown company, burst, script stopped | 12 | Idempotent; proposals; status shows last run | `test_a_rejection_closes_the_card_once_and_can_be_undone`, `test_an_unclear_reply_becomes_a_suggestion`, `test_emails_that_match_nothing_are_ignored`, `test_a_ping_connects_and_gives_the_search`; last run in `integrations.test.tsx` | passing (a burst is limited by size and rate; load test in 14) |
| E-32 | Calendar: token expired or revoked, event deleted outside, round cancelled | 12 | "Reconnect" state; no crash; event removed on cancel | `test_an_expired_sign_in_asks_to_reconnect`, `test_a_round_is_added_changed_and_removed`, `test_google_being_down_never_stops_the_pipeline` | passing against a stand-in; an event deleted in Google is only remade when the round changes (KI-080) |
| E-33 | Offline phone | 8 | Read-only last screens with an offline notice; nothing queued silently | `going offline says so, and coming back recovers` (resilience.spec.ts) | passing for the message and recovery; cached read-only screens in Phase 15 (KI-056) |
| E-34 | Slow network and repeated taps | 3, 4 | Loading states; retry; a repeated create makes one record | `@E-34` slow screen and double click (browser), `test_idempotency_key_replays_response`, `test_a_double_click_moves_once` | passing |
| E-35 | Data export | 14 | Contains every module's records and nobody else's | `test_export_contains_all_user_tables_only`, `privacy.spec.ts` | passing |
| E-36 | Delete my account and data | 14 | Rows, files, tokens, subscriptions removed; confirmation; resumable; verified | `test_delete_account_leaves_no_rows_or_files`, `test_a_run_waiting_when_the_account_goes_does_nothing`, `privacy.spec.ts` | passing |
| E-37 | Delete all contacts; replace the resume | 5, 11 | Confirmation; old data removed or versioned as specified | `test_replacing_and_deleting_need_confirming`, `test_resume_replace_makes_new_version` | passing |
| E-38 | Fewer than 5 applications in a coach group | 9 | "too few"; no percentage | `test_coach_too_few_group`, `test_a_group_under_five_is_too_few_and_has_no_percentage` | passing |
| E-39 | A dismissed rule suggestion | 7 | Not suggested again for 30 days | `test_rule_dismissal_30_days` | passing |
| E-40 | Offer without variable pay; new financial year; no tax table | 9 | Estimate works or says "Tax table not available for this year" | `test_offer_estimate_cases` | passing |
| E-41 | Offer letter text with personal data | 9 | Identity removed before AI | `test_offer_letter_redaction`, `test_identity_is_removed_from_a_letter_before_it_is_kept_or_sent` | passing |
| E-42 | LinkedIn CSV: other columns, odd encoding, duplicates, huge | 11 | Clear errors; bad rows skipped and counted; limits | `test_contacts_csv_variants`, `test_bad_rows_are_skipped_and_counted`, `test_a_bad_file_is_explained` | passing |
| E-43 | Pack with thin job text, missing answer, claim failing twice | 10 | Blanks flagged; failed claims removed or flagged; pack not approved | `test_pack_blank_and_failed_claims` | passing |
| E-44 | An agent run is interrupted (tab closed, restart) | 10 | Run survives and resumes on approval | `test_agent_resumes_after_restart`, `test_a_pack_waits_for_the_ai_and_resumes_where_it_stopped` | passing |
| E-45 | A pack requested twice (double tap) | 10 | One pack | `test_one_pack_a_job_and_never_for_a_risky_one` | passing |
| E-46 | Asking for another user's data or something destructive | 11 | Refused; attempt logged | `test_every_tool_reads_the_owners_records`, `test_chats_are_private_renamed_deleted_and_forgotten` | passing |
| E-47 | A streaming answer is cut off | 11 | Partial answer kept with retry | `test_stopping_keeps_what_was_written`, `the answer stream` (web) | passing |
| E-48 | A chat older than 30 days | 11, 14 | Deleted by clean-up | `test_chats_are_private_renamed_deleted_and_forgotten` | passing |
| E-49 | A revoked or leaked MCP token | 11 | Stops at once; calls limited and logged | `test_mcp_revoked_token_rejected`, `test_a_token_may_not_ask_too_often` | passing |
| E-50 | Quiet hours cross midnight; IST and UTC; the daily cap | 8 | Honoured across midnight; cap resets at midnight IST | `test_nothing_is_sent_in_quiet_hours`, `test_quiet_hours_may_pass_midnight`, `test_alerts_stop_at_the_daily_cap` | passing |
| E-51 | Reduced motion, 200% zoom, dark theme, keyboard, screen reader | 3 to 13 | All journeys still work | `accessibility.spec.ts` and `@E-51` tests in `shell.spec.ts` and `tokens.test.ts` | passing for Phase 3 screens; repeat each phase |
| E-52 | Resume placeholders `[N]`, over one page, LaTeX special characters | 10 | Export blocked until filled; page warning; characters escaped | `test_resume_versions_blanks_keywords_and_downloads`, `test_latex_commands_in_the_words_are_only_text`, `test_a_long_resume_is_over_one_page` | passing |
| E-53 | A small company with almost no public information | 10 | "Not found in any source"; nothing invented | `test_research_ignores_a_namesake_and_says_not_found` | passing |
| E-54 | A company brief older than 7 days | 10 | Marked old; refreshed on request | `test_a_brief_older_than_a_week_is_marked_old` | passing |
| E-55 | A browser without WebGL | 3 | Step cards and the tour message | `e2e: landing_no_webgl` (when the 3D view is built) | planned (3D view not built) |
| E-56 | **Access token expires in the middle of use** | 4 | One refresh, then the original request is retried once | `@E-56` in `api.test.ts` and `auth.spec.ts` | passing |
| E-57 | **Scanned (image-only) or password-protected PDF** | 5 | Rejected with a clear reason; nothing stored | `test_upload_scanned_and_protected_pdf` | passing: `test_upload_scanned_and_protected_pdf` |
| E-58 | **File over 5 MB** (and the 4.5 MB request limit) | 5 | Rejected before upload completes; direct-to-storage path works for 5 MB | `test_upload_size_limits` | passing locally: `test_upload_size_limits`, `profile.spec.ts`; direct-to-storage in Phase 15 |
| E-59 | **Wrong or changed board token** for a company feed | 6 | Source marked paused with a plain message; finder asks again | `test_feed_wrong_board_token` | passing |
| E-60 | **Missing posted date** | 6 | `posted_at` null; shown as "Found … ago"; the "posted within" filter uses the day it was first seen | `test_a_missing_date_stays_missing_and_a_future_one_is_corrected` | passing |
| E-61 | **Agent tool loop or step overrun** | 10, 11 | Step limit stops the run; clear message; no repeated charges | `test_a_run_stops_at_its_tool_budget`, `test_a_run_that_spends_all_its_tokens_stops` | passing |
| E-62 | **Redis down** | 4, 8 | Sign-in falls back to database-based limits; scheduled work refuses to start; health shows it | `test_redis_down_behaviour_still_signs_in_and_still_locks` (sign-in); scheduled work in Phase 8 | passing: sign-in `test_redis_down_behaviour_still_signs_in_and_still_locks`; scheduled run `test_without_redis_nothing_runs` |
| E-63 | **Cron in UTC** (07:00 IST = 01:30 UTC; morning run 00:00 UTC) | 8 | Times shown in IST; push after 07:00 IST; no run on the wrong day near midnight | `test_the_brief_day_is_the_day_in_india`, `test_the_next_run_follows_the_schedule`, `test_the_brief_push_waits_until_seven` | passing |
| E-64 | **Hosting time limit hit mid-request** | 4, 10 | Request ends cleanly; slow work already a job; no half-written data | `test_agent_resumes_after_restart`, `test_a_pack_waits_for_the_ai_and_resumes_where_it_stopped` | passing |
| E-65 | **Push subscription expired** | 8 | Marked expired and pruned; no repeated failures | `test_a_device_that_is_gone_is_forgotten` | passing |
| E-66 | **Free database paused after inactivity** | 15 | Hourly run keeps it active; health alert and runbook step if paused | `test_health_says_whether_the_runs_still_happen`; `docs/runbook/incidents.md` (drill on the real host still to do) | passing (code); host untried |
| E-67 | **Webhook replay with a changed body** | 12 | Signature fails; same id with the same body is a no-op | `test_bad_requests_are_refused` (signature), `test_a_rejection_closes_the_card_once_and_can_be_undone` (repeat) | passing |
| E-68 | **SSRF hostile URL table** | 6, 14 | All refused (private, loopback, metadata, rebinding, redirects, huge) | `test_fetcher_ssrf_and_limits_table` (shared with E-18) | passing (Phase 6) |
| E-69 | **Groq daily token budget crossed mid-run** (D-033) | 5, 7 | Gateway moves down the chain or queues; scores marked pending; no 429 storms | `test_gateway_token_budget_pacing`, `test_the_daily_allowance_moves_work_to_the_next_model` | passing |
| E-70 | **Cross-user access on every endpoint and table** | 4 onward | Always `not_found`; row-level security returns no rows with the wrong user | `test_rls_wrong_user_sees_nothing`, `test_another_person_sees_none_of_it`, `test_a_job_added_by_hand_is_seen_only_by_its_owner` | passing up to Phase 6; repeat each phase |
| E-71 | **Docker or the containers not running** | 2 | README and `check-config` say how to start them; non-zero exit; no crash | `test_check_config_explains_unreachable_services`; checked by stopping the containers | passing |
| E-72 | **Port 5432, 6379, 8000 or 3000 already in use** | 2 | Documented fix: another port in `.env` | README Troubleshooting; compose renders the override (manual check, not an automated test) | checked by hand |
| E-73 | **Missing or invalid environment variable** | 2 | One readable error naming the variable, never its value | `test_config_missing_variables_are_all_named`, `test_config_invalid_value_names_variable_without_showing_it` | passing |
| E-74 | **Database or Redis not ready when the API starts** | 2 | API starts; `/api/health/ready` returns 503 naming the part; recovers by itself | `test_ready_reports_503_and_which_parts_failed`; checked by stopping and restarting containers | passing |
| E-75 | **Windows line endings, paths and event loop** | 2 | LF enforced by `.gitattributes`; commands work in PowerShell; psycopg gets the Selector loop | integration tests run on Windows; fresh-copy run | passing |
| E-76 | **A 60-character heading with no spaces** | 3 | Wraps; no sideways scrolling at 320 px | `@E-76 a 60-character heading wraps` | passing |
| E-77 | **First visit on a dark system** | 3 | Dark from the first paint; the owner's choice is kept | `@E-77 follows a dark system on the first visit` | passing |
| E-78 | **Unknown address** | 3 | A 404 page in the same style with a way back | `@E-78 an unknown address shows the 404 page` | passing |
| E-79 | **Development showroom in production** | 3 | `/design` does not exist | `@E-79 the showroom does not exist` | passing |
| E-80 | **Password with spaces or other alphabets; email with capitals** | 4 | Works; the same password typed differently matches; capitals ignored | `test_spaces_unicode_and_composed_characters_work`, `test_email_capitals_do_not_matter` | passing |
| E-81 | **Very long sign-in input** | 4 | Refused before any hashing | `test_bad_input_is_refused_before_any_work_and_not_echoed` | passing |
| E-82 | **Clocks of server and browser differ** | 4 | 30 seconds allowed | `test_a_small_clock_difference_is_allowed` | passing |
| E-83 | **A link that tries to send the owner elsewhere after sign-in** | 4 | Today opens instead | `safeNext.test.ts`, `auth.spec.ts` | passing |
| E-84 | An empty file, or another kind of file named `.pdf` | 5 | Refused with the reason; the bytes are deleted | `test_a_refused_file_is_deleted_and_marked`, `profile.spec.ts` | passing |
| E-85 | The same resume uploaded twice | 5 | Noticed; the saved copy is used | `test_the_same_file_twice_is_noticed`, `profile.spec.ts` | passing |
| E-86 | A very long resume, or one not in English | 5 | Cut or read, with a warning | `test_a_very_long_resume_is_cut_with_a_warning`, `test_a_resume_in_another_script_is_flagged_not_refused` | passing |
| E-87 | AI states a fact the resume does not | 5 | Left out; the owner is told how many | `test_invented_facts_are_dropped`, `profile.spec.ts` | passing |
| E-88 | Facts edited after approval | 5 | A new version; undo restores the previous one | `test_editing_after_approval_makes_a_version_that_can_be_undone` | passing |
| E-89 | Reading cut off, or never started, because the API restarted | 5 | Shown as interrupted; can be started again | `test_a_job_cut_off_by_a_restart_can_be_started_again`, `test_a_job_that_never_started_can_be_started_again` | passing |
| E-90 | A suggestion already decided in another tab | 5 | The stored profile is shown | `ResumeSetup.test.tsx` | passing |
| E-91 | Preferences changed elsewhere before saving | 5 | Conflict; the stored values are shown | `test_an_old_version_is_a_conflict`, `preferences.test.tsx` | passing |
| E-92 | No AI key, or Zero Data Retention not confirmed | 5 | Nothing is sent; the screen says why | `test_nothing_is_sent_before_zero_data_retention_is_confirmed`, `test_reading_is_refused_until_ai_is_ready`, `ResumeSetup.test.tsx` | passing |
| E-93 | **A closed job is listed again** | 6 | Reopened, history kept | `test_a_job_listed_again_is_reopened` | passing |
| E-94 | **A board cannot be read** | 6 | Nothing is closed because of it | `test_a_failed_check_closes_nothing` | passing |
| E-95 | **A job added by hand during a fetch** | 6 | Never changed by a board; still checked again for age and new rules | `test_a_job_added_by_hand_is_never_touched`, `test_jobs_added_by_hand_are_checked_again` | passing |
| E-96 | **Harmless sentences about deposits, bonds or WhatsApp** | 6 | Not flagged | `test_ordinary_sentences_about_money_are_not_flagged`, `test_work_about_messaging_apps_is_not_flagged` | passing |
| E-97 | **The AI allowance runs out during the check** | 6 | Jobs are still saved; the rest wait | `test_when_the_ai_limit_is_used_up_the_rest_wait` | passing |
| E-98 | **A post open for months** | 6 | Says how long; stays High trust | `test_a_long_open_post_is_still_high_trust` | passing |
| E-99 | **A company post that also mentions WhatsApp** | 6 | Warned, not hidden | `test_a_company_post_that_mentions_whatsapp_is_warned_not_hidden` | passing |
| E-100 | **Repeated adding or retrying** | 6 | Refused for a minute | `test_adding_companies_is_limited`, `test_sources_report_their_health_and_can_be_retried` | passing |
| E-101 | **A job address that is wrong or gone** | 6 | "This job is not here" | `jobs.test.tsx`: never asks the API about an address that cannot be a job | passing |
| E-102 | **A company name that is wrong, empty or already listed** | 6 | Can be corrected first; needs a letter or number; a listed job board keeps its name and the screen says so | `test_the_name_chosen_for_a_new_company_is_kept`, `test_a_job_board_already_listed_keeps_its_name`, `test_a_company_name_needs_a_letter_or_a_number`; `jobs.test.tsx`: saves the name as it was corrected, asks for a name before adding, does not offer to rename | passing |
| E-103 | **No approved profile** | 7 | Nothing is scored; the screen says why | `test_nothing_is_scored_without_an_approved_profile` | passing |
| E-104 | **AI limits or unusable answers** | 7 | Score stays pending and finishes on a later run | `test_limits_leave_jobs_pending_for_the_next_run`, `test_an_unusable_answer_leaves_only_that_job_waiting` | passing |
| E-105 | **A very short post** | 7 | Marked unsure | `test_a_very_short_post_is_unsure` | passing |
| E-106 | **A great job outside the rules** | 7 | Shown under "Outside your rules" | `test_a_great_job_outside_the_rules_is_shown` | passing |
| E-107 | **The profile changes** | 7 | Old score shown and marked until scored again | `test_a_new_profile_scores_again_and_keeps_the_old_score_until_then` | passing |
| E-108 | **The local model cannot load** | 7 | Fetching works; search uses words only; loading is retried later | `test_the_command_goes_on_without_the_local_model`, `test_without_the_model_words_still_work` | passing |
| E-109 | **A job post that gives orders to the AI** | 7 | Fenced as data; quotes still checked | `test_instructions_in_a_posting_are_only_data` | passing |

## 10. Threat tests (from `docs/SECURITY.md`)

| Threat id | Test file (planned) | Phase |
|---|---|---|
| T-AUTH-1 to T-AUTH-7 | `api/tests/security/test_auth_*.py` | 4 |
| T-IDOR-1 to T-IDOR-4 | `api/tests/security/test_cross_user.py`, `test_ask_data_role.py` | 4, 11 |
| T-XSS-1, T-INJ-1 to T-INJ-3 | `api/tests/security/test_output_and_input.py`; `web` component tests | 3, 4, 6, 10 |
| T-FILE-1 to T-FILE-4 | `api/tests/integration/test_files.py`, `api/tests/unit/test_resume_text.py` | 5, 14 |
| T-LLM-1 to T-LLM-8 | `api/tests/integration/test_gateway.py`, `api/tests/unit/test_privacy.py` (Phase 5); evaluation sets later | 5, 7, 10, 11 |
| T-HOOK-1 to T-HOOK-4, T-MCP-1 to T-MCP-3 | `api/tests/integration/test_gmail.py`, `test_connections.py` | 11, 12 |
| T-OAUTH-1, T-OAUTH-2, T-PUSH-1, T-SRC-1 | `api/tests/integration/test_calendar.py`, `test_alerts` and source tests | 6, 8, 12 |
| T-OPS-1 to T-OPS-9 | CI jobs and `api/tests/security/test_logging.py` | 2 onward |

## 11. Register check (Phase 1 documentation check)

| Check | Result |
|---|---|
| The register contains every edge case named in `docs/prompts/PHASE-01-architecture.md` section 10 | Yes: login lockout E-26, expired token mid-use E-56, two tabs E-23, reused refresh token E-24, scanned or protected PDF E-57, file over 5 MB E-58, source timeout/429 E-20, wrong board token E-59, same job on several sites E-10, reposts E-12, closed jobs E-13, salary formats E-14, missing posted date E-60, city aliases E-15, prompt injection E-17, all AI providers limited E-06, malformed AI output E-08, quote not found E-09, no approved profile E-02, `[N]` placeholders and LaTeX characters E-52, two tabs editing one card E-27, double clicks E-34 and E-45, undo after later changes E-28, agent tool loops E-61, Redis down E-62, overlapping runs E-21, cron in UTC E-63, hosting time limits E-64, free database pausing E-66 and E-21, push subscription expired E-65, webhook replay E-31 and E-67 |
| Every PRD Appendix A row (E-01 to E-55) is present | Yes |
| Every row has a phase, expected behaviour and planned test | Yes |
