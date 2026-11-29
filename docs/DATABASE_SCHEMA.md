# Database schema

Status: **Phase 1 design, 27 Nov 2026.** Engine: PostgreSQL with the `pgvector` extension. Access: SQLAlchemy 2 (typed), migrations with Alembic.
Inputs: `docs/PRD.md` (data needs per screen, FR-001 to FR-220, Appendix B data classes), decisions D-003, D-026, D-028, D-029, D-034, D-035, D-039.
**Built in Phase 4:** `users`, `refresh_tokens`, `idempotency_keys`, `proposals`, `events` (migrations 0002 and 0003). Each later phase adds its own.

## 1. Reading guide

**Conventions (apply to every table unless a row says otherwise)**

| Convention | Rule |
|---|---|
| Names | `snake_case`, plural table names, singular column names. |
| Primary key | `id uuid primary key default gen_random_uuid()`. Exceptions are listed (composite keys). |
| Time | `timestamptz` in UTC. Screens convert to IST. Columns `created_at timestamptz not null default now()` on every table; `updated_at` where marked **(U)**. |
| Money | Whole rupees in `bigint` (INR per year unless the name says otherwise). No fractions, no floats. Original text kept beside the number. |
| Enumerations | `text` with a `check` constraint (easier to change in a migration than a PostgreSQL enum). Allowed values are listed. |
| Concurrency | Tables marked **(V)** have `version int not null default 1`. An update must send the version it read; a mismatch returns HTTP 409 (E-27). |
| Per-user tables | `user_id uuid not null references users(id) on delete cascade`, an index starting with `user_id`, and row-level security (section 6). Marked **[user]**. |
| Global tables | Shared by all users, contain **nothing personal**. Marked **[global]**. |
| Text from outside | Job text, email text and AI text are stored as plain text, never as HTML (NFR-SEC-04). |
| Deleting | "Delete my account and data" is one `delete from users` that cascades to every **[user]** table. Files in storage are removed by the same job. |
| Sizes | The free database is 500 MB (`docs/TECH_STACK.md` section 5). Large text is capped (job text 20,000 characters, resume text 30,000, note 10,000). |

**Why a global and a per-user side** (D-028). A job posted by a company is the same fact for everybody, so it is stored once. What the owner thinks of it
(score, saved, skipped, notes, application) belongs to the owner. This keeps personal data in tables that can be exported and deleted in one pass, and makes
inviting users later a small step (D-003). Jobs added by hand or from the owner's emails carry `added_by_user_id`; a query returns a job if it is shared
(`added_by_user_id is null`) or the user's own.

## 2. Entity diagrams

### 2.1 Identity, profile and rules

```mermaid
erDiagram
  users ||--|| user_settings : has
  users ||--o{ refresh_tokens : signs_in_with
  users ||--o{ files : uploads
  users ||--o{ profile_versions : approves
  users ||--|| search_preferences : sets
  users ||--o{ saved_answers : keeps
  users ||--o{ rules : owns
  users ||--o{ company_watches : watches
  files ||--o{ profile_versions : source_of
  companies ||--o{ company_watches : watched_in
```

### 2.2 Jobs, trust and matching

```mermaid
erDiagram
  sources ||--o{ jobs : first_found_by
  companies ||--o{ jobs : posts
  jobs ||--o{ job_sightings : seen_on
  sources ||--o{ job_sightings : reports
  jobs ||--o{ job_contact_keys : shares
  jobs ||--o{ trust_checks : checked_by
  users ||--o{ job_scores : receives
  jobs ||--o{ job_scores : scored_in
  profile_versions ||--o{ job_scores : based_on
  users ||--o{ user_job_states : marks
  jobs ||--o{ user_job_states : marked_in
  users ||--o{ briefs : reads
  users ||--o{ eval_labels : labels
  users ||--o{ trust_reports : reports
```

### 2.3 Pipeline, drafts and approvals

```mermaid
erDiagram
  users ||--o{ applications : tracks
  jobs ||--o{ applications : becomes
  applications ||--o{ rounds : has
  applications ||--o{ notes : has
  applications ||--o{ offers : receives
  applications ||--o{ follow_ups : needs
  applications ||--o{ interview_logs : logged_in
  applications ||--o{ research_briefs : prepared_by
  applications ||--o{ documents : produces
  documents ||--o{ document_versions : versions
  contacts ||--o{ documents : addressed_in
  users ||--o{ proposals : approves
  users ||--o{ events : history
  proposals ||--o{ events : applied_as
  agent_runs ||--o{ proposals : creates
  users ||--o{ chats : starts
  chats ||--o{ chat_messages : contains
```

### 2.4 Operations and integrations

```mermaid
erDiagram
  users ||--o{ notifications : notified_by
  users ||--o{ push_subscriptions : registers
  users ||--o{ mcp_tokens : issues
  mcp_tokens ||--o{ mcp_calls : logs
  users ||--o{ inbound_emails : receives
  users ||--o{ integration_keys : holds
  users ||--o{ oauth_connections : connects
  users ||--o{ ai_usage : consumes
  users ||--o{ contacts : imports
  background_jobs }o--o| users : for
```

## 3. Global tables **[global]**

Phase 6 built these in migration `0005`. Columns planned for later phases are named under each table.

### sources
Where jobs come from (one row per source). The migration adds the **configuration** of the real sources (names and kinds only), never sample jobs.
| Column | Type | Null / default | Notes |
|---|---|---|---|
| kind | text | not null, unique | `greenhouse`, `lever`, `ashby`, `manual` `email_alert` (Phase 12) |
| name | text | not null, unique | Display name |
| status | text | not null default `ok` | `ok`, `paused`, `error` |
| last_run_at, last_ok_at | timestamptz | null | |
| last_error | text | null | A plain message, never a secret |
| next_retry_at | timestamptz | null | Shown in the "Source paused" banner |

### companies
| Column | Type | Null / default | Notes |
|---|---|---|---|
| name | text | not null | As shown |
| normalized_name | text | not null, unique | Lower case, punctuation and legal endings ("Pvt Ltd") removed |
| domain | text | null | Not filled yet |
| careers_url | text | null | Public https only |
| feed_kind, feed_token | text | null together | `greenhouse`, `lever` or `ashby` and the board name; both null means "No public feed". Unique together |
| feed_checked_at | timestamptz | null | Last time the board was read |
| feed_error | text | null | Why the last reading failed |
| open_jobs | int | null | Jobs in India or open to it at the last good reading |

### jobs
| Column | Type | Null / default | Notes |
|---|---|---|---|
| company_id | uuid | not null → companies | |
| source_id | uuid | not null → sources | First source that reported it |
| external_id | text | not null | Id on that source |
| added_by_user_id | uuid | null → users, on delete cascade | Null = shared; set = added by that user, seen only by them |
| title, normalized_title | text | not null | |
| description_text | text | not null default `''` | Plain text, at most 20,000 characters. Kept when the posting closes (FR-042) |
| url, apply_url | text | null | https only |
| location_raw, city, country | text | null | City normalised (Bangalore = Bengaluru); country null for a bare "Remote" |
| remote_type | text | not null default `unknown` | `onsite`, `hybrid`, `remote`, `unknown` |
| salary_text | text | null | Original wording |
| salary_min_inr, salary_max_inr | bigint | null | Rupees a year; null = "Salary not stated" |
| salary_currency | text | null | For pay written in another currency (shown as written) |
| experience_min, experience_max | smallint | null | Years |
| notice_requirement | text | null | For example "Immediate joiners" |
| posted_at | timestamptz | null | A date in the future is replaced by the time of reading |
| first_seen_at, last_seen_at | timestamptz | not null default now() | |
| closed_at | timestamptz | null | Set after the board leaves it out twice |
| missed_runs | smallint | not null default 0 | Readings in a row without it |
| content_hash | text | not null | Changes when the words change |
| fingerprint | text | not null | Company, title, city and work style: finds the same job again |
| repost_count | int | not null default 0 | |
Constraints: `unique(source_id, external_id)`; smallest salary and experience are not above the largest. Indexes: `(fingerprint)`, `(company_id, posted_at)`, `(first_seen_at) where closed_at is null`, `(added_by_user_id)`.
Later: `embedding vector(384)` and a search column (Phases 7 and 11).

### job_sightings
Every listing of a job: its first id, and any other id the same job appeared under (FR-044, FR-061).
| Column | Type | Null / default | Notes |
|---|---|---|---|
| job_id | uuid | not null → jobs | |
| source_id | uuid | not null → sources | |
| external_id | text | not null | |
| url | text | null | |
| seen_at | timestamptz | not null default now() | |
Index: `unique(source_id, external_id)`, `(job_id)`.

### job_contact_keys
Fingerprints of the personal contacts in a post, used to hide a scam and its siblings (FR-057).
| Column | Type | Null / default | Notes |
|---|---|---|---|
| job_id | uuid | not null → jobs | |
| kind | text | not null | `whatsapp`, `phone`, `email` (`domain` allowed, not used) |
| value_hash | text | not null | SHA-256 of the normalised value; the raw number is not stored here |
Index: `unique(job_id, kind, value_hash)`, `(kind, value_hash)`.

### trust_checks
| Column | Type | Null / default | Notes |
|---|---|---|---|
| job_id | uuid | not null → jobs | |
| rules_version | text | not null | The version of the rule set that ran; screens read only the current one |
| level | text | not null | `high`, `check`, `risky` |
| signals | jsonb | not null | List of `{rule, status, label, quote, fact, by}`; status `pass`, `warn` or `fail` (FR-055) |
| ai_signal | jsonb | null | `{specific, reason, content_hash}`: the one AI opinion, never on a Risky job (FR-054) |
| checked_at | timestamptz | not null default now() | |
Index: `unique(job_id, rules_version)`.

### tax_tables
| Column | Type | Null / default | Notes |
|---|---|---|---|
| financial_year | text | not null | `2026-27` |
| regime | text | not null | `new`, `old` |
| data | jsonb | not null | Slabs, standard deduction, cess, professional-tax by state, PF caps |
| source_note | text | not null | Where the numbers came from and the date |
Index: `unique(financial_year, regime)`. Updated by a migration each year (FR-116).

### run_logs
What each scheduled run read, matched and failed (NFR-OBS-01).
| Column | Type | Null / default | Notes |
|---|---|---|---|
| kind | text | not null | `morning`, `discovery`, `followups`, `radar`, `cleanup`, `backup` |
| user_id | uuid | null → users, on delete cascade | Null for global runs |
| started_at, finished_at | timestamptz | started not null | |
| status | text | not null | `running`, `ok`, `partial`, `failed` |
| stats | jsonb | not null default `{}` | Counts: read, matched, scored, errors |
| errors | jsonb | not null default `[]` | Short messages; no personal data |
Index: `(kind, started_at desc)`.

## 4. Per-user tables **[user]**

### 4.1 Identity and settings

**users**
| Column | Type | Null / default | Notes |
|---|---|---|---|
| email | citext | not null, unique | |
| password_hash | text | not null | Argon2id string |
| recovery_code_hash | text | not null | Argon2id of the one-time recovery code (D-027) |
| display_name | text | null | Used only in screens, never sent to AI |
| is_active | boolean | not null default true | |
| failed_logins, last_failed_at, locked_until | int, timestamptz | default 0, null | Redis counts first; this is the durable copy and takes over if Redis is down (D-050) |
| version | int | not null default 1 | Rises with each profile change |
(U). No public sign-up route creates rows (D-027).

**user_settings** (one row per user; PK = `user_id`) (U). Phase 6 built `user_id`, `safety_rules`, `version` and `updated_at`; the other columns arrive with their screens.
| Column | Type | Notes |
|---|---|---|
| brief_time | time default `07:00` | IST |
| quiet_start, quiet_end | time default `22:00`, `07:00` | D-013 |
| alert_min_score | smallint default 80 | |
| alert_daily_cap | smallint default 5 | |
| alerts_enabled | boolean default true | |
| agents | jsonb | Switches: discovery, radar, inbox, research, followup (FR-196) |
| safety_rules | jsonb | Per trust rule: `hide` or `warn` (FR-060) |
| ai_queue_enabled | boolean default true | |
| resume_template | text default `classic` | |
| top_n_to_ai | smallint default 30 | D-033 |

**refresh_tokens** (D-032)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| family_id | uuid | not null | One sign-in = one family; reuse revokes the family |
| token_hash | text | not null, unique | SHA-256 of the opaque token |
| expires_at | timestamptz | not null | 7 days |
| used_at, revoked_at | timestamptz | null | |
| user_agent, ip_hint | text | null | Shown in "active sessions"; the IP is truncated |
Indexes: `(user_id, family_id)`, `(expires_at)`.

**idempotency_keys** (FR-218)
| Column | Type | Notes |
|---|---|---|
| key | text | From the `Idempotency-Key` header; `unique(user_id, key)` |
| request_hash | text | Same key with a different body is an error |
| status_code, response | int, jsonb | Stored answer, replayed on a repeat |
| expires_at | timestamptz | 24 hours |

**files** (private storage index; built in Phase 5)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| kind | text | not null | `resume` now; later `linkedin_csv`, `offer_letter`, `export`, `resume_export` |
| storage_path | text | not null | Made by the server from ids, never from the typed name; never a public URL |
| original_name | text | not null | Shown to the owner only (Personal) |
| content_type | text | not null | |
| size_bytes | bigint | not null | Verified by the server after upload (D-029) |
| sha256 | text | null | Finds the same file uploaded twice |
| status | text | not null default `pending` | `pending`, `ready`, `rejected`, `deleted` |
| text_content | text | null | The words read from the resume (Personal) |
| truncated | boolean | not null default false | The text was cut because it is very long |
| hidden_identity | jsonb | null | What the owner confirmed to hide from AI (Personal) |
| expires_at | timestamptz | null | For unused uploads and later exports |
Index: `(user_id, kind)`. Deleting a file clears its text, hash and hidden list.

### 4.2 Profile, preferences and rules

**profile_versions** (V; built in Phase 5)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| version_no | int | not null | `unique(user_id, version_no)` |
| status | text | not null | `approved`, `superseded`. Suggestions wait in `proposals`, not here (D-053) |
| facts | jsonb | not null | List of `{fact_id, kind, value, company, dates, quote, source}`; kinds: experience_years, role, achievement, skill, project, education, certification, location, notice_period |
| source_file_id | uuid | null → files | The resume the facts came from |
| approved_at | timestamptz | null | Empty on a version that records "no profile" after undoing the first approval |
Only one `approved` row per user: `unique(user_id) where status = 'approved'`. Restoring or undoing creates a new version; nothing is rewritten.

**search_preferences** (PK = `user_id`; built in Phase 5) (U)
| Column | Type | Notes |
|---|---|---|
| titles | text[] | Job titles |
| places | text[] | City names, normalised, plus `Remote (India)` |
| experience_min, experience_max | smallint | Years asked by the jobs wanted |
| notice_days | smallint | |
| expected_ctc_inr | bigint | Rupees per year |
| onboarding_step | smallint | How far setup got (FR-020) |
| version, updated_at | int, timestamptz | For safe saving and history |
Minimum fixed pay, work modes and company types to avoid are **not** columns: they hide jobs, so each is a row in `rules` with origin `you` (D-053). The planned `min_salary_inr` and `remote_pref` columns were not created.

**saved_answers** (FR-024)
| Column | Type | Notes |
|---|---|---|
| key | text | `notice_period`, `expected_ctc`, `current_ctc`, … ; `unique(user_id, key)` |
| value | text | |
| source | text | `you` or `profile` |

**rules** (V; built in Phase 5, used from Phase 7) (FR-071 to FR-075)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| kind | text | not null | `min_fixed_pay`, `exclude_company`, `exclude_company_type`, `exclude_notice`, `require_remote`, `exclude_title_word`, … |
| value | jsonb | not null | |
| origin | text | not null | `you`, `learned` |
| status | text | not null | `active`, `suggested`, `dismissed` |
| evidence | jsonb | null | The skipped jobs that led to a suggestion |
| dismissed_until | timestamptz | null | 30 days after a dismissal (FR-073) |
| hid_count | int | not null default 0 | Shown as how many jobs the rule hid |
| version | int | not null default 1 | |
Index: `(user_id, status)`; at most one rule of each **search-setting kind** with origin `you`. Search-setting kinds: `min_fixed_pay` `{amount_inr}`, `work_modes` `{modes}`, `places` `{places}`, `experience` `{min, max}`, `notice_period` `{days}`, `exclude_company_type` `{types}` (not checkable, D-060). Added or learned: `exclude_companies`, `exclude_title_word`, `exclude_city`, `exclude_immediate_joiners`. `removed` boolean keeps a deleted rule for Undo. Phase 7 also added the function `profiled_user_ids()` (ids only).

**company_watches** (FR-028, FR-029, FR-034)
| Column | Type | Notes |
|---|---|---|
| company_id | uuid → companies | `unique(user_id, company_id)` |
| alerts_on | boolean default true | The bell (FR-094); no screen until Phase 8 |
| paused | boolean default false | A paused company is not read |

Built in Phase 6. The state of the board (last reading, error) is on `companies`. Later: `latest_signal` (Phase 8 radar).

### 4.3 Matching and the daily brief

Phase 7 (migrations `0007` and `0008`) added to **jobs**: `embedding vector(384)` (HNSW, cosine), `embedded_hash`, `embedded_with` (model and text version) and a
generated `search tsvector` (title weighted above description, GIN). All are optional until a job is indexed.

**profile_embeddings** (one per profile version; U): `profile_version_id` (PK), `user_id`, `embedding vector(384)`, `embedded_with`.

**job_scores**
| Column | Type | Null / default | Notes |
|---|---|---|---|
| job_id | uuid | not null → jobs | |
| profile_version_id | uuid | not null → profile_versions |
| input_hash | text | not null | The job's words and the owner's wishes; a change means scoring again |
| prompt_version | text | not null | |
| model | text | not null | Model that produced it |
| score_a, score_b | smallint | null | The two independent passes (FR-065) |
| score | smallint | null | Final 0–100; null while "AI score pending" |
| unsure | boolean | not null default false | No valid quoted reason (E-09) |
| reasons | jsonb | not null default `[]` | List of `{text, quote, quote_start, quote_end, verified}` |
| missing_skills | jsonb | not null default `[]` | |
| scored_at | timestamptz | null | |
Also `outside_rules` boolean (scored although a rule hides it). Index: `unique(user_id, job_id, profile_version_id, prompt_version)`, `(user_id, score)`, `(job_id)`. Built in Phase 7.

**user_job_states** (PK = `(user_id, job_id)`) (U)
| Column | Type | Notes |
|---|---|---|
| seen_at | timestamptz | |
| saved | boolean default false | |
| skipped | boolean default false | |
| skip_reason | text | From a short list or `other` (FR-048) |
| hidden | boolean default false | |
| hidden_by | text | `you` or `trust` (Phase 7 adds `rule:<id>`) |
| kept_despite_risky | boolean default false | "I know this company, keep it" (FR-058) |
| version, updated_at | int, timestamptz | Built in Phase 6; every change goes through history |

**eval_labels** (FR-069)
| Column | Type | Notes |
|---|---|---|
| job_id | uuid → jobs | `unique(user_id, job_id)` |
| label | text | `good`, `not_for_me`; changes go through history (built in Phase 7) |
| note | text | |

**eval_runs** (Phase 7; U): `kind`, `compared`, `agreed`, `passed` (empty while there are too few labels), `prompt_version`, `created_at`.

**trust_reports** (FR-059)
| Column | Type | Notes |
|---|---|---|
| job_id | uuid → jobs | |
| rule | text | The rule the owner says was wrong |
| note | text | |
| status | text default `open` | `open`, `test_added` |

**briefs** (FR-076 to FR-087; built in Phase 8, migration `0009`: `day`, `items [{job_id, score}]`, `stats`, `dismissed [{job_id, reason}]`, `made_at`, `version`, unique per user and day)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| brief_date | date | not null | `unique(user_id, brief_date)`; IST date |
| status | text | not null | `building`, `ready`, `failed` |
| top_job_ids | uuid[] | not null default `{}` | The "Strong matches today" (up to 5) |
| stats | jsonb | not null default `{}` | Jobs read, hidden by rules (the "N hidden" text), scored |
| ai_state | text | not null default `normal` | `normal`, `backup`, `pending`, `exhausted` |
| run_log_id | uuid | null → run_logs | |
| generated_at, pushed_at | timestamptz | null | |

### 4.4 Pipeline

**applications** (V) (FR-097 to FR-107)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| job_id | uuid | null → jobs | Null when the job is gone or added without one |
| company_id | uuid | null → companies | |
| company_name, role_title | text | not null | Snapshot so the card survives a deleted job |
| stage | text | not null | `saved`, `applied`, `interview`, `offer`, `closed` |
| close_reason | text | null | `rejected`, `withdrawn`, `ghosted`, `declined`, `other` |
| applied_at | timestamptz | null | Drives follow-up days (FR-109) |
| next_step_text | text | null | For example "Apply by Thu 22 Oct" |
| next_step_due | timestamptz | null | Red only if due today or tomorrow |
| linked_from_id | uuid | null → applications | Reapply (FR-100) |
| moved_by | text | not null default `you` | `you`, `gmail`, `agent` (for the "Moved by Gmail" tag) |
| likely_ghosted_at | timestamptz | null | Day 21 (FR-109) |
Indexes: `(user_id, stage)`, `(user_id, job_id)`, `(user_id, next_step_due)`.

**rounds** (V)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| application_id | uuid | not null → applications | |
| kind | text | not null | `hr`, `technical`, `managerial`, `system_design`, `other` |
| starts_at | timestamptz | null | Null if date unknown |
| tz | text | not null default `Asia/Kolkata` | Zone named in the invite (FR-219) |
| status | text | not null default `planned` | `planned`, `done`, `cancelled` |
| calendar_event_id | text | null | Google event id (D-023) |
| source | text | not null default `you` | `you`, `gmail` |

**notes** (V) (FR-167 to FR-170)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| application_id | uuid | null → applications | |
| body | text | not null | Plain text, max 10,000 characters |
| embedding | vector(384) | null | For search by meaning |
| search | tsvector | generated | |
Index: `gin(search)`, `hnsw(embedding)`, `(user_id, application_id)`.

**offers** (V) (FR-114 to FR-120)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| application_id | uuid | not null → applications | |
| fixed_inr, variable_inr, bonus_inr, joining_bonus_inr | bigint | fixed not null; others null | Per year (joining bonus once) |
| reply_by | date | not null | |
| notice_days | smallint | null | |
| location | text | null | |
| basic_pct | smallint | not null default 50 | Assumption stated on screen (FR-116) |
| state_code | text | not null default `MH` | For professional tax |
| pf_on_full_basic | boolean | not null default false | The switch |
| letter_file_id | uuid | null → files | |
| clauses | jsonb | null | `[{label, quote, why_ask}]` |

**follow_ups** (FR-108 to FR-113)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| application_id | uuid | not null → applications | |
| kind | text | not null | `nudge_1` (day 7), `nudge_2` (day 14), `ghosted` (day 21) |
| due_on | date | not null | |
| status | text | not null default `due` | `due`, `marked_sent`, `snoozed`, `replied`, `closed` |
| snoozed_until, marked_sent_at | timestamptz | null | |
| document_id | uuid | null → documents | The draft |
Index: `unique(application_id, kind)`, `(user_id, status, due_on)`.

### 4.5 Drafts, approvals and history

**documents** (V) (Studio, packs, resume versions; FR-128 to FR-139)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| kind | text | not null | `pack`, `resume_variant`, `cover_letter`, `follow_up`, `referral`, `recruiter_reply`, `manager_note`, `negotiation`, `interview_answer` |
| job_id, application_id, contact_id | uuid | null | What it is about |
| title | text | not null | |
| status | text | not null default `draft` | `draft`, `approved`, `marked_sent` |
| current_version | int | not null default 1 | |
| ai_state | text | null | `ok`, `pending` (Drafts pending) |

**document_versions**
| Column | Type | Null / default | Notes |
|---|---|---|---|
| document_id | uuid | not null → documents | `unique(document_id, version_no)` |
| version_no | int | not null | |
| body | jsonb | not null | Parts: bullets, note, answers, placeholders `[N]` |
| created_by | text | not null | `ai`, `you` |
| model | text | null | |
| checks | jsonb | null | Claim checks: `{claim, supported, fact_id}`, counts (FR-131) |
| placeholders | jsonb | not null default `[]` | Open blanks (FR-141) |

**proposals** (V) (the only way AI changes data)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| kind | text | not null | `move_application`, `add_round`, `reschedule_round`, `create_rule`, `profile_change`, `save_document`, … |
| target_type, target_id | text, uuid | null | The record to change |
| payload | jsonb | not null | The exact change |
| base_version | int | null | Version of the target when proposed; a mismatch marks it stale |
| status | text | not null default `pending` | `pending`, `approved`, `rejected`, `expired`, `applied`, `failed` |
| created_by | text | not null | `agent:<name>`, `gmail_rules`, `ask` |
| run_id | uuid | null → agent_runs | |
| decided_at | timestamptz | null | |
Index: `(user_id, status)`.

**events** (history; append only) (FR-099, FR-102, FR-138)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| occurred_at | timestamptz | not null default now() | |
| actor | text | not null | `you`, `gmail`, `agent:<name>`, `system` |
| action | text | not null | `application.moved`, `round.added`, `rule.created`, `profile.approved`, … |
| target_type, target_id | text, uuid | not null | |
| before, after | jsonb | null | Enough to restore (undo) |
| proposal_id | uuid | null → proposals | |
| undone_by | uuid | null → events | Set when undone |
| undo_of | uuid | null → events | This event is an undo of that one |
| note | text | null | Plain-words explanation shown on the card ("moved because the email said…") |
Rows are never updated except `undone_by`. Index: `(user_id, occurred_at desc)`, `(target_type, target_id)`.

**agent_runs** (D-038; FR-131 to FR-139)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| kind | text | not null | `pack`, `research`, `ask`, `radar`, `followups`, `scoring` |
| status | text | not null | `queued`, `running`, `waiting_approval`, `done`, `failed`, `cancelled` |
| input | jsonb | not null | |
| steps | jsonb | not null default `[]` | Tool calls: name, time, result summary (no personal text) |
| thread_id | text | null | LangGraph checkpoint thread (checkpoint tables are created by the library in schema `langgraph`) |
| tokens_in, tokens_out | int | not null default 0 | |
| started_at, finished_at | timestamptz | null | |
| error | text | null | |

**chats**, **chat_messages** (FR-159 to FR-166)
| Table | Column | Type | Notes |
|---|---|---|---|
| chats | title | text | |
| chats | last_used_at | timestamptz | Retention: delete after 30 days (FR-162) |
| chats | agent_run_id | uuid null | The paused run, if any |
| chat_messages | chat_id | uuid → chats on delete cascade | |
| chat_messages | role | text | `user`, `assistant` |
| chat_messages | parts | jsonb | Text, tool calls with sources and quotes, approval cards |
Index: `(chat_id, created_at)`.

### 4.6 Contacts, notifications, integrations

**contacts** (from the LinkedIn export; never sent to AI) (FR-171 to FR-177)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| full_name, company_name, title | text | not null / null / null | |
| company_id | uuid | null → companies | Matched by normalised name |
| connected_on | date | null | |
| profile_url | text | null | |
| asked_at, asked_note | timestamptz, text | null | Who was asked and when |
| import_file_id | uuid | null → files | |
There is **no email column** (FR-171). Index: `(user_id, company_id)`.

**notifications** (FR-092)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| kind | text | not null | `fresh_job`, `interview`, `follow_up`, `reply_by`, `ai_limits`, `source_down`, `run_failed`, `brief` |
| dedupe_key | text | not null | `unique(user_id, dedupe_key)`: the same event never notifies twice |
| title, body, url | text | not null / not null / null | No personal text beyond what the owner already sees |
| status | text | not null default `pending` | `pending`, `sent`, `held_quiet`, `capped`, `failed` |
| sent_at, read_at | timestamptz | null | |

**push_subscriptions**
| Column | Type | Notes |
|---|---|---|
| endpoint | text unique | |
| p256dh, auth | text | The browser's keys. `auth` is encrypted with the app key when one is set (D-068) |
| user_agent | text | |
| expired_at | timestamptz | Set when the push service says the subscription is gone (E-05) |

**mcp_tokens** (D-035; FR-178 to FR-183)
| Column | Type | Notes |
|---|---|---|
| name | text | |
| prefix | text | First characters shown in the list (`nxr_live_…`) |
| token_hash | text unique | SHA-256; the token is shown once |
| scopes | text[] | `read:jobs`, `read:pipeline`, `read:notes`, `read:brief`, `write:draft` |
| last_used_at, revoked_at | timestamptz | A revoked token stops working at once |

**mcp_calls** (no payload text)
| Column | Type | Notes |
|---|---|---|
| token_id | uuid → mcp_tokens | |
| tool | text | |
| status | text | `ok`, `denied`, `error` |
| duration_ms | int | |

**inbound_emails** (minimal fields; FR-188; built in Phase 12, migration `0013`)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| message_id | text | not null | `unique(user_id, message_id)`: replay does nothing (E-31) |
| sender_domain | text | not null | The domain only |
| subject | text | `''` | Cut to 200 characters; no body is stored |
| received_at | timestamptz | not null | |
| classification | text | `other` | `rejection`, `interview_invite`, `job_alert`, `recruiter_message`, `offer`, `other` |
| application_id | uuid | null → applications | |
| action | text | `ignored` | `auto_moved`, `proposed`, `job_added`, `needs_look`, `ignored` |
| event_id, proposal_id | uuid | null | What was done |
| candidates | jsonb | `[]` | The cards it could be about, when more than one |
| note | text | `''` | NxtRole's own words; never words from the email |
| handled | boolean | false | The owner has looked |
| expires_at | timestamptz | not null | 30 days (D-066); deleted by the morning run |

**integration_keys** (the Gmail script key; FR-184 to FR-187)
| Column | Type | Notes |
|---|---|---|
| kind | text | `gmail_script` |
| key_id | text unique | Public id sent with each request |
| secret_encrypted | text | The signing key must be readable to verify signatures, so it is **encrypted**, not hashed (exception to the "keys are hashed" rule, D-035) |
| last_seen_at, last_email_at, last_count | timestamptz, timestamptz, int | "Running · last run 6:10 AM · 2 job emails last time" |
| revoked_at | timestamptz | A new key revokes the old one |

The function `gmail_key(key_id)` returns the owner and the encrypted secret for a live key, before anyone is signed in.

**oauth_connections** (D-023, D-031)
| Column | Type | Notes |
|---|---|---|
| provider | text | `google_calendar`; `unique(user_id, provider)` |
| scopes | text[] | `calendar.events.owned` |
| refresh_token_encrypted | text | Encrypted with the app key; never logged or sent to AI |
| status | text | `connected`, `needs_reconnect` (disconnecting deletes the row) |
| problem, synced_at | text, timestamptz | What to show in Settings |

**calendar_events** (which event was made for which interview round)
| Column | Type | Notes |
|---|---|---|
| application_id | uuid → applications | Cascade |
| round_id | uuid | `unique(user_id, round_id)` |
| event_id | text | Google's id |
| fingerprint | text | A hash of what the event says, so it is changed only when needed |

**ai_usage** (PK = `(user_id, day, provider, model)`; built in Phase 5) (FR-198, D-033)
| Column | Type | Notes |
|---|---|---|
| day | date | IST day |
| requests, tokens_in, tokens_out, errors, rate_limited | int | Counts only, never text |

### 4.7 Preparation and learning

**research_briefs** (FR-148 to FR-158)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| kind | text | not null | `company`, `prep` |
| company_id | uuid | null → companies | |
| application_id | uuid | null → applications | |
| sections | jsonb | not null | Six prep sections or the company brief parts |
| sources | jsonb | not null | `[{url, title, fetched_at, kind}]`; every claim points at one (FR-151) |
| not_found | text[] | not null default `{}` | "Not found in any source" fields |
| generated_at, expires_at | timestamptz | not null | Expires after 7 days (FR-154) |

**interview_logs** (FR-124)
| Column | Type | Notes |
|---|---|---|
| application_id | uuid null → applications | |
| company_name, role_title | text | |
| interviewed_on | date | |
| round_kind | text | |
| outcome | text | `waiting`, `next_round`, `cleared`, `rejected` |
| questions | jsonb | `[{text, said, better_answer, resources, improve}]` |
| feedback_text | text | |

**mock_interviews**
| Column | Type | Notes |
|---|---|---|
| application_id | uuid null | |
| answers | jsonb | `[{question, answer, feedback}]` (text only, D-008) |

**learning_items** (FR-125)
| Column | Type | Notes |
|---|---|---|
| skill | text | `unique(user_id, skill)` |
| origin | text | `matches`, `resume`, `coach` |
| status | text | `planned`, `learning`, `done` |

**coach_reports** (FR-122)
| Column | Type | Notes |
|---|---|---|
| week_start | date | `unique(user_id, week_start)` |
| groups | jsonb | Counts and reply rates by group, `too_few` flags (computed in code) |
| one_change | jsonb | Wording by AI |
| suggested_rule_id | uuid null → rules | |

### 4.8 System queue (D-026)

**background_jobs** (`user_id` is nullable here: system jobs have none)
| Column | Type | Null / default | Notes |
|---|---|---|---|
| kind | text | not null | `score_batch`, `build_pack`, `research`, `ai_retry`, `export_data`, `delete_account`, `send_push`, `calendar_sync`, `cleanup`, `backup`, … |
| payload | jsonb | not null default `{}` | Ids only, never personal text |
| result | jsonb | null | Ids and counts only |
| state | text | not null default `queued` | `queued`, `running`, `done`, `failed`, `dead` |
| run_after | timestamptz | not null default now() | Backoff and the 15-minute AI retry |
| attempts, max_attempts | smallint | 0, 5 | |
| locked_by, locked_at | text, timestamptz | null | Worker id; stale locks (over 10 minutes) are reclaimed |
| dedupe_key | text | null | `unique where state in ('queued','running')`: a double tap makes one job (E-45) |
| last_error | text | null | |
| finished_at | timestamptz | null | |
Index: `(state, run_after)`. Taken with `select … for update skip locked`.

## 5. Indexes, constraints and retention

| Concern | Rule |
|---|---|
| Every **[user]** table | Index starting with `user_id`. Foreign keys to other **[user]** tables are checked to belong to the same user by a composite check in the repository and by a test (E-46). |
| Search | `gin(search)` on `jobs` and `notes`; `hnsw` (cosine) on `jobs.embedding` and `notes.embedding`. HNSW build settings are tuned in Phase 7. |
| Uniqueness that prevents duplicates | `jobs(source_id, external_id)`; `job_scores(user_id, job_id, profile_version_id, prompt_version)`; `inbound_emails(user_id, message_id)`; `notifications(user_id, dedupe_key)`; `follow_ups(application_id, kind)`; `briefs(user_id, brief_date)`. |
| Free database size | About 500 MB. Estimate for one user after a year: jobs 40,000 × 6 KB (text) ≈ 240 MB. **Too big**, so closed jobs older than 60 days and not saved or applied to are **trimmed to their metadata** (text removed, fingerprint kept) by the clean-up job. Embeddings are 384 × 4 bytes ≈ 1.5 KB each. This is verified with real data in Phase 6. |
| Retention (Appendix B; built in Phase 14) | Chats 30 days; `inbound_emails` 30 days (D-066); `events` kept while the account exists; unfinished uploads when their time is up; `idempotency_keys` 24 hours; `mcp_calls` 90 days; `agent_runs` 180 days; `ai_usage` 400 days; words of jobs closed 60 days and not saved or applied to. Migration `0015` adds the functions `delete_my_account`, `forget_old_records` and `trim_closed_jobs`. |
| Never stored | Plain passwords, plain tokens, email bodies, LinkedIn email addresses, audio. |

## 6. Row-level security (second layer of defence) (D-039)

Every **[user]** table has row-level security enabled with the policy `user_id = current_setting('app.user_id')::uuid`. The API connects as a normal role (not the owner,
not a superuser) and runs `set local app.user_id = '<id>'` at the start of every request's transaction. Repositories also filter by `user_id` in code, so a forgotten filter
still cannot leak rows. The read-only data tool for Ask NxtRole (NFR-SEC-09) uses a **separate role** that can only read allow-listed views, with the same policy, a statement
timeout and a row limit. Scheduled system work runs with a role allowed to set the user per job. Migrations run as the owner role. A test proves a query with the wrong
`app.user_id` returns no rows on every **[user]** table.

### Built in Phase 4

| Part | Detail |
|---|---|
| App database user | `nxtrole_app`: created by migration 0002 without a password; `setup-local` (or the owner, in production) gives it one. It owns nothing and cannot bypass row-level security |
| Rights | `users`: read and update. `refresh_tokens`, `idempotency_keys`: read, add, change, remove. `proposals`: read, add, change. `events`: read, add, and change only `undone_by` |
| Policy | On every table: `user_id` (or `users.id`) equals `NULLIF(current_setting('app.user_id', true), '')::uuid`. Unset means no rows |
| Before sign-in | Two functions run with the owner's rights and return only an id: `auth_user_id_for_email(text)` and `auth_user_id_for_token(text)` |
| Owner connection | `MIGRATION_DATABASE_URL`: migrations and the account commands only |

### Built in Phase 5 (migration `0004`)

| Table | The app user may |
|---|---|
| `files`, `background_jobs`, `rules` | read, add, change, remove |
| `profile_versions`, `search_preferences`, `ai_usage` | read, add, change |

Each has row-level security on `user_id`. `background_jobs` rows with no user (system work, Phase 8) are invisible to the app user.

### Built in Phase 6 (migration `0005`)


| Table | The app user may | Which rows |
|---|---|---|
| `sources` | read, change | all (shared) |
| `companies` | read, add, change | all (shared) |
| `jobs` | read, add, change (never delete) | shared jobs, and the user's own hand-added jobs |
| `job_sightings`, `trust_checks` | read, add, change | rows of a job the user can see |
| `job_contact_keys` | read, add, remove | rows of a job the user can see |
| `company_watches` | read, add, change, remove | own |
| `user_job_states`, `user_settings` | read, add, change | own |
| `trust_reports` | read, add | own |

The fetch signs in as nobody. Three functions (the third added by migration `0006`) run with the owner's rights and return ids only: `watched_company_ids()` (which boards to read),
`a_watching_user_id()` (who the AI call is counted for) and `job_adder_ids()` (whose hand-added jobs to check again, each then read signed in as that person).

### Built in Phase 15 (migration `0016`)

| Part | Detail |
|---|---|
| Public roles of the host | If the roles `anon` or `authenticated` exist (Supabase), all their rights on the schemas `public` and `langgraph` are removed, also for tables made later. The Data API is switched off as well |
| `last_scheduled_run()` | Runs with the owner's rights; returns the time the latest scheduled run finished, nothing else. For `/api/health/schedule` |
| Row-level security | On every table that holds data. The two version tables (`alembic_version`, `langgraph.checkpoint_migrations`) hold only version numbers |

## 7. Migrations (Alembic)

| Rule | Detail |
|---|---|
| One migration per change | Named `NNNN_what_it_does`. Reviewed like code. |
| Order | Phase 4 creates users, sessions, idempotency keys, proposals and events (D-050). Settings, files, background jobs and run logs are created by the first phase that uses them. Later phases add their tables (phase column in the mapping in `docs/API_DOCUMENTATION.md`). |
| Safe changes | **Expand then contract**: add the new column (nullable), deploy code that writes both, backfill, deploy code that reads the new one, then drop the old column in a later migration. |
| Downgrades | Every migration has a `downgrade`. Production data changes are never "downgraded"; a backup is taken first (FR-216). |
| Extensions | `vector` is created by migration `0001` (Phase 2, built). `citext` (and `pgcrypto` if needed) are added by the Phase 4 migration that creates `users`. |
| Seeds | Only configuration: `sources` (names, kinds, limits) and `tax_tables` (real published slabs with the source and date). **No sample jobs, users or companies** (golden rule 1). |
| Checks in CI | Migrations apply to an empty database; `alembic check` shows no drift between models and migrations; the RLS test runs. |

## 8. Table count and phases

| Phase | Tables added |
|---|---|
| 4 | users, refresh_tokens, idempotency_keys, proposals, events (built; D-050) |
| 5 | files, background_jobs, profile_versions, search_preferences, rules, ai_usage (built, D-053). `saved_answers` not built (KI-021); `user_settings` with the first setting that needs it |
| 6 | sources, companies, jobs, job_sightings, job_contact_keys, trust_checks, trust_reports, user_job_states, company_watches, user_settings (built, migrations 0005 and 0006) |
| 7 | job_scores, eval_labels (`rules` was created in Phase 5) |
| 8 | briefs, notifications, push_subscriptions, run_logs (`background_jobs` was created in Phase 5) |
| 9 | applications, rounds, notes, offers, tax_tables, follow_ups, coach_reports, interview_logs |
| 10 | documents, document_versions, agent_runs, research_briefs, mock_interviews, learning_items |
| 11 | chats, chat_messages, contacts, mcp_tokens, mcp_calls |
| 12 | inbound_emails, integration_keys, oauth_connections, calendar_events (migration `0013`) |
| 13 | companies: `signal_kind`, `signal_title`, `signal_url`, `signal_on`, `signals_checked_at`, `careers_hash` (migration `0014`) |

Total: 9 + 4 + 9 + 3 + 3 + 8 + 6 + 5 + 3 = **50 tables** (8 global, 42 per-user or system), plus the LangGraph checkpoint tables the library creates in its own schema.

### Built in Phase 11 (migration `0012`)

| Table | Holds |
|---|---|
| `chats`, `chat_messages` | A conversation: words, tool steps, sources, status, the proposal of a suggestion |
| `note_chunks` | Pieces of notes with their vectors; rebuilt from the notes, never the source of truth |
| `contacts` | Name, company, title, date connected, profile link, who was asked, a draft; **no email column** |
| `mcp_tokens` | Name, prefix, SHA-256 hash, scopes, revoked time (no delete right) |
| `mcp_calls` | Tool, status, duration: never the words |

- `documents.kind` also allows `note`. Function `mcp_token_owner(hash)` returns the owner and scopes of a live token. All new tables have row-level
  security. The planned `contacts.company_id` was not needed (matching is by name, always current).

### Built in Phase 10 (migration `0011`)

| Table | Holds | Notes |
|---|---|---|
| `documents` | One draft: `kind` (pack, resume, cover_letter, referral, recruiter_reply, manager_note, negotiation), job or application, `status` (making, draft, approved, sent, failed), `tone`, shown version, run, `removed` | One live pack per job (partial unique index) |
| `document_versions` | Each version's `body`, `checks`, `made_by` (ai or you), model | Never changed; Undo moves the pointer |
| `company_briefs` | Public facts about a company, sources, tool calls, when made | Shared: any signed-in user may read and refresh |
| `mock_interviews` | Questions, typed answers, feedback | |
| `prepare_plans` | Sections read and predicted questions for an application | |

- `agent_runs` also allows kinds `pack` and `research` and statuses `queued`, `waiting_approval`, `cancelled`; new columns `input`, `steps`,
  `tokens`, `claimed_at`. `user_settings.agents`.
- Schema `langgraph`: the library's checkpoint tables, with row-level security through the owning run, deleted with it by a trigger.
- The planned `research_briefs` table became `company_briefs` plus `prepare_plans`; learning items are `tasks` (Phase 9).

### Built in Phase 9 (migration `0010`)

- `applications` gains `closed_reason`, `replied_at`, `stage_at`, `notes`, `rounds` (JSON list), `offer` (JSON), `followup` (JSON), `profile_version`,
  `reapply_of_id`, `removed`; one open card per job (partial unique index). The planned `rounds`, `notes` and `offers` tables are not used (D-063).
- `follow_up_drafts` (one per application and nudge), `offer_letters` (redacted words, clauses, questions), `interview_logs`, `interview_questions`,
  `tasks` (coach and learning to-dos), `coach_advice` (the week's wording and the hash of its numbers).
- `notifications` also allows `follow_up`, `interview`, `offer`; `active_user_ids()` includes anyone with an open application. Tax tables are files,
  not a table.
- All new tables have row-level security.

### Built in Phase 8 (migration `0009`)

- `agent_runs` (one per scheduled run and user: `kind`, `status`, `counts`, `problem`, `finished_at`). The planned `run_logs` table was not needed.
- `briefs`, `applications` (minimal: `stage`, `applied_at`, one per job; Phase 9 adds the rest), `push_subscriptions` (with the sign-in `session_family`),
  `notifications` (unique `dedupe_key`; `new_job`, `brief`, `ai_limits`, `run_failed`).
- `user_settings.alerts`; `sources.last_run_jobs`, `last_run_errors`; function `active_user_ids()` (ids only).
- All new tables have row-level security: each person's own rows.
