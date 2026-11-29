# API documentation

Status: **Phase 1 design, 27 Nov 2026.** The API is a FastAPI program (`api/`) that the web app calls through the Next.js proxy (`/api/*`).
Inputs: `docs/PRD.md` (FR-001 to FR-220), `docs/DATABASE_SCHEMA.md`, `docs/ARCHITECTURE.md`, `docs/SECURITY.md`, decisions D-025 to D-040.
FastAPI also publishes a live, machine-written description at `/api/docs` in development (switched off in production). This document is the **design contract**: Phase 4 onwards
builds to it, and the contract tests (`api/tests/contract/`) check the real API against it.

**What an API is, in one paragraph.** An API is a menu of requests one program can make to another. The web app does not touch the database; it asks the API "give me today's brief"
or "move this card to Interview", and the API checks who is asking, applies the rules, talks to the database and answers in a fixed shape.

## 1. Overview

- Base path `/api`. The MCP server is the single exception: `/mcp`.
- JSON in, JSON out (`Content-Type: application/json`). Uploads do not pass through the API; they go to storage with a signed URL (D-029).
- Every endpoint belongs to one **module**; modules match the domain packages in `docs/ARCHITECTURE.md` section 3.
- Slow work returns **202 Accepted** with a `run_id`; the browser reads progress from `GET /api/agent-runs/{id}` (short polling) (D-038).

## 2. Conventions

| Topic | Rule |
|---|---|
| Authentication | `Authorization: Bearer <access token>` (15 minutes). The refresh cookie is sent only to `/api/auth/*` (D-032). |
| Request ids | Every response carries `X-Request-Id`; it appears in logs (without personal data). |
| Naming | Plural nouns, lower-case with hyphens in paths, `snake_case` in JSON. IDs are UUID strings. |
| Time | ISO 8601 in UTC (`2026-11-27T01:30:00Z`). Round times also carry a `tz` field (IANA name). Screens convert to IST. |
| Money | Integer rupees per year (`fixed_inr`). Original wording is kept in `*_text` fields. |
| Pagination | Cursor based: `?limit=` (default 25, max 100) and `?cursor=`. Reply: `{items: [...], next_cursor: "..." \| null}`. |
| Idempotency | Create endpoints marked "Idempotency-Key" accept the `Idempotency-Key` header. The same key and body within 24 hours returns the first answer; the same key with a different body returns `idempotency_conflict` 409 (FR-218). |
| Concurrency | Updatable records carry `version`. Send it in the body or as `If-Match: "<version>"`. A mismatch returns `conflict` 409 with the current record (E-27). |
| Undo | Changes that the owner may reverse return an `event_id`; `POST /api/events/{id}/undo` reverses it or explains what blocks it. |
| Rate limits | Over the limit returns `rate_limited` 429 with `Retry-After`, `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset`. |
| Validation | Pydantic models reject unknown fields and wrong types with `validation_error` 422 and a `fields` list. |
| Content | Text from outside (jobs, emails, AI) is returned as plain text. Clients never render it as HTML (NFR-SEC-04). |
| Versioning | There is no `/v1` prefix while the only client is our own web app. A breaking change ships web and API together. |
| Caching | `Cache-Control: no-store` on every authenticated response. |
| CORS | Not enabled; the browser talks to the same origin through the proxy. |
| Large lists inside a record | Embedded lists are capped (for example 50 notes) with a link to the paged endpoint. |

## 3. Errors

One shape for every error (NFR-SEC-01):

```json
{ "detail": { "code": "invalid_move", "message": "A card can only move forward, one stage at a time. Move it to Applied first.", "fields": [] } }
```

`message` is written for a beginner and says what to do next. `fields` is present for 422 errors (`[{ "field": "min_salary", "message": "Enter a number of lakhs, for example 14." }]`).

| HTTP | Meaning | Typical codes |
|---|---|---|
| 400 | The request cannot be understood | `invalid_state` (OAuth), `scope_denied` |
| 401 | Not signed in, or a bad token or signature | `unauthorized`, `token_expired` (refresh and retry), `invalid_credentials`, `invalid_refresh`, `session_reused`, `invalid_recovery`, `invalid_signature`, `stale_timestamp` |
| 403 | Signed in but not allowed | `csrf_missing`, `forbidden_scope` |
| 404 | Not found **or belongs to someone else** (never reveals which) | `not_found` |
| 409 | The request conflicts with the current state | `conflict`, `invalid_move`, `undo_blocked`, `already_undone`, `stale_proposal`, `duplicate_found`, `already_watching`, `profile_not_approved`, `risky_job`, `blocked_placeholders`, `claims_unchecked`, `idempotency_conflict`, `file_not_ready` |
| 413 / 415 | Too large / wrong type | `file_too_large`, `too_large`, `unsupported_type` |
| 422 | Input failed validation | `validation_error`, `weak_password`, `invalid_url`, `blocked_url`, `login_site`, `feed_unreadable`, `bad_csv`, `not_pdf`, `no_text`, `protected_pdf`, `too_many_pages`, `confirm_required` |
| 429 | Rate limited | `rate_limited`, `account_locked` |
| 502 / 503 | A dependency failed | `fetch_failed`, `ai_unavailable` (the work is queued as "Drafts pending", FR-139) |
| 202 | Accepted, still working | body `{run_id}` or `{status: "brief_pending"}` |

## 4. Security rules that apply to every endpoint

1. **No endpoint lacks an auth rule.** Each row in the catalogue names one: public, user, refresh, webhook or mcp. The only public endpoints are the health routes (`/health`, `/api/health`, `/api/health/ready`, `/api/health/schedule`), `POST /api/auth/login` and `POST /api/auth/recover`.
2. **User scope.** `user_id` is taken from the token, never from the request. The repository filters by it, and PostgreSQL row-level security enforces it again (D-039). Asking for another user's record returns `not_found`.
3. **Input.** Server-side validation of every field (length, range, allowed values). Strings are trimmed; HTML is never accepted or returned as HTML.
4. **Outgoing fetches** (`/api/jobs/from-link`, the company finder, research) follow the SSRF rules in `docs/SECURITY.md` section 6.
5. **Webhook** (`/api/webhooks/gmail`): HMAC-SHA256 over timestamp and body with the founder's key, 5-minute window, size limit, rate limit, idempotent by message id (D-035).
6. **MCP** (`/mcp`): bearer token starting `nxr_live_`, scopes per tool, rate limited, every call logged without payload text (D-035).
7. **Logs** never contain passwords, tokens, resume text, email text, phone numbers or request bodies of sensitive endpoints.
8. **Sign-in** is rate limited per account and per IP: 5 failures in 15 minutes lock for 15 minutes, with the same message for every failure (D-032).
9. **AI** is called only by services through the gateway; no endpoint passes raw user text to a model without redaction (D-025).
10. **Undo and history.** Every change an agent or a rule makes is a proposal or an event row with before and after values (`docs/ARCHITECTURE.md` section 12.2).

## 4a. Long-running work and progress

```
POST /api/studio/packs        -> 202 {"run_id": "…"}
GET  /api/agent-runs/{run_id} -> {"status": "running", "steps": [{"name": "Researched company", "ok": true}], "waiting_for": null}
GET  /api/agent-runs/{run_id} -> {"status": "waiting_approval", "waiting_for": "proposal", "proposal_id": "…"}
POST /api/proposals/{id}/approve
```

`status` is one of `queued`, `running`, `waiting_approval`, `done`, `failed`, `cancelled`. Steps carry names and results only, never personal text. For chat and long runs the browser may use
Server-Sent Events where the host allows it; polling every 1 to 2 seconds is the supported default.

## 4b. Sign-in examples (built in Phase 4)

Sign in. The refresh token arrives only as a cookie (`__Secure-nr_refresh`; `HttpOnly; Secure; SameSite=Strict; Path=/api/auth; Max-Age=604800`).

```
POST /api/auth/login
{"email": "you@example.com", "password": "…"}

200 {"access_token": "<JWT>", "expires_in": 900,
     "user": {"id": "…", "email": "you@example.com", "display_name": null, "version": 1}}
```

Wrong details, and the fifth wrong attempt:

```
401 {"detail": {"code": "invalid_credentials", "message": "That email or password is not right."}}

429 Retry-After: 900
{"detail": {"code": "account_locked", "message": "Too many wrong attempts. Try again in 15 minutes.",
            "retry_after_seconds": 900}}
```

Renew the access token (the browser sends the cookie by itself):

```
POST /api/auth/refresh
X-NxtRole-CSRF: 1

200 {"access_token": "<JWT>", "expires_in": 900}
```

Change the name, then undo it:

```
PATCH /api/account/profile        Authorization: Bearer <JWT>
{"display_name": "Asha", "version": 1}

200 {"user": {…, "display_name": "Asha", "version": 2}, "event_id": "<event>"}

POST /api/events/<event>/undo
200 {"event_id": "<the reversing event>"}

409 {"detail": {"code": "undo_blocked", "message": "It was changed again after this, …",
                "blocked_by": ["display_name"]}}
```

Every request body is limited to 1 MB (`too_large` 413). There is no address that creates an account or a proposal.

## 5. Endpoint catalogue

Auth levels: **public** (no sign-in; rate limited where noted), **user** (`Authorization: Bearer` access token), **refresh** (httpOnly cookie plus the `X-NxtRole-CSRF` header), **webhook** (HMAC signature and timestamp), **mcp** (MCP token with a scope). Every **user** endpoint is also bound by row-level security (D-039).
The "Tables" column is the set the endpoint reads or writes; every one exists in `docs/DATABASE_SCHEMA.md` (checked).

### Health (Phase 4)

Used by the scheduler, the hosting platform and the owner.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| HEALTH-1 | `GET /health` and `GET /api/health` | public | none | `{status: "ok"}`; touches no service | - | none | Phase 2 (built) |
| HEALTH-3 | `GET /api/health/ready` | public | none | `{database: "ok", redis: "ok"}` | `not_ready` 503 with `checks` naming the failed part | none | Phase 2 (built) |
| HEALTH-2 | `GET /api/health/details` | user | none | Not built: the Agent log and Settings show runs and AI use | - | - | not built |
| HEALTH-4 | `GET /api/health/schedule` | public | none | `{status: "ok" or "never", last_run}`: a status and a time only | `schedule_late` 503 when no scheduled run finished for 11 hours; `not_ready` 503 | agent_runs (through `last_scheduled_run()`) | Phase 15 (built) |

### Auth (Phase 4)

No sign-up route exists (D-027). Login answers are identical for every kind of failure.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| AUTH-1 | `POST /api/auth/login` | public (rate limited) | `{email, password}` | `{access_token, expires_in, user}` + refresh cookie | `invalid_credentials` 401, `rate_limited` 429, `account_locked` 429, `validation_error` 422 | users, refresh_tokens | Phase 4 (built) |
| AUTH-2 | `POST /api/auth/refresh` | refresh (cookie + `X-NxtRole-CSRF`) | none | `{access_token, expires_in}` + new cookie (no new cookie within 10 seconds of the last use) | `invalid_refresh` 401, `session_reused` 401, `csrf_missing` 403 | refresh_tokens | Phase 4 (built) |
| AUTH-3 | `POST /api/auth/logout` | refresh | none | 204; cookie cleared; this sign-in ended | `invalid_refresh` 401, `csrf_missing` 403 | refresh_tokens | Phase 4 (built) |
| AUTH-4 | `POST /api/auth/recover` | public (rate limited) | `{email, recovery_code, new_password}` | `{recovery_code}` (the next one, shown once); every device signed out | `invalid_recovery` 401 (same for every wrong input), `rate_limited` 429, `account_locked` 429, `weak_password` 422 | users, refresh_tokens | Phase 4 (built) |
| AUTH-5 | `POST /api/auth/logout-all` | user | none | 204; every device signed out, this one included | `unauthorized` 401 | refresh_tokens | Phase 4 (built) |

### Account and settings (Phase 4 (settings grow in later phases))

Everything under Settings > Accounts, Notifications and Privacy.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| ACCT-1 | `GET /api/me` | user | none | `{id, email, display_name, version}` (settings summary and onboarding state join in Phase 5) | `unauthorized` 401, `token_expired` 401 | users | Phase 4 (built) |
| ACCT-2 | `GET /api/me/counts` | user | none | Badge counts for navigation (Today, Jobs, Follow-ups, Prepare, Studio, Network) | `unauthorized` | briefs, follow_ups, documents, rounds, contacts, user_job_states | Phase 8 |
| ACCT-3 | `POST /api/account/password` | user (rate limited) | `{current_password, new_password}` | 204; other devices signed out | `invalid_credentials` 401, `weak_password` 422, `rate_limited` 429 | users, refresh_tokens | Phase 4 (built) |
| ACCT-4 | `GET /api/account/sessions` | user | none | `{items: [{family_id, signed_in_at, last_used_at, user_agent, ip_hint, current}]}` | `unauthorized` 401 | refresh_tokens | Phase 4 (built) |
| ACCT-5 | `DELETE /api/account/sessions/{family_id}` | user | none | 204 | `not_found` 404 | refresh_tokens | Phase 4 (built) |
| ACCT-6 | `DELETE /api/account/sessions` | user | none | 204 (all other devices) | `unauthorized` 401 | refresh_tokens | Phase 4 (built) |
| ACCT-14 | `PATCH /api/account/profile` | user | `{display_name, version}` (name 1 to 80 characters, or null) | `{user, event_id}`; `event_id` is null when nothing changed | `conflict` 409, `validation_error` 422 | users, events | Phase 4 (built) |
| ACCT-7 | `POST /api/account/export` | user | none | The zip file itself (`application/zip`); 5 an hour (D-068) | `rate_limited` 429, `export_too_large` 413 | every table with the user's id | Phase 14 (built) |
| ACCT-8 | (not built) | - | - | The export is downloaded at once, so there is nothing to poll (D-068) | - | - | - |
| ACCT-9 | `POST /api/account/delete` | user (re-enter password) | `{password, confirm: "DELETE"}` | `204`; the account and everything in it is removed at once; the cookie is cleared | `invalid_credentials` 401, `validation_error` 422, `rate_limited` 429 (5 a minute) | users and everything linked | Phase 14 (built) |
| ACCT-10 | `GET /api/settings` | user | none | Settings: brief time, quiet hours, alert score and cap, agent switches, safety rules, template, top-N | - | user_settings | With the first setting (Phase 5 or 8, D-050) |
| ACCT-11 | `PATCH /api/settings` | user | `{fields…}` + `If-Match` version | Updated settings | `validation_error` 422, `conflict` 409 | user_settings | With the first setting (Phase 5 or 8, D-050) |
| ACCT-12 | `GET /api/settings/ai` | user | none | `{status, provider, models:[{role,name}], requests_per_day, tokens_per_day, usage:[last 7 days per model]}`. `status`: `normal`, `using_backup`, `limits_used`, `not_set_up`, `privacy_not_confirmed`. Its screen comes in Phase 8 | `unauthorized` 401 | ai_usage | Phase 5 (built) |
| ACCT-13 | `GET /api/settings/privacy` | user | none | `{identity_hidden: true, zero_data_retention_confirmed_on: date or null, status}`. Retention list and export arrive in Phase 14 | `unauthorized` 401 | none | Phase 5 (built) |

### Files (Phase 5, built)

A file is uploaded in three steps (D-029): ask for an address, send the bytes to it, then have it checked. In local development the address is on the API itself and carries a **pass**: a signed token for that one file, valid 10 minutes, usable once. It is the one address besides sign-in that needs no access token.

In production (`STORAGE_BACKEND=supabase`) `upload_url` is a one-time address in the private Supabase bucket: the browser sends the file there directly (FILES-5 is not used), and `complete` checks it, including the 5 MB limit. The account export is sent as a stream, because the host limits an answer sent in one piece to 4.5 MB.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| FILES-1 | `POST /api/files/uploads` | user | `{filename, content_type, size}`; PDF or DOCX up to 5 MB | 201 `{file_id, upload_url, expires_at}` | `file_too_large` 413, `unsupported_type` 415 | files | Phase 5 (built) |
| FILES-5 | `PUT /api/files/{id}/content?token=` | the pass | The file's bytes | 204 | `upload_expired` 403, `already_uploaded` 409, `file_too_large` 413 | files | Phase 5 (built) |
| FILES-2 | `POST /api/files/{id}/complete` | user | none | `{file, detected:{name, emails, phones, links, addresses}, warnings:["truncated","not_english"], duplicate}`. A refused file is deleted and marked rejected. The same file twice returns the saved one with `duplicate: true` | `empty_file`, `protected_pdf`, `protected_file`, `too_many_pages`, `no_text`, `unreadable` 422; `unsupported_type` 415; `file_too_large` 413; `file_not_ready` 409; `not_found` 404 | files | Phase 5 (built) |
| FILES-6 | `GET /api/files/{id}` | user | none | `{id, name, content_type, size_bytes, status, truncated, hidden_identity}` | `not_found` 404 | files | Phase 5 (built) |
| FILES-3 | `GET /api/files/{id}/download` | user | none | `{url, expires_at}` (signed, 5 minutes) | `not_found` 404 | files | Phase 14 (not built) |
| FILES-4 | `DELETE /api/files/{id}` | user | none | 204; the stored file, its text and its hidden list are removed | `not_found` 404 | files | Phase 5 (built; no screen yet) |

### Profile and preferences (Phase 5, built)

Facts are suggested by AI and used only after the owner approves them. A suggestion is a **proposal** of the Phase 4 engine (D-053): approve or reject it with `POST /api/proposals/{id}/approve` (optionally with `{edited_payload: {facts, source_file_id}}`) or `/reject`, and undo with `POST /api/events/{id}/undo`.

A fact is `{fact_id, kind, value, company, dates, quote, source}`. `kind`: experience_years, role, achievement, skill, project, education, certification, location, notice_period. `source`: `resume` (has a quote) or `you`.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| PROF-1 | `POST /api/profile/parse` | user | `{file_id, hide:{name, emails, phones, links, addresses, other}}` | 202 `{job_id, file_id, state, problem, code}`. A second request while one runs returns the same job | `ai_not_set_up` 503, `privacy_not_confirmed` 409, `file_not_ready` 409, `not_found` 404 | files, background_jobs | Phase 5 (built) |
| PROF-12 | `POST /api/profile/parse/{job_id}/retry` | user | none | 202, the job | as PROF-1 | background_jobs | Phase 5 (built) |
| PROF-2 | `GET /api/profile` | user | none | `{version, approved, summary:{experience_years, latest_role, skills}, suggestion:{proposal_id, facts, source_file_id, dropped, created_at}, reading:{job_id, file_id, state, problem, code}}`; each part may be null | - | profile_versions, proposals, background_jobs | Phase 5 (built) |
| PROF-3 | `PUT /api/profile` | user | `{facts, source_file_id, version}` (the owner's edit) | `{profile, event_id}`; a new version | `conflict` 409, `validation_error` 422 | profile_versions, events | Phase 5 (built) |
| PROF-4 | `POST /api/proposals/{id}/approve` | user | `{edited_payload?}` | `{proposal, event_id}`; a new approved version | `conflict` 409, `stale_proposal` 409 | proposals, profile_versions, events | Phase 5 (built) |
| PROF-5 | `GET /api/profile/versions` | user | none | `{items}` newest first | - | profile_versions | Phase 5 (built; no screen yet) |
| PROF-6 | `POST /api/profile/versions/{id}/restore` | user | none | `{profile, event_id}`; an old version used again as a new one | `not_found` 404 | profile_versions, events | Phase 5 (built; no screen yet) |
| PROF-7 | `GET /api/preferences` | user | none | `{titles, places, experience_min, experience_max, notice_days, expected_ctc_lpa, min_salary_lpa, work_modes, avoid_company_types, version, onboarding_step}`. Pay is in lakhs a year, written as text; stored as rupees | - | search_preferences, rules | Phase 5 (built) |
| PROF-8 | `PUT /api/preferences` | user | All value fields and `version` | `{preferences, event_id}`; undo restores preferences and rules together | `conflict` 409, `validation_error` 422 | search_preferences, rules, events | Phase 5 (built) |
| PROF-13 | `PUT /api/preferences/setup-step` | user | `{step: 1..5}` | 204 (how far setup got; no history) | `validation_error` 422 | search_preferences | Phase 5 (built) |
| PROF-9 | `GET /api/saved-answers` | user | none | List of saved answers | - | saved_answers | Not built (KI-021) |
| PROF-10 | `PUT /api/saved-answers/{key}` | user | `{value}` | Saved answer | `validation_error` 422 | saved_answers | Not built (KI-021) |
| PROF-11 | `POST /api/onboarding/finish` | user | none | Onboarding marked done; first brief time stated | `profile_not_approved` 409, `no_titles` 422, `no_places` 422 | search_preferences, profile_versions | Not built: needs steps 3 to 5 (KI-022) |

### Sources and watched companies (Phase 6, built)

Sources are configuration rows; the owner sees health, not secrets.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| SRC-1 | `GET /api/sources` | user | none | `{items: [{id, kind, name, status, last_run_at, last_ok_at, problem, next_retry_at}]}` | - | sources | Phase 6 (built) |
| SRC-2 | `POST /api/sources/{id}/retry` | user (once a minute per source) | none | 204; the source's watched boards are read after the answer | `not_found` 404, `rate_limited` 429 | sources, jobs | Phase 6 (built) |
| SRC-3 | `GET /api/company-watches` | user | none | `{items: [Watch]}`; a Watch is `{id, company_id, name, careers_url, feed_kind, alerts_on, paused, last_checked_at, problem, open_jobs, new_today}` | - | company_watches, companies, jobs | Phase 6 (built) |
| SRC-4 | `POST /api/company-watches/find` | user (10 a minute) | `{name_or_url}` | 200 `{name, name_fixed, careers_url, steps: [words], feed: {kind, token, open_jobs, shown_jobs, sample_titles} or null}`. Saves nothing; at most 6 tries; code only (D-056). `name_fixed` true: the board is already listed under `name`, which adding keeps (D-059) | `invalid_url`, `blocked_url`, `login_site` 422; `rate_limited` 429 | none | Phase 6 (built) |
| SRC-5 | `POST /api/company-watches` | user (10 a minute) | `{name, feed_kind?, feed_token?, careers_url?}`; `name` is 2 to 120 characters with a letter or number; the feed is read again to check it. A company already listed keeps its name | 201 `{watch, event_id}`; its jobs are read after the answer | `already_watching` 409, `feed_unreadable` 422, `validation_error` 422, `rate_limited` 429 | companies, company_watches, events | Phase 6 (built) |
| SRC-6 | `PATCH /api/company-watches/{id}` | user | `{alerts_on?, paused?}` | `{watch, event_id}` | `not_found` 404 | company_watches, events | Phase 6 (built) |
| SRC-7 | `DELETE /api/company-watches/{id}` | user | none | 200 `{watch: null, event_id}` (can be undone; the jobs stay) | `not_found` 404 | company_watches, events | Phase 6 (built) |

**Source notes (read 28 Nov 2026).** All three are public job-board endpoints that need no key. No published rate limit for reading; Greenhouse says requests "may be rate limited".
NxtRole makes at most one request a second to each host, waits out a short `Retry-After`, tries three times and names itself `NxtRole/0.1 (personal job search assistant)`.

| Source | Endpoint | Note |
|---|---|---|
| Greenhouse | `GET boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` | `content` arrives HTML-escaped |
| Lever | `GET api.lever.co/v0/postings/{site}?mode=json` (EU: `api.eu.lever.co`) | Board names starting `eu:` use the EU host |
| Ashby | `GET api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true` | Jobs with `isListed: false` are skipped |

Adzuna is not used and Arbeitnow is left out (D-056).

### Jobs and trust (Phases 6 and 7)

Lists are cursor-paginated: `?cursor=&limit=` returns `{items, next_cursor}`.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| JOBS-1 | `GET /api/jobs` | user | `segment` (`all`, `saved`), `sort` (`match`, `newest`, `salary`), `posted_within` (1, 3, 7, 30), `min_score` (80, 90), `remote`, `company_id`, `limit`, `cursor` | `{items, outside_rules, next_cursor, counts: {all, saved, companies}, hidden: {older, set_aside, by_safety, by_rules}}`; each job has `score`, `unsure`, `score_pending`. `outside_rules` (first page of `all`): up to 3 jobs a rule hides that scored 85 or more | `validation_error` 422 | jobs, trust_checks, job_scores, rules, user_job_states, user_settings, company_watches, companies | Phases 6, 7 (built) |
| JOBS-2 | `GET /api/jobs/{id}` | user | none | The list fields plus `{description, apply_url, notice_requirement, days_open, signals, checked_at, sightings, state, company_info, similar, fit, label, hidden_by_rules}`. `fit.status`: `scored`, `pending`, `not_scored`, `no_profile`, `risky`. Text only | `not_found` 404 | jobs, job_sightings, trust_checks, job_scores, eval_labels, rules, companies, company_watches | Phases 6, 7 (built) |
| JOBS-3 | `GET /api/jobs/{id}/people` | user | none | Contacts at the company (names, titles; no emails exist) | `not_found` 404 | contacts, jobs | Phase 11 |
| JOBS-4 | `POST /api/jobs` | user | `{title, company, location?, pay?, experience?, description?, link? (https), add_anyway?}` | 201 `{job_id}`; trust-checked at once; seen only by its owner. The application status arrives in Phase 9 | `validation_error` 422; `duplicate_found` 409 with `job_id` | jobs, companies, job_sightings, trust_checks, job_contact_keys | Phase 6 (built) |
| JOBS-5 | `POST /api/jobs/from-link` | user (10 a minute) | `{url}` | `{fields: {title, company, location, pay, experience, description}, filled_from}`. Saves nothing | `invalid_url`, `blocked_url`, `login_site` 422; `fetch_failed` 502; `rate_limited` 429 | none | Phase 6 (built) |
| JOBS-6 | `PUT /api/jobs/{id}/state` | user | `{saved?, skipped?, skip_reason?, hidden?}`; skipping needs a reason | `{state, event_id}` | `not_found` 404, `validation_error` 422 | user_job_states, events | Phase 6 (built) |
| JOBS-7 | `POST /api/jobs/{id}/hide-similar` | user | none | `{hidden_count, event_ids}` (this job and posts sharing a contact; undo each event) | `not_found` 404 | user_job_states, job_contact_keys, events | Phase 6 (built) |
| JOBS-8 | `POST /api/jobs/{id}/keep` | user | none | `{state, event_id}`; safety rules no longer hide it | `not_found` 404 | user_job_states, events | Phase 6 (built) |
| JOBS-9 | `PUT /api/jobs/{id}/label` | user | `{label: good \| not_for_me \| null}` | `{label, event_id}` (can be undone) | `not_found` 404, `validation_error` 422 | eval_labels, events | Phase 7 (built) |
| JOBS-10 | `POST /api/jobs/{id}/trust-report` | user | `{rule, note?}` | 204 | `not_found` 404, `validation_error` 422 (that rule did not run) | trust_reports | Phase 6 (built) |
| JOBS-11 | `GET /api/search` | user (60 a minute) | `q` (2 to 100 characters) | `{jobs: [{id, title, company, city, remote_type, salary_text, trust, score}], by_meaning}`; at most 20; words and meaning together; jobs a rule hides are included. `by_meaning` false when the local model cannot be used. Companies, notes and questions join in Phase 11 | `validation_error` 422, `rate_limited` 429 | jobs, trust_checks, job_scores, user_job_states, user_settings | Phase 7 (built), 11 |
| JOBS-12 | `GET /api/jobs/{id}/score` | user | none | The `fit` object of JOBS-2 | `not_found` 404 | job_scores | Phase 7 (built) |
| SAFE-1 | `GET /api/settings/safety` | user | none | `{rules: [{rule, label, action}], version, hidden: [{job_id, title, company, why}]}` (at most 20 hidden) | - | user_settings, jobs, trust_checks | Phase 6 (built) |
| SAFE-2 | `PUT /api/settings/safety` | user | `{asks_for_money, messaging_only, pay_far_above, free_email, version}`, each `hide` or `warn` | `{safety, event_id}` | `conflict` 409, `validation_error` 422 | user_settings, events | Phase 6 (built) |

"Hide" applies to a post that raised the warning; for WhatsApp or Telegram it applies only when that is the post's **only** contact (D-057).

### Rules and memory (Phase 7)

Rules run before any AI. Suggested rules wait for the owner.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| RULES-1 | `GET /api/rules` | user | none | `{items:[{id, kind, text, origin, status, checked, editable, hid_count, value, reason, jobs, version}]}`; suggestions first; dismissed and removed ones left out. `hid_count`: jobs of the last 30 days | - | rules, jobs | Phases 5, 7 (built) |
| RULES-2 | `POST /api/rules` | user | `{kind, value}`; `kind`: `exclude_title_word {word}`, `exclude_city {city}`, `exclude_companies {companies:[{id}]}`, `exclude_immediate_joiners {}` | 201 `{rule, event_id}`; the same rule twice changes nothing | `validation_error` 422 | rules, events | Phase 7 (built) |
| RULES-3 | `PATCH /api/rules/{id}` | user | `{status?: active\|dismissed, value?, version}` | `{rule, event_id}`; confirm or dismiss a suggestion (quiet for 30 days), or edit | `conflict` 409, `not_found` 404, `change_in_search` 409, `validation_error` 422 | rules, events | Phase 7 (built) |
| RULES-4 | `DELETE /api/rules/{id}` | user | none | 200 `{rule: null, event_id}` (can be undone). Rules from the search settings are changed there | `not_found` 404, `change_in_search` 409 | rules, events | Phase 7 (built) |
| EVAL-1 | `GET /api/settings/evals` | user | none | `{labels, examples, needed, passing_percent, last: {ran_at, compared, agreed, passed} \| null, scored, waiting}` | - | eval_labels, eval_runs, job_scores | Phase 7 (built) |

### Today and alerts (Phase 8, built)

The brief is a stored row made by the morning run before the owner opens the app.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| TODAY-1 | `GET /api/brief/today` | user | none | `{day, made_at, stale, matches, dismissed, stats: {new_jobs, strong, hidden_by_safety, hidden_by_rules, scores_waiting}, needs_you, has_profile, watches, fresh}`; the newest earlier brief, marked stale, when today's is not made | - | briefs, job_scores, jobs, trust_checks, user_job_states, applications, proposals | Phase 8 (built) |
| TODAY-2 | `fresh` in TODAY-1 | user | none | Strong matches first seen in the last hour (the Fresh screen) | - | as above | Phase 8 (built) |
| TODAY-3 | `GET /api/brief/{date}` | user | none | The brief of that day | `not_found` 404 | briefs | Phase 8 (built) |
| TODAY-4 | `POST /api/brief/today/dismiss` | user | `{job_id, reason?}` | `{event_id}` ("Not today", can be undone) | `not_found` 404 | briefs, events | Phase 8 (built) |
| TODAY-5 | `week`, `next_week`, `needs`, `next_interview` in TODAY-1 | user | - | Interviews, reply-by dates and tasks of the week; offers, follow-ups and suggestions that need the owner | - | applications, tasks, proposals | Phase 9 (built) |
| TODAY-6 | `GET /api/push/key` | user | none | `{public_key}` (null when alerts are not set up) | - | - | Phase 8 (built) |
| TODAY-7 | `POST /api/push/subscribe` | user (10 a minute) | `{endpoint, keys: {p256dh, auth}}`; only browser push services | 204 | `validation_error` 422, `too_many_devices` 409, `conflict` 409, `rate_limited` 429 | push_subscriptions | Phase 8 (built) |
| TODAY-8 | `DELETE /api/push/subscribe` | user | `{endpoint}` | 204 | - | push_subscriptions | Phase 8 (built) |
| TODAY-9 | `GET /api/settings/alerts`, `PUT` | user | `{new_job, brief, quiet, quiet_start, quiet_end, max_per_day, version}` | `{alerts, event_id}` (can be undone); `devices`, `set_up` | `conflict` 409, `validation_error` 422 | user_settings, events | Phase 8 (built) |
| RUNS-1 | `GET /api/runs`, `GET /api/runs/{id}` | user | none | `{items: [{id, kind, status, started_at, finished_at, counts, problem}], next: {kind, at}}` | `not_found` 404 | agent_runs | Phase 8 (built) |
| RUNS-2 | `GET /api/settings/ai-status` | user | none | `{status, waiting}` | - | job_scores | Phase 8 (built) |
| APPLY-1 | `POST /api/jobs/{id}/applied` | user | none | `{event_id}`; records an application the owner sent themselves (can be undone) | `not_found` 404 | applications, events | Phase 8 (built) |

### Pipeline, rounds, notes and history (Phase 9, built)

Changes send the card's `version`; a mismatch returns `conflict` 409 (E-27). Repeatable actions accept `Idempotency-Key`. Changes answer
`{event_id, application_id}` and can be undone.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| PIPE-1 | `GET /api/applications` | user | none | `{cards, counts, summary, offers}`; each card with its next step, rounds, offer, notes | - | applications, jobs, companies | Phase 9 (built) |
| PIPE-2 | `POST /api/jobs/{id}/applied`, `PUT /api/jobs/{id}/state {saved}` | user | none | A card is made by "I applied" or by saving a job (Saved column) | `not_found` 404 | applications, events | Phase 9 (built) |
| PIPE-3 | `GET /api/applications/{id}` | user | none | `{card, linked, reply_times, history}` | `not_found` 404 | applications, events | Phase 9 (built) |
| PIPE-4 | `PUT /api/applications/{id}/notes` | user | `{notes, version}` (10,000 characters) | `{event_id, application_id}` | `conflict` 409, `validation_error` 422 | applications, events | Phase 9 (built) |
| PIPE-5 | `POST /api/applications/{id}/move` | user | `{to_stage, close_reason?, version}` | Saved to Applied, or closed with a reason | `invalid_move` 422, `conflict` 409 | applications, events | Phase 9 (built) |
| PIPE-6 | `POST /api/applications/{id}/reapply` | user | none | 201, new linked card | `not_closed` 409, `second_application` 409 | applications, events | Phase 9 (built) |
| PIPE-7 | `POST /api/applications/{id}/rounds` | user | `{kind, date, time, tz, version}` | 201; the first round moves the card to Interview | `invalid_move` 422, `validation_error` 422 | applications, events | Phase 9 (built) |
| PIPE-8 | `PATCH /api/applications/{id}/rounds/{round_id}` | user | `{date?, time?, tz?, status?, outcome?, version}` | Reschedule, done, cancel, outcome | `invalid_move` 422, `conflict` 409 | applications, events | Phase 9 (built) |
| PIPE-9 | `PUT /api/applications/{id}/offer` | user | `{offer, version}` | Records or corrects the offer; moves to Offer | `invalid_move` 422, `validation_error` 422 | applications, events | Phase 9 (built) |
| PIPE-10 | `DELETE /api/applications/{id}?version=` | user | none | Hides the card (undo brings it back) | `conflict` 409 | applications, events | Phase 9 (built) |
| PIPE-13 | `GET /api/history` | user | `target_type?`, `target_id?`, `limit?`, `cursor?` | `{items, next_cursor}`, newest first | `validation_error` 422 | events | Phase 4 (built) |
| PIPE-14 | `POST /api/events/{id}/undo` | user | none | `{event_id}` of the reversing entry | `undo_blocked` 409 (with `blocked_by`), `already_undone` 409, `second_application` 409, `not_found` 404 | events | Phase 4 (built) |
| PIPE-15 | `GET /api/proposals` | user | `status?`, `limit?`, `cursor?` | `{items, next_cursor}` | `validation_error` 422 | proposals | Phase 4 (built) |
| PIPE-16 | `POST /api/proposals/{id}/approve` | user | `{edited_payload?}` | `{proposal, event_id}` | `stale_proposal` 409, `conflict` 409, `not_found` 404 | proposals, events | Phase 4 (built) |
| PIPE-17 | `POST /api/proposals/{id}/reject` | user | none | The proposal, rejected | `conflict` 409, `not_found` 404 | proposals | Phase 4 (built) |

`GET /api/search` also returns `notes: [{application_id, company, role, snippet}]`.

### Follow-ups (Phase 9, built)

NxtRole never sends; "sent" records that the owner copied and sent it. The day count is in India.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| FU-1 | `GET /api/follow-ups` | user | none | `{counts, rows: [{application_id, version, day, step, due, next_on, usual, draft}], can_draft}` | - | applications, follow_up_drafts | Phase 9 (built) |
| FU-2 | `POST /api/follow-ups/{application_id}/draft` | user (10 a minute) | none | `{subject, body}`; written once for the due nudge | `invalid_move` 422, `ai_*` | follow_up_drafts, ai_usage | Phase 9 (built) |
| FU-3 | `POST /api/follow-ups/{application_id}/sent` | user | `{version}` | `{event_id, application_id}` | `invalid_move` 422, `conflict` 409 | applications, events | Phase 9 (built) |
| FU-4 | `POST /api/follow-ups/{application_id}/snooze` | user | `{version}` | 3 days | as above | applications, events | Phase 9 (built) |
| FU-5 | `POST /api/follow-ups/{application_id}/replied`, `/close` | user | `{version}` | Reply recorded, or closed as ghosted | `conflict` 409 | applications, events | Phase 9 (built) |

### Offers (Phase 9, built)

Pay maths runs in code from `app/offers/tax_tables`, never in the AI. `{id}` is the application's id.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| OFFER-1 | `PUT /api/applications/{id}/offer` | user | see PIPE-9 | - | - | applications | Phase 9 (built) |
| OFFER-2 | `GET /api/offers/{id}` | user | `basic_percent?` (10 to 100), `pf_capped?`, `professional_tax?` (0 to 2500) | Parts, totals, monthly estimate (or why there is none), letter, other offers | `not_found` 404, `validation_error` 422 | applications, offer_letters | Phase 9 (built) |
| OFFER-4 | `PUT /api/offers/{id}/letter` (file bytes, 5 MB), `POST .../letter/text {text}`, `POST .../letter/read` | user (5 a minute) | | `{status: done\|waiting, clauses, questions, problem}` | `unsupported_type` 415, `no_text` 422, `file_too_large` 413, `ai_*` | offer_letters, ai_usage | Phase 9 (built) |
| OFFER-6 | `DELETE /api/offers/{id}/letter` | user | none | 204 | - | offer_letters | Phase 9 (built) |
| OFFER-5 | `GET /api/offers/compare` | user | none | The open offers side by side with a note made by code | `validation_error` 422 (fewer than two) | applications, offer_letters | Phase 9 (built) |

### Progress, coach and learning (Phase 9, built)

Counting is code; AI only words the advice and drafts answers.

| ID | Method and path | Auth | Request | Response | Errors | Tables | Phase |
|---|---|---|---|---|---|---|---|
| COACH-1 | `GET /api/progress/overview` | user | `days` (30 or 90) | `{funnel, findings, cold, applications}` | `validation_error` 422 | applications, jobs | Phase 9 (built) |
| COACH-2 | `GET /api/progress/coach` | user | none | Headline, advice, groups ("too few" under 5), week numbers, suggested rule | - | applications, rules, coach_advice | Phase 9 (built) |
| COACH-2b | `POST /api/progress/coach/words`, `PUT /api/progress/coach/plan?planned=` | user | none | AI wording (kept only if its numbers were counted); "Add to next week" | `ai_*`, `validation_error` 422 | coach_advice, tasks, events | Phase 9 (built) |
| COACH-3 | `GET /api/interview-logs` | user | none | Logs, questions, suggestions, patterns | - | interview_logs, interview_questions, proposals | Phase 9 (built) |
| COACH-4 | `POST /api/interview-logs` | user (Idempotency-Key) | `{company, role?, held_on, round?, outcome, questions[1..20], feedback?}` | 201 `{log_id, event_id}` | `validation_error` 422 | interview_logs, events | Phase 9 (built) |
| COACH-4b | `POST /api/interview-logs/{id}/drafts` | user (5 a minute) | none | `{drafts, problem}`; each draft is a proposal | `not_found` 404 | proposals, ai_usage | Phase 9 (built) |
| COACH-5 | `PATCH /api/interview-logs/{id}`, `DELETE ...?version=`, `PATCH /api/interview-questions/{id}` | user | with `version` | `{event_id}` | `conflict` 409 | interview_logs, interview_questions, events | Phase 9 (built) |
| COACH-6 | `GET /api/progress/learn` | user | none | Missing skills of fitting jobs, interview topics, market pay | - | job_scores, jobs | Phase 9 (built) |
| COACH-7 | `PUT /api/progress/learn {skill, planned}`, `PUT /api/tasks/{id} {done, version}` | user | | `{event_id, task_id}` | `conflict` 409 | tasks, events | Phase 9 (built) |

### Studio, packs and agents (Phase 10, built)

Slow work returns `202` with a `run_id`; the browser reads the document or brief again every few seconds (D-038, D-064). All rows are the
signed-in person's own.

| ID | Method and path | Request | Response and rules | Errors |
|---|---|---|---|---|
| STUDIO-1 | `GET /api/documents` | - | Drafts, and what waits on other screens (follow-ups, interview answers) | - |
| STUDIO-2 | `GET /api/documents/{id}` | - | The shown version, checks, blanks, versions, job, keyword coverage, the run's steps | `not_found` 404 |
| STUDIO-3 | `PUT /api/documents/{id}` | `{version, body}` | A new version made by you. A pack: `bullets`, `note`, `answers`; a message: `subject`, `body` | `conflict` 409, `validation_error` 422, `not_ready` 409 |
| STUDIO-4 | `POST /api/documents/pack` | `{job_id, tone}` | `202 {document_id, run_id}`; one live pack per job; 5 a minute | `risky_job` 409, `profile_not_approved` 409 |
| STUDIO-5 | `POST /api/documents/{id}/retry` | - | `202`; carries on a waiting or cut-off run | `not_ready` 409 |
| STUDIO-6 | `POST /api/documents` | `{kind, application_id, tone, context}`, `Idempotency-Key` | A cover letter, referral ask, recruiter reply, manager note or negotiation email; 10 a minute | `claims_unchecked` 502, `ai_limits_reached` 503 |
| STUDIO-7 | `POST /api/documents/{id}/rewrite` | `{version, tone, replace_edits}` | A new AI version | `edited_by_you` 409 (send `replace_edits`), `conflict` 409 |
| STUDIO-8 | `POST /api/documents/{id}/approve` | `{version}` | Approved; lets a paused agent finish | `blocked_placeholders` 409 (lists blanks), `not_ready` 409 |
| STUDIO-9 | `POST /api/documents/{id}/sent` | `{version}` | Marks that **you** sent it | `not_approved` 409 |
| STUDIO-10 | `DELETE /api/documents/{id}?version=` | - | Hides it; Undo brings it back | `conflict` 409 |
| STUDIO-11 | `GET`, `PUT /api/settings/agents` | `{overnight_packs, version}` | Whether the morning run drafts packs | `conflict` 409 |

Every change answers with an `event_id` for Undo (`POST /api/events/{id}/undo`).

### Resume (Phase 10, built)

Scores and checks are code; wording help is AI through the gateway.

| ID | Method and path | Request | Response and rules | Errors |
|---|---|---|---|---|
| RES-1 | `GET /api/resume` | `id?`, `job_id?` | The saved version or one built from approved facts, ATS check, keyword match, jobs to tailor for | `not_found` 404 |
| RES-2 | `POST /api/resume` | `{title, body, job_id?}` | Saves a named version (changes use STUDIO-3) | `profile_not_approved` 409, `too_many` 409 |
| RES-3 | `GET /api/resume/{id}/tex` | - | The LaTeX file, special characters escaped | `blocked_placeholders` 409 |
| RES-4 | `POST /api/resume/{id}/review` | `job_id` | Suggested wording, only lines the facts support; the number left out; 5 a minute | `profile_not_approved` 409, `ai_limits_reached` 503 |
| RES-5 | `PUT /api/resume/parse` | the PDF's bytes | The text, headings and warnings a hiring system would get. Read in memory, not stored | `unsupported_file`, `file_too_large` |

The PDF is made by the browser's print of the A4 page. "I don't have this yet" uses `PUT /api/progress/learn`.

### Prepare and company briefs (Phase 10, built)

Every item carries a source link and date; gaps say "Not found in any source".

| ID | Method and path | Request | Response and rules | Errors |
|---|---|---|---|---|
| PREP-1 | `GET /api/prepare` | - | Applications at the interview stage, nearest first | - |
| PREP-2 | `GET /api/prepare/{application_id}` | - | Company view, rounds, asked and predicted questions, pay in similar posts (3 or more), plan | `not_found` 404 |
| PREP-3 | `PUT /api/prepare/{application_id}/plan` | `{done: [section]}` | Sections read | `validation_error` 422 |
| PREP-4 | `POST /api/prepare/{application_id}/predict` | - | Likely questions, each with words quoted from the post | `ai_limits_reached` 503 |
| PREP-5 | `GET /api/companies/{id}/brief` | - | Brief, sources, age, whether research runs or waits, your history there | `not_found` 404 |
| PREP-6 | `POST /api/companies/{id}/research` | - | `202 {run_id}`; 10 an hour; a brief is reused for 7 days | `not_found` 404, `rate_limited` 429 |
| PREP-7 | `POST /api/mock-interviews` | `{application_id, question?}` | Ten typed questions | `not_found` 404 |
| PREP-8 | `GET /api/mock-interviews/{id}` | - | Questions, answers, feedback | `not_found` 404 |
| PREP-9 | `POST /api/mock-interviews/{id}/answer` | `{index, answer, version}` | Saves the answer, then feedback. The answer is kept even if the AI cannot reply | `conflict` 409, `ai_limits_reached` 503 |

### Ask NxtRole (Phase 11, built)

Changes only through proposals (D-065). Rows are the signed-in person's own.

| ID | Method and path | Request | Response and rules | Errors |
|---|---|---|---|---|
| ASK-1 | `GET /api/chats` | - | Chats of the last 30 days, whether AI can answer, tool names | - |
| ASK-2 | `POST /api/chats` | - | `201 {chat_id}` | - |
| ASK-3 | `GET /api/chats/{id}` | - | Messages with steps, sources with quotes, suggestion cards | `not_found` 404 |
| ASK-4 | `POST /api/chats/{id}/messages` | `{text}` (1 to 1,000 characters) | **Server-sent events**: `start`, `step`, `text` (pieces), then `done` or `error` with the saved message. Stop = close the request | `waiting_for_you` 409, `busy` 409, `ai_not_set_up` 503, `privacy_not_confirmed` 409, `rate_limited` 429 (10 a minute) |
| ASK-5 | `POST /api/chats/{id}/messages/{message_id}/decide` | `{decision: approve or reject, value?, date?, time?}` | The change applied (with `event_id`) or refused | `conflict` 409 (decided), `stale_proposal` 409, `cannot_propose` 422 |
| ASK-6 | `PATCH /api/chats/{id}` | `{title}` | Renamed | `not_found` 404 |
| ASK-7 | `DELETE /api/chats/{id}` | - | `204` | `not_found` 404 |

`GET /api/search?q=` now also returns `companies` and `notes` (`kind`, `source_id`, `href`), by words and meaning.

### Network (Phase 11, built)

| ID | Method and path | Request | Response and rules | Errors |
|---|---|---|---|---|
| NET-1 | `GET /api/contacts` | - | Count, import date, age (stale after 90 days), top matches with people there, companies with nobody | - |
| NET-2 | `PUT /api/contacts/import?replace=` | the CSV's bytes, at most 2 MB | `{imported, skipped, duplicates}`; emails dropped; 5 a minute | `confirm_replace` 409, `bad_csv` 422, `too_large` 413 |
| NET-3 | `POST /api/contacts/{id}/draft` | `{job_id, tone}` | The person with a message; the AI sees `{name}` only; 10 a minute | `other_company` 422, `claims_unchecked` 502, `profile_not_approved` 409 |
| NET-4 | `POST /api/contacts/{id}/asked` | `{version, note?}` | `{event_id}`; can be undone | `conflict` 409 |
| NET-5 | `DELETE /api/contacts?confirm=true` | - | `{removed}`; permanent | `confirm_required` 422 |

### MCP tokens and server (Phase 11, built)

| ID | Method and path | Request | Response and rules | Errors |
|---|---|---|---|---|
| MCP-1 | `GET /api/mcp` | - | Tokens (prefix only), tools, what is never shared, recent calls | - |
| MCP-2 | `POST /api/mcp/tokens` | `{name, scopes}` | The token, **shown once** | `too_many` 409 (10), `validation_error` 422 |
| MCP-3 | `DELETE /api/mcp/tokens/{id}` | - | `204`; stops at once | `not_found` 404 |
| MCP-4 | `POST /mcp` | MCP messages (Streamable HTTP, stateless, JSON), `Authorization: Bearer nxr_live_…` | Tools below | `401` unauthorized, `429` (180 requests, 60 tool calls a minute) |

| Tool | Scope | Does |
|---|---|---|
| `get_brief` | `read:brief` | What needs you, next interview, top matches |
| `list_jobs` `{query?}`, `get_job` `{job_id}`, `get_prep_brief` `{company}` | `read:jobs` | Jobs and company knowledge |
| `list_applications`, `follow_ups_due`, `get_interview_log` `{query?}` | `read:pipeline` | Pipeline and interviews |
| `search_notes` `{query}` | `read:notes` | The owner's notes |
| `save_draft_note` `{title, text}` | `write:draft` | A Studio draft; nothing else changes |

### Gmail script and Google Calendar (Phase 12, built)

The webhook is signed with the script's key; no sign-in token is involved. The signature is HMAC-SHA256 of `time + "." + body`, in headers
`X-NxtRole-Key`, `X-NxtRole-Time` (seconds) and `X-NxtRole-Signature`.

| ID | Method and path | Request | Response and rules | Errors |
|---|---|---|---|---|
| INTEG-1 | `GET /api/integrations/gmail?application_id=` | - | `set_up`, `connected`, last run and count, up to 20 recent email facts | - |
| INTEG-2 | `POST /api/integrations/gmail/key` | - | `201` `{script, manifest}`; the key is shown **only here**; the old one stops at once; 10 an hour | `not_set_up` 503 (no encryption key) |
| INTEG-2b | `DELETE /api/integrations/gmail` | - | `204`; key switched off and email facts deleted | - |
| INTEG-2c | `POST /api/integrations/gmail/emails/{id}/choose` | `{application_id}` | `204`; makes a suggestion for the chosen card | `validation_error` 422, `not_found` 404 |
| INTEG-2d | `POST /api/integrations/gmail/emails/{id}/done` | - | `204`; marked as looked at | `not_found` 404 |
| INTEG-3 | `POST /api/webhooks/gmail` | `{ping?, emails: [{message_id, from_domain, subject, received_at, text}]}`; at most 20 and 300 KB | `202` `{ok, processed, query}`; a repeated message does nothing; 120 calls an hour per key | `invalid_signature` 401, `stale_timestamp` 401 (over 5 minutes), `too_large` 413, `validation_error` 422, `rate_limited` 429 |
| INTEG-4 | `GET /api/integrations/calendar` | - | `{set_up, status, problem, synced_at, events}`; status `connected`, `needs_reconnect`, `disconnected` | - |
| INTEG-5 | `POST /api/integrations/calendar/connect` | - | `{url}` to Google, with a one-time state (10 minutes), PKCE and a cookie; 10 an hour | `not_set_up` 503 |
| INTEG-6 | `GET /api/integrations/calendar/callback` | `state`, `code` from Google | Always a redirect to Settings with `calendar=connected` or `failed` | - |
| INTEG-6b | `POST /api/integrations/calendar/sync` | - | `202`; syncs after answering; 10 per 10 minutes | `rate_limited` 429 |
| INTEG-7 | `DELETE /api/integrations/calendar` | - | `204`; sign-in deleted and switched off at Google; events stay | - |

Pipeline cards also return `moved_by_gmail` and `gmail_waiting`.

### Added in Phase 13

| Method and path | Change |
|---|---|
| `POST /api/auth/refresh` | Also returns `user`, so opening a screen needs one request less |
| `GET /api/counts` | The menu numbers: `today`, `jobs`, `follow_ups`, `prepare`, `studio`, `network` |
| `GET /api/jobs/{id}` | Also `people` (from your connections) and, in `company_info`, `watching_since`, `alerts_on`, `signal`, `roles` |
| `GET /api/applications` | Also `gmail_moves` (moves not yet acknowledged; acknowledge with INTEG-2d) |
| `GET`/`PUT /api/settings/agents` | Switches `discovery`, `radar`, `inbox`, `research`, `follow_ups`, `overnight_packs` |
| `GET /api/settings/ai` | Also `traces_url` while Langfuse is set up |

### Background jobs and commands (no HTTP route)

| ID | Job | Detail | Tables | Phase |
|---|---|---|---|---|
| JOB-MORNING | Morning run (J1), `run morning` | Fetch, clean, trust, AI description check, score the top jobs, make today's brief, queue the brief alert (held until 07:00 IST) | jobs, job_sightings, trust_checks, job_scores, briefs, rules, agent_runs, ai_usage, notifications | Phase 8 (built) |
| JOB-DISCOVERY | Hourly discovery and fresh-job radar (J2) | Fetch, clean, de-duplicate, trust, fresh alerts, retry Drafts pending | sources, companies, jobs, job_sightings, trust_checks, job_scores, notifications, run_logs, background_jobs | Phase 6, 8 |
| JOB-TRUST | Trust check engine (J3) | Runs on every listed job at each fetch, and on a job when it is added by hand | trust_checks, job_contact_keys, jobs | Phase 6 (built) |
| JOB-FOLLOWUP | Follow-up check (J4) | Day 7, 14, 21 | follow_ups, applications, documents, notifications | Phase 9 |
| JOB-RADAR | Company radar, hiring signals (J5) | Daily | company_watches, companies | Phase 8 |
| JOB-RESEARCH | Interview research agent (J6) | When a round is booked | research_briefs, agent_runs, rounds | Phase 10 |
| JOB-PACK | Application pack agent (J7) | On request and pre-draft for the top 3 High-trust jobs | documents, document_versions, agent_runs, proposals, job_scores | Phase 10 |
| JOB-EMAIL | Gmail email processing (J8) | Classify and move or propose | inbound_emails, applications, rounds, proposals, events, jobs | Phase 12 |
| JOB-NOTIFY | Notification dispatch (J9), inside each run | Once per event, quiet hours, daily cap, expiry, gone devices removed | notifications, push_subscriptions, user_settings | Phase 8 (built) |
| JOB-CLEANUP | Retention clean-up (J10), in the morning run | Periods in D-068 | chats, inbound_emails, files, idempotency_keys, mcp_calls, agent_runs, ai_usage, jobs | Phase 14 (built) |
| JOB-BACKUP | Daily backup (J11) | Dump, store, check | run_logs | Phase 15 |
| JOB-AIRETRY | AI retry queue (J12) | Drafts pending, retried at every discovery run (D-040) | background_jobs, documents, ai_usage | Phase 5, 8 |
| JOB-CALENDAR | Google Calendar sync (J13) | Create, move or remove events | rounds, oauth_connections, events | Phase 12 |
| JOB-EMBED | Embedding and index jobs | After every fetch and after a job is added by hand: jobs without an up-to-date vector get one on this computer (no text leaves it). Profile vectors are made when first needed. Notes join in Phase 11 | jobs, profile_embeddings | Phase 7 (built) |
| JOB-ACCOUNT | Export and delete account | Done in the request itself (D-068) | users and everything linked, files | Phase 14 (built) |
| CLI-OWNER | Owner setup and reset commands (D-027) | `create-owner`, `reset-password`, `check-config` run on the founder's laptop | users, refresh_tokens | Phase 4 |
| CLI-FETCH | `fetch-jobs [--source greenhouse\|lever\|ashby]` | Reads every watched board once, checks hand-added jobs again, then the AI description check (at most 50 jobs; skipped without a key). Run by hand until Phase 8 schedules it | sources, companies, jobs, job_sightings, trust_checks, job_contact_keys, ai_usage | Phase 6 (built) |
| CLI-SCORE | `score [--limit N]` | Scores the best jobs (default `SCORE_LIMIT` 30) and up to 3 close ones outside the rules, for each approved profile. Run by hand until Phase 8 | job_scores, jobs, rules, ai_usage, profile_embeddings | Phase 7 (built) |
| CLI-EVAL | `python -m app.evals scoring` | Compares scores (70 or more = good fit) with the owner's labels; saves the result; exits 1 under 85% once 20 labels are compared | eval_labels, eval_runs, job_scores | Phase 7 (built) |
| CLI-RUN | `run morning\|radar [--production]` | One scheduled run; only one at a time (Redis lock); refuses production without the flag | as JOB-MORNING | Phase 8 (built) |
| CLI-VAPID | `generate-vapid` | Prints new alert keys to put in `api/.env`; saves nothing | - | Phase 8 (built) |

## 6. Traceability: every functional requirement to tables, endpoints or jobs, screens and phase

Generated from `docs/PRD.md` section 6 and the catalogue above. "Screens" uses the keys in PRD section 6.2. **212 of 220** requirements map to at least one table and one endpoint or job. **8** are front-end only (listed with the reason) and have no table or endpoint of their own.

| FR | Priority | Tables | Endpoints / jobs | Screens | Phase |
|---|---|---|---|---|---|
| FR-001 | MVP | refresh_tokens, users | AUTH-1 | S02 | Phase 4 |
| FR-002 | MVP | refresh_tokens, users | AUTH-1 | S02 | Phase 4 |
| FR-003 | MVP | refresh_tokens, users | AUTH-1, AUTH-4 | S02 | Phase 4 |
| FR-004 | MVP | refresh_tokens, users | AUTH-1, AUTH-2 | S02 | Phase 4 |
| FR-005 | MVP | refresh_tokens | AUTH-2 | S02, S04 | Phase 4 |
| FR-006 | MVP | refresh_tokens, search_preferences, user_settings, users | AUTH-1, ACCT-1 | S02 | Phase 4 |
| FR-007 | MVP | refresh_tokens, users | CLI-OWNER | S02 | Phase 4 |
| FR-008 | MVP | refresh_tokens, users | AUTH-4, CLI-OWNER | S02 | Phase 4 |
| FR-009 | MVP | refresh_tokens, users | ACCT-3, ACCT-4, ACCT-5, ACCT-6 | S20 | Phase 4 |
| FR-010 | MVP | refresh_tokens | AUTH-3 | S20, S22 | Phase 4 |
| FR-011 | MVP | refresh_tokens, search_preferences, user_settings, users | ACCT-1, AUTH-1 | S02, S04, S06, S09, S14 | Phase 4 |
| FR-012 | Later | refresh_tokens, users | AUTH-1 | S02, S20 | Phase 4 |
| FR-013 | MVP | files | FILES-1, FILES-2 | S03 | Phase 5 |
| FR-014 | MVP | background_jobs, files, profile_versions | PROF-1 | S03 | Phase 5 |
| FR-015 | MVP | background_jobs, files, profile_versions | PROF-1 | S03 | Phase 5 |
| FR-016 | MVP | events, profile_versions | PROF-2, PROF-4 | S03, S04 | Phase 5 |
| FR-017 | MVP | events, profile_versions | PROF-3, PROF-4, PROF-5, PROF-6 | S03, S20 | Phase 5 |
| FR-018 | MVP | background_jobs, files, profile_versions | PROF-1, PROF-2 | S03, S20 | Phase 5 |
| FR-019 | MVP | events, search_preferences | PROF-7, PROF-8 | S03, S20 | Phase 5 |
| FR-020 | MVP | events, search_preferences | PROF-7, PROF-8 | S03 | Phase 5 |
| FR-021 | MVP | profile_versions, search_preferences | PROF-11 | S03 | Phase 5 |
| FR-022 | MVP | events, search_preferences | PROF-7, PROF-8 | S03 | Phase 5 |
| FR-023 | MVP | background_jobs, files, users | FILES-1, FILES-4, ACCT-9 | S03, N4 | Phase 5 |
| FR-024 | MVP | saved_answers | PROF-9, PROF-10 | S15, S14 | Phase 5 |
| FR-025 | MVP | background_jobs, companies, job_scores, job_sightings, jobs, notifications, run_logs, sources, trust_checks | SRC-1, JOB-DISCOVERY | S21, S03, J2 | Phase 6 |
| FR-026 | MVP | run_logs, sources | SRC-1 | S21 | Phase 6 |
| FR-027 | MVP | run_logs, sources | SRC-1 | S03 | Phase 6 |
| FR-028 | MVP | agent_runs, background_jobs, companies, company_watches, events | SRC-4, SRC-5 | S21 | Phase 6 |
| FR-029 | MVP | companies, company_watches, events | SRC-3, SRC-7 | S21 | Phase 6 |
| FR-030 | MVP | background_jobs, companies, job_scores, job_sightings, jobs, notifications, run_logs, sources, trust_checks | JOB-DISCOVERY | J2, J1 | Phase 6 |
| FR-031 | MVP | background_jobs, run_logs, sources | SRC-1, SRC-2 | S06 | Phase 6 |
| FR-032 | MVP | run_logs, sources | SRC-1 | S21, S20 | Phase 6 |
| FR-033 | MVP | background_jobs, companies, job_scores, job_sightings, jobs, notifications, run_logs, sources, trust_checks | JOB-DISCOVERY | J2 | Phase 6 |
| FR-034 | MVP | companies, company_watches | JOB-RADAR, SRC-3 | J5, S06, S21, SH2 | Phase 6 |
| FR-035 | Later | companies, job_scores, jobs, rules, trust_checks, user_job_states | JOBS-1 | S06 | Phase 6 |
| FR-036 | MVP | companies, job_scores, jobs, rules, trust_checks, user_job_states | JOBS-1 | S06 | Phases 6 and 7 |
| FR-037 | MVP | companies, job_scores, jobs, rules, trust_checks, user_job_states | JOBS-1 | S06 | Phases 6 and 7 |
| FR-038 | MVP | companies, job_scores, jobs, rules, trust_checks, user_job_states | JOBS-1 | S06 | Phases 6 and 7 |
| FR-039 | MVP | companies, job_scores, job_sightings, jobs, trust_checks | JOBS-2 | S06, S07 | Phases 6 and 7 |
| FR-040 | MVP | companies, company_watches, job_scores, job_sightings, jobs, trust_checks | JOBS-2, SRC-6 | S06, S13 | Phases 6 and 7 |
| FR-041 | MVP | contacts, jobs | JOBS-3 | S06, S19 | Phases 6 and 7 |
| FR-042 | MVP | background_jobs, companies, job_scores, job_sightings, jobs, notifications, run_logs, sources, trust_checks | JOB-DISCOVERY, JOBS-2 | S06, S07 | Phases 6 and 7 |
| FR-043 | MVP | background_jobs, companies, job_scores, job_sightings, jobs, notifications, run_logs, sources, trust_checks | JOB-DISCOVERY, JOBS-2 | S06, J2 | Phases 6 and 7 |
| FR-044 | MVP | background_jobs, companies, job_scores, job_sightings, jobs, notifications, run_logs, sources, trust_checks | JOB-DISCOVERY, JOBS-2 | S07, J2 | Phases 6 and 7 |
| FR-045 | MVP | applications, companies, job_sightings, jobs, user_job_states | JOBS-4 | S06 | Phases 6 and 7 |
| FR-046 | MVP | jobs | JOBS-5 | S06 | Phases 6 and 7 |
| FR-047 | MVP | applications, companies, job_sightings, jobs, user_job_states | JOBS-4, JOBS-5 | S06, S09 | Phases 6 and 7 |
| FR-048 | MVP | events, user_job_states | JOBS-6 | S06, S07, S04 | Phases 6 and 7 |
| FR-049 | MVP | companies, job_scores, job_sightings, jobs, trust_checks | JOBS-2 | S06, S07 | Phases 6 and 7 |
| FR-050 | MVP | companies, job_scores, jobs, rules, trust_checks, user_job_states | JOBS-1 | S06 | Phases 6 and 7 |
| FR-051 | Later | applications, companies, job_sightings, jobs, user_job_states | JOBS-4 | S06 | Phases 6 and 7 |
| FR-052 | MVP | companies, job_contact_keys, job_scores, job_sightings, jobs, rules, trust_checks, user_job_states | JOB-TRUST, JOBS-1, JOBS-2 | S07, S06, S04, S05, J3 | Phase 6 |
| FR-053 | MVP | job_contact_keys, jobs, trust_checks | JOB-TRUST | J3, S07 | Phase 6 |
| FR-054 | MVP | job_contact_keys, jobs, trust_checks | JOB-TRUST | J3 | Phase 6 |
| FR-055 | MVP | companies, job_scores, job_sightings, jobs, trust_checks | JOBS-2 | S07 | Phase 6 |
| FR-056 | MVP | agent_runs, ai_usage, background_jobs, briefs, documents, job_scores, job_sightings, jobs, notifications, profile_versions, rules, run_logs, trust_checks | JOB-MORNING, STUDIO-8 | S07, J3, J7 | Phase 6 |
| FR-057 | MVP | events, job_contact_keys, user_job_states | JOBS-7 | S07 | Phase 6 |
| FR-058 | MVP | events, user_job_states | JOBS-8 | S07 | Phase 6 |
| FR-059 | MVP | trust_reports | JOBS-10 | S07 | Phase 6 |
| FR-060 | MVP | user_settings, events | SAFE-1, SAFE-2 | S20 | Phase 6 |
| FR-061 | MVP | companies, job_scores, job_sightings, jobs, trust_checks | JOBS-2 | S07 | Phase 6 |
| FR-062 | MVP | ai_usage, briefs, documents, job_contact_keys, job_scores, job_sightings, jobs, notifications, rules, run_logs, trust_checks | JOB-TRUST, JOB-MORNING | J3, J1 | Phase 6 |
| FR-063 | MVP | ai_usage, briefs, documents, job_scores, job_sightings, jobs, notifications, rules, run_logs, trust_checks | JOB-MORNING, RULES-1 | J1, S06 | Phase 7 |
| FR-064 | MVP | ai_usage, briefs, documents, job_scores, job_sightings, jobs, notes, notifications, rules, run_logs, trust_checks | JOB-MORNING, JOB-EMBED | J1 | Phase 7 |
| FR-065 | MVP | ai_usage, briefs, documents, job_scores, job_sightings, jobs, notifications, rules, run_logs, trust_checks | JOB-MORNING | J1, S07 | Phase 7 |
| FR-066 | MVP | companies, job_scores, job_sightings, jobs, trust_checks | JOBS-2 | S07 | Phase 7 |
| FR-067 | MVP | companies, job_scores, job_sightings, jobs, rules, trust_checks, user_job_states | JOBS-1, JOBS-2 | S06, S07 | Phase 7 |
| FR-068 | MVP | ai_usage, background_jobs, briefs, documents, job_scores, job_sightings, jobs, notifications, rules, run_logs, trust_checks | JOB-MORNING, JOB-AIRETRY | J1, J12, S06 | Phase 7 |
| FR-069 | MVP | eval_labels | JOBS-9 | S06, S07, J1 | Phase 7 |
| FR-070 | MVP | ai_usage, briefs, documents, job_scores, job_sightings, jobs, notifications, rules, run_logs, trust_checks | JOB-MORNING | J1, J7 | Phase 7 |
| FR-071 | MVP | rules | RULES-1 | S21 | Phase 7 |
| FR-072 | MVP | events, rules | RULES-1, RULES-3 | S21, S18 | Phase 7 |
| FR-073 | MVP | events, rules | RULES-3 | S21 | Phase 7 |
| FR-074 | MVP | applications, events, rules | RULES-2, RULES-3, RULES-4, PIPE-14 | S21 | Phase 7 |
| FR-075 | MVP | ai_usage, briefs, companies, documents, job_scores, job_sightings, jobs, notifications, rules, run_logs, trust_checks, user_job_states | JOB-MORNING, JOBS-1 | S21, S06 | Phase 7 |
| FR-076 | MVP | applications, briefs, documents, follow_ups, job_scores, jobs, rounds, trust_checks, user_job_states | TODAY-1 | S04 | Phase 8 |
| FR-077 | MVP | ai_usage, applications, briefs, documents, follow_ups, job_scores, job_sightings, jobs, notifications, rounds, rules, run_logs, trust_checks, user_job_states | JOB-MORNING, TODAY-1 | J1, S04 | Phase 8 |
| FR-078 | MVP | applications, follow_ups, offers, rounds | TODAY-5 | S04 | Phase 8 |
| FR-079 | MVP | applications, briefs, documents, follow_ups, job_scores, jobs, rounds, trust_checks, user_job_states | TODAY-1 | S04, S10, S19, S14 | Phase 8 |
| FR-080 | MVP | agent_runs, applications, background_jobs, companies, documents, events, jobs, profile_versions, trust_checks | PIPE-2, STUDIO-8 | S04, S15, S09 | Phase 8 |
| FR-081 | MVP | events, user_job_states | TODAY-4 | S04 | Phase 8 |
| FR-082 | MVP | ai_usage, applications, briefs, documents, follow_ups, job_scores, jobs, rounds, trust_checks, user_job_states | TODAY-1, ACCT-12 | S04, S20 | Phase 8 |
| FR-083 | MVP | applications, briefs, documents, follow_ups, job_scores, jobs, rounds, trust_checks, user_job_states | TODAY-2, TODAY-1 | S04 | Phase 8 |
| FR-084 | MVP | job_scores, jobs, trust_checks, user_job_states | TODAY-2 | S05 | Phase 8 |
| FR-085 | MVP | applications, briefs, documents, follow_ups, job_scores, jobs, rounds, trust_checks, user_job_states | TODAY-1 | S04 | Phase 8 |
| FR-086 | MVP | applications, briefs, documents, follow_ups, job_scores, jobs, rounds, trust_checks, user_job_states | TODAY-1 | S04 | Phase 8 |
| FR-087 | MVP | briefs | TODAY-3 | J1 | Phase 8 |
| FR-088 | MVP | push_subscriptions | TODAY-6, TODAY-7 | S21, S20 | Phase 8 |
| FR-089 | MVP | background_jobs, companies, job_scores, job_sightings, jobs, notifications, push_subscriptions, run_logs, sources, trust_checks, user_settings | JOB-DISCOVERY, JOB-NOTIFY | J9, J2 | Phase 8 |
| FR-090 | MVP | applications, documents, follow_ups, notifications, push_subscriptions, user_settings | JOB-NOTIFY, JOB-FOLLOWUP | J9, J4 | Phase 8 |
| FR-091 | MVP | user_settings | ACCT-10, ACCT-11 | S20, S21 | Phase 8 |
| FR-092 | MVP | notifications, push_subscriptions, user_settings | JOB-NOTIFY | J9 | Phase 8 |
| FR-093 | MVP | notifications | TODAY-9 | S05, S10, S09 | Phase 8 |
| FR-094 | MVP | company_watches | SRC-6 | S06, S21 | Phase 8 |
| FR-095 | MVP | push_subscriptions | TODAY-7, TODAY-8 | J9, N4 | Phase 8 |
| FR-096 | Later | notifications, push_subscriptions, user_settings | JOB-NOTIFY | S20 | Phase 8 |
| FR-097 | MVP | applications, rounds | PIPE-1 | S09 | Phase 9 |
| FR-098 | MVP | applications, events, offers, rounds | PIPE-5 | S09 | Phase 9 |
| FR-099 | MVP | applications, events | PIPE-14, PIPE-13 | S09 | Phase 9 |
| FR-100 | MVP | applications, events | PIPE-6 | S09 | Phase 9 |
| FR-101 | MVP | background_jobs, events, rounds | PIPE-7, PIPE-8 | S09 | Phase 9 |
| FR-102 | MVP | applications, events, notes, offers, rounds | PIPE-3, PIPE-13 | S09 | Phase 9 |
| FR-103 | MVP | applications, events, inbound_emails, jobs, proposals, rounds | PIPE-1, JOB-EMAIL | S09, J8 | Phase 9 |
| FR-104 | MVP | applications, events, offers, rounds | PIPE-4, PIPE-5 | S09 | Phase 9 |
| FR-105 | MVP | applications, events, offers | OFFER-1 | S09, S11 | Phase 9 |
| FR-106 | MVP | applications, events, notes, offers, rounds | PIPE-1, PIPE-3 | S09 | Phase 9 |
| FR-107 | MVP | applications, events, notes, offers, rounds | PIPE-1, PIPE-3 | S09 | Phase 9 |
| FR-108 | MVP | applications, documents, follow_ups | FU-1 | S10 | Phase 9 |
| FR-109 | MVP | applications, documents, follow_ups, notifications | JOB-FOLLOWUP | J4, S10 | Phase 9 |
| FR-110 | MVP | applications, documents, follow_ups, notifications | JOB-FOLLOWUP, FU-1 | S10, J4 | Phase 9 |
| FR-111 | MVP | applications, events, follow_ups | FU-2, FU-3, FU-4, FU-5 | S10 | Phase 9 |
| FR-112 | MVP | applications, documents, follow_ups | FU-1 | S10 | Phase 9 |
| FR-113 | MVP | ai_usage, applications, background_jobs, documents, follow_ups | FU-1, JOB-AIRETRY | S10, J12 | Phase 9 |
| FR-114 | MVP | applications, events, offers | OFFER-1, OFFER-3 | S09, S11 | Phase 9 |
| FR-115 | MVP | offers, tax_tables | OFFER-2 | S11 | Phase 9 |
| FR-116 | MVP | offers, tax_tables | OFFER-2 | S11 | Phase 9 |
| FR-117 | MVP | background_jobs, files, offers | OFFER-4 | S11 | Phase 9 |
| FR-118 | MVP | background_jobs, files, offers, tax_tables | OFFER-2, OFFER-4 | S11 | Phase 9 |
| FR-119 | MVP | offers, tax_tables | OFFER-5 | S09, S11, S14 | Phase 9 |
| FR-120 | MVP | applications, follow_ups, notifications, offers, push_subscriptions, rounds, user_settings | TODAY-5, JOB-NOTIFY | S04, J9 | Phase 9 |
| FR-121 | MVP | applications, events, follow_ups | COACH-1 | S17 | Phases 9 and 10 |
| FR-122 | MVP | coach_reports, rules | COACH-2 | S18 | Phases 9 and 10 |
| FR-123 | MVP | coach_reports, events, rules | COACH-2, RULES-2 | S18, S21 | Phases 9 and 10 |
| FR-124 | MVP | background_jobs, interview_logs | COACH-3, COACH-4, COACH-5 | S17 | Phases 9 and 10 |
| FR-125 | MVP | job_scores, learning_items | COACH-6, COACH-7 | S17, S16 | Phases 9 and 10 |
| FR-126 | MVP | jobs, search_preferences | COACH-8 | S17 | Phases 9 and 10 |
| FR-127 | MVP | interview_logs | COACH-3 | S17, S12 | Phases 9 and 10 |
| FR-128 | MVP | document_versions, documents | STUDIO-1, STUDIO-2 | S14 | Phase 10 |
| FR-129 | MVP | agent_runs, background_jobs, document_versions, documents, events | STUDIO-3, STUDIO-4 | S14 | Phase 10 |
| FR-130 | MVP | document_versions, documents, events, notifications | STUDIO-5, STUDIO-6, STUDIO-7 | S14, S15 | Phase 10 |
| FR-131 | MVP | agent_runs, background_jobs, document_versions, documents, job_scores, jobs, profile_versions, proposals, trust_checks | STUDIO-8, JOB-PACK | S15, J7 | Phase 10 |
| FR-132 | MVP | agent_runs, background_jobs, document_versions, documents, jobs, profile_versions, trust_checks | STUDIO-2, STUDIO-8 | S15 | Phase 10 |
| FR-133 | MVP | agent_runs | STUDIO-9 | S15 | Phase 10 |
| FR-134 | MVP | applications, companies, document_versions, documents, events, jobs | STUDIO-5, PIPE-2 | S15, S09 | Phase 10 |
| FR-135 | MVP | agent_runs, ai_usage, briefs, document_versions, documents, job_scores, job_sightings, jobs, notifications, proposals, rules, run_logs, trust_checks | JOB-PACK, JOB-MORNING | J7, J1 | Phase 10 |
| FR-136 | MVP | agent_runs, document_versions, documents, job_scores, proposals | STUDIO-9, STUDIO-10, JOB-PACK | J7, J6, S15 | Phase 10 |
| FR-137 | MVP | agent_runs, events, run_logs | STUDIO-11 | SH2, S20 | Phase 10 |
| FR-138 | MVP | applications, events, proposals, rounds | PIPE-15, PIPE-16, PIPE-17 | S04, S09, S14, S15, S08 | Phase 10 |
| FR-139 | MVP | ai_usage, background_jobs, documents | JOB-AIRETRY | J12, S14, S04 | Phase 10 |
| FR-140 | MVP | documents, profile_versions, user_settings | RES-1 | S16 | Phase 10 |
| FR-141 | MVP | background_jobs, document_versions, documents, jobs | RES-2 | S16 | Phase 10 |
| FR-142 | MVP | documents, jobs, learning_items, proposals | RES-3, RES-5 | S16, S17 | Phase 10 |
| FR-143 | MVP | documents | RES-4 | S16 | Phase 10 |
| FR-144 | MVP | background_jobs, files | RES-7 | S16 | Phase 10 |
| FR-145 | MVP | background_jobs, documents, files | RES-6 | S16, S14 | Phase 10 |
| FR-146 | MVP | documents, profile_versions, user_settings | RES-1 | S16 | Phase 10 |
| FR-147 | Later | background_jobs, documents, files | RES-6 | S16 | Phase 10 |
| FR-148 | MVP | applications, rounds | PREP-1 | N1, SH1, SH3 | Phase 10 |
| FR-149 | MVP | agent_runs, research_briefs, rounds | JOB-RESEARCH | J6, S12 | Phase 10 |
| FR-150 | MVP | applications, research_briefs | PREP-2 | S12 | Phase 10 |
| FR-151 | MVP | applications, research_briefs | PREP-2 | S12, S13 | Phase 10 |
| FR-152 | MVP | applications, research_briefs | PREP-2 | S12 | Phase 10 |
| FR-153 | MVP | applications, companies, contacts, research_briefs | PREP-4 | S13 | Phase 10 |
| FR-154 | MVP | agent_runs, background_jobs | PREP-3, PREP-5 | S13, J6 | Phase 10 |
| FR-155 | MVP | background_jobs, mock_interviews, research_briefs | PREP-6, PREP-7 | S12 | Phase 10 |
| FR-156 | MVP | background_jobs, mock_interviews, research_briefs | PREP-6, PREP-7 | S12 | Phase 10 |
| FR-157 | MVP | agent_runs, research_briefs, rounds | JOB-RESEARCH | J6, S13 | Phase 10 |
| FR-158 | Later | background_jobs, mock_interviews, research_briefs | PREP-6, PREP-7 | S12 | Phase 10 |
| FR-159 | MVP | agent_runs, background_jobs, chat_messages, chats | ASK-3, ASK-4, ASK-5 | S08 | Phase 11 |
| FR-160 | MVP | applications, chat_messages, chats, events, proposals, rounds | PIPE-16, ASK-3 | S08 | Phase 11 |
| FR-161 | MVP | agent_runs, background_jobs, chat_messages | ASK-4 | S08 | Phase 11 |
| FR-162 | MVP | chat_messages, chats, files, idempotency_keys, inbound_emails, jobs, mcp_calls, run_logs | ASK-1, ASK-2, ASK-3, ASK-7, JOB-CLEANUP | S08, J10 | Phase 11 |
| FR-163 | MVP | agent_runs, background_jobs, chat_messages | ASK-4, ASK-6 | S08 | Phase 11 |
| FR-164 | MVP | agent_runs, background_jobs, chat_messages | ASK-4 | S08 | Phase 11 |
| FR-165 | MVP | agent_runs, background_jobs, chat_messages | ASK-4 | S08 | Phase 11 |
| FR-166 | MVP | agent_runs, background_jobs, chat_messages | ASK-4 | S08 | Phase 11 |
| FR-167 | MVP | background_jobs, events, notes | PIPE-9, PIPE-10, PIPE-11, PIPE-12 | S09 | Phase 11 |
| FR-168 | MVP | companies, interview_logs, jobs, notes | JOBS-11 | SH2, S09 | Phase 11 |
| FR-169 | MVP | agent_runs, applications, background_jobs, briefs, chat_messages, documents, interview_logs, jobs, mcp_calls, mcp_tokens, notes, research_briefs | MCP-6, ASK-4 | S08, S20 | Phase 11 |
| FR-170 | MVP | events | PIPE-13 | S09 | Phase 11 |
| FR-171 | MVP | contacts, files | NET-1 | S19 | Phase 11 |
| FR-172 | MVP | contacts, files | NET-1 | S19 | Phase 11 |
| FR-173 | MVP | companies, contacts, job_scores, jobs | NET-2 | S19, S06 | Phase 11 |
| FR-174 | MVP | background_jobs, contacts, documents | NET-3 | S19 | Phase 11 |
| FR-175 | MVP | companies, contacts, job_scores, jobs | NET-2, NET-4 | S19, S13 | Phase 11 |
| FR-176 | MVP | contacts, files | NET-1, NET-5 | S19, N4 | Phase 11 |
| FR-177 | MVP | background_jobs, contacts, documents | NET-3 | S19 | Phase 11 |
| FR-178 | MVP | mcp_tokens | MCP-1, MCP-2, MCP-3 | S20 | Phase 11 |
| FR-179 | MVP | applications, briefs, documents, interview_logs, jobs, mcp_calls, mcp_tokens, notes, research_briefs | MCP-6 | S20 | Phase 11 |
| FR-180 | MVP | mcp_tokens | MCP-5 | S20 | Phase 11 |
| FR-181 | MVP | mcp_calls | MCP-4 | S20 | Phase 11 |
| FR-182 | MVP | mcp_tokens | MCP-5 | S20 | Phase 11 |
| FR-183 | MVP | applications, briefs, documents, interview_logs, jobs, mcp_calls, mcp_tokens, notes, research_briefs | MCP-3, MCP-6 | S20 | Phase 11 |
| FR-184 | MVP | inbound_emails, integration_keys | INTEG-1 | S03, S20 | Phase 12 |
| FR-185 | MVP | inbound_emails, integration_keys | INTEG-1 | S03, S20 | Phase 12 |
| FR-186 | MVP | inbound_emails, integration_keys | INTEG-1, INTEG-2 | S20 | Phase 12 |
| FR-187 | MVP | background_jobs, inbound_emails, integration_keys | INTEG-3 | J8 | Phase 12 |
| FR-188 | MVP | applications, background_jobs, events, inbound_emails, integration_keys, jobs, proposals, rounds | INTEG-3, JOB-EMAIL | J8 | Phase 12 |
| FR-189 | MVP | applications, events, inbound_emails, jobs, proposals, rounds | JOB-EMAIL | J8, S09 | Phase 12 |
| FR-190 | MVP | applications, events, inbound_emails, jobs, proposals, rounds | JOB-EMAIL | J8, S09 | Phase 12 |
| FR-191 | MVP | applications, events, inbound_emails, jobs, proposals, rounds | JOB-EMAIL | J8, S07 | Phase 12 |
| FR-192 | MVP | events, oauth_connections, rounds | INTEG-4, INTEG-5, INTEG-6, INTEG-7, JOB-CALENDAR | S20, J13, S09 | Phase 12 |
| FR-193 | MVP | events, oauth_connections, rounds | JOB-CALENDAR, INTEG-6 | J13, S20 | Phase 12 |
| FR-194 | MVP | user_settings | ACCT-10 | S20, S21, S22 | Phases 4 to 14 |
| FR-195 | MVP | search_preferences, user_settings | ACCT-10, ACCT-11, PROF-7 | S20 | Phases 4 to 14 |
| FR-196 | MVP | user_settings | ACCT-10 | S20 | Phases 4 to 14 |
| FR-197 | MVP | ai_usage | ACCT-12 | S20, S04 | Phases 4 to 14 |
| FR-198 | MVP | ai_usage | ACCT-12 | S20 | Phases 4 to 14 |
| FR-199 | MVP | user_settings | ACCT-13 | S20, N2 | Phases 4 to 14 |
| FR-200 | MVP | user_settings | ACCT-10, ACCT-11 | S20 | Phases 4 to 14 |
| FR-201 | MVP | refresh_tokens, search_preferences, user_settings, users | ACCT-1, ACCT-3, ACCT-4 | S20, N4 | Phases 4 to 14 |
| FR-202 | MVP | background_jobs, files, users | ACCT-7, ACCT-8, FILES-3, JOB-ACCOUNT | N4 | Phases 4 to 14 |
| FR-203 | MVP | background_jobs, files, users | ACCT-9, JOB-ACCOUNT | N4 | Phases 4 to 14 |
| FR-204 | MVP | chats, files, idempotency_keys, inbound_emails, jobs, mcp_calls, run_logs | JOB-CLEANUP | J10, S20 | Phases 4 to 14 |
| FR-205 | MVP | (none) | UI only: Theme is remembered on the device (`nxtrole-theme`); no server data | SH1, S22 | Phases 4 to 14 |
| FR-206 | MVP | user_settings | ACCT-10, ACCT-11 | S20, S21 | Phases 4 to 14 |
| FR-207 | MVP | ai_usage | ACCT-12 | S20, S02, S01 | Phases 4 to 14 |
| FR-208 | MVP | briefs, contacts, documents, follow_ups, rounds, user_job_states | ACCT-2 | S22 | Phases 4 to 14 |
| FR-209 | MVP | briefs, contacts, documents, follow_ups, rounds, user_job_states | ACCT-2 | SH1, SH3 | Phases 3, 4 and 8 |
| FR-210 | MVP | briefs, contacts, documents, follow_ups, rounds, user_job_states | ACCT-2 | SH3 | Phases 3, 4 and 8 |
| FR-211 | MVP | companies, interview_logs, jobs, notes | JOBS-11 | SH2 | Phases 3, 4 and 8 |
| FR-212 | MVP | (none) | UI only: Public landing page; no data | S01 | Phases 3, 4 and 8 |
| FR-213 | MVP | (none) | UI only: Public legal pages; no data | N2, S01, S02 | Phases 3, 4 and 8 |
| FR-214 | MVP | (none) | UI only: Service worker and offline page; reads cached screens only | N3 | Phases 3, 4 and 8 |
| FR-215 | MVP | (none) | UI only: Web app manifest; no data | SH3, S21 | Phases 3, 4 and 8 |
| FR-216 | MVP | run_logs | JOB-BACKUP | J11 | Phases 3, 4 and 8 |
| FR-217 | MVP | (none) | UI only: Front-end states (loading, empty, error); no data of their own | SH4, S04, S06, S09 | Phases 3, 4 and 8 |
| FR-218 | MVP | applications, companies, events, idempotency_keys, jobs | PIPE-2 | S06, S09 | Phases 3, 4 and 8 |
| FR-219 | MVP | (none) | UI only: Display rules (IST, rupees, LPA); data is stored in UTC and rupees everywhere | S04, S09, S11 | Phases 3, 4 and 8 |
| FR-220 | MVP | (none) | UI only: Front-end accessibility; no data | SH4, SH1, SH3 | Phases 3, 4 and 8 |

## 7. Traceability check results

| Check | Result |
|---|---|
| Endpoints in the catalogue | 151 (+ 16 background jobs and commands) |
| Every endpoint has an auth rule | Yes (151 of 151) |
| Every table named by an endpoint or job exists in `docs/DATABASE_SCHEMA.md` | Yes (50 tables in the schema) |
| Every FR maps to a table and an endpoint or job | 212 of 220; the other 8 are front-end only (reason given) |
| Every endpoint is used by at least one FR (health excepted) | Yes |
| Every table is used by an endpoint or job | Yes |
| Every screen has FRs (PRD Appendix C) | Yes |
