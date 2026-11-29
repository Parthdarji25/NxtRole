# Learning log

One entry per task: what was built, the key idea in plain words, and one interview question with a short answer.
Newest entry last. Read it before an interview: it is your own record of why NxtRole is built the way it is.

---

## Entry 1 · Phase 0 · What a PRD is (and why we wrote one before any code)

**What was built.** `docs/PRD.md`: the Product Requirements Document for NxtRole. It says who the product is for, which problems it solves,
the journeys a person follows, 220 numbered requirements (FR-001 to FR-220), how well it must work (non-functional requirements), what is in
and out of the first release, how success is measured, and what could go wrong. No code was written.

**Key concept: a PRD.** A PRD is a written agreement about *what* to build and *why*, before deciding *how*. It is the document that every later
phase checks its work against. If the PRD is vague, every phase argues about what "done" means. If it is precise, "done" is a test that passes.

**1. What are we building?** A document of requirements, journeys and decisions.
**2. Why do we need it?** Code is expensive to change. A wrong idea costs a sentence to fix in a document and weeks to fix in code. The PRD also
catches contradictions early: in Phase 0 we found 11 more mock conflicts than the roadmap listed (for example mocks that read LinkedIn, which
our own rule forbids).
**3. Which technology, and why?** Plain Markdown (readable anywhere, tracked by git like code) and Mermaid for small diagrams. No special tool.
**4. How does it work?** Each requirement has an ID, a priority (MVP or Later), a screen or background job that delivers it, and where it helps,
a Given / When / Then test. A traceability table proves every screen has requirements and every requirement has a screen or job.
**5. How does it connect to the rest of NxtRole?** Phase 1 turns it into architecture and a database schema. Phases 2 to 16 build against it.
Phase 13 uses it to design the test suite. The decisions behind it live in `docs/DECISIONS.md`.
**6. What should I understand as a founder?** You decide *what and why*; engineering decides *how*. A decision you make once, in writing, saves
you from re-deciding it in every phase. "MVP" is about scope, not quality: the first release is small but must be correct.

**Four terms from this task**
- *User journey*: the steps one person takes to reach a goal, naming each screen they use (for example "morning: open Today, open a job, apply").
- *MVP scope*: the smallest set of features that makes the product genuinely useful. Everything else is "Later".
- *Non-functional requirement*: how well it must work (speed, security, privacy, accessibility), not what it does.
- *Traceability*: a table showing that each requirement links to a screen or job, so nothing is promised without being built, and nothing is built without a reason.

**Interview question.** "How do you decide what goes into the first release of a product, and how do you stop scope from growing?"
**Short answer.** Start from the user's main journeys and the smallest set of features that completes them. Write every feature as a testable
requirement with a priority. Anything that is not on a main journey becomes "Later" and is recorded as a decision with its reason (we did this for
jobs abroad, voice, `.docx` export and Telegram). Scope changes only through a new recorded decision, never silently.

---

## Entry 2 · Phase 0 · Decision records

**What was built.** `docs/DECISIONS.md`: 23 short records (D-001 to D-023). Each says the date, the decision, why, and what else was considered.

**Key concept: a decision record** (also called an architecture decision record, or ADR). It captures *why* a choice was made at the time. Code
shows what the system does; it cannot show what was rejected or what constraint forced the choice. Six months later, "why did we not use Google
sign-in?" has a one-line answer instead of a debate.

**Why it matters for you.** A decision is never edited to change its meaning. If you change your mind, a new record says which one it replaces.
That keeps the history honest. Two examples from this phase: D-004 (cards may be auto-moved by code rules for clear rejections or interview invites,
with undo) is a deliberate, narrow exception to "AI suggests, I approve"; D-023 records that you chose the full Google Calendar connection even
though a smaller option was recommended, with the extra security work written down.

**Interview question.** "Tell me about a technical decision you made and what you gave up."
**Short answer.** Name the decision (for example email and password with our own tokens instead of Google sign-in), the constraint (free hosting, no
email service, wanting full control and learning), what was given up (no "forgot password by email", so a recovery method must be designed), and
how it was recorded so the trade-off stays visible.


---

## Entry 3 · Phase 1 · Architecture

**What was built.** `docs/ARCHITECTURE.md` and `docs/TECH_STACK.md`: how the pieces fit (web app, API, worker, database, AI gateway), six diagrams, the folder layout, and the checked stack with real versions.

**Key concept: architecture.** The big shape of the system: which parts exist, what each is responsible for, and how they talk. It is the answer to "where does this code go?" before there is any code.

1. **What are we building?** A plan for two programs (`web/`, `api/`) and a background worker sharing one PostgreSQL database.
2. **Why?** Free hosting has hard limits (a request body of 4.5 MB, short requests, a monthly allowance of scheduler minutes). Finding them now cost one document; finding them in Phase 8 would have cost a rewrite. Phase 1 also found that LiteLLM was compromised twice this year, Cerebras stopped being free, and arq stopped being developed, so those three were replaced.
3. **Which technology and why?** FastAPI for the API (types check every request), Next.js for screens, PostgreSQL for everything (data, search and AI memory in one place), a small queue table instead of an extra library.
4. **How does it work?** Layers: router (HTTP) → service (rules) → repository (SQL). Slow work becomes a row in a queue table, so a closed tab loses nothing.
5. **How does it connect?** Every later phase builds one slice of this plan; the traceability table proves each requirement has a place in it.
6. **As a founder:** an architecture decision is cheap to change on paper and expensive in code. The "what changed and why" table in `docs/TECH_STACK.md` shows how verification protects you.

**Interview question.** "Why did you not use library X?" **Answer.** For the AI layer I verified the dependency first and found it had two compromised releases in one year, so I wrote a thin gateway (about 150 lines) on the provider's official client. It also gave me one place for redaction, retries and budgets.

---

## Entry 4 · Phase 1 · Database schema and migrations

**What was built.** `docs/DATABASE_SCHEMA.md`: 50 tables, entity diagrams, indexes, retention rules, row-level security.

**Key concepts.** A **schema** is the list of tables and columns the database holds and the rules between them (this column is required, this one points at another table). A **migration** is a small versioned file that changes the schema one step (add a column). Alembic runs them in order, so every database, yours or production, ends up identical, and a change can be reviewed like code.

**Why two sides (global and per-user).** A job posting is the same fact for everyone, so it is stored once; what you think of it (score, saved, notes) is yours, with a `user_id`. That keeps personal data in tables that can be exported or deleted in one step.

**Row-level security** is a rule inside PostgreSQL: "this connection may see only rows where `user_id` equals mine". Even if the code forgets a filter, another person's rows cannot leak.

**Expand then contract.** To rename a column safely: add the new one, write to both, move readers over, then drop the old one in a later migration.

**Interview question.** "How do you change a database schema with no downtime?" **Answer.** In small backward-compatible steps (expand, migrate, contract), each as a versioned migration tested on an empty database and on a copy of real data, with a backup taken first.

---

## Entry 5 · Phase 1 · The API contract

**What was built.** `docs/API_DOCUMENTATION.md`: conventions, 150 endpoints, 16 background jobs and commands, and a table that traces all 220 requirements to tables, endpoints, screens and phases.

**Key concept: an API.** A menu of requests one program can make to another. The web app never touches the database; it asks the API, which checks who you are, applies the rules and answers in a fixed shape. A **contract** written first means the screen and the server can be built independently and then tested against the same document.

**Ideas worth knowing:** one error shape everywhere; cursor pagination for long lists; an **idempotency key** so a double tap creates one record; a **version number** so two tabs cannot silently overwrite each other (the second gets a 409); **202 Accepted** for slow work with progress read from the database.

**Interview question.** "How do you make a POST safe to retry?" **Answer.** The client sends an `Idempotency-Key`; the server stores the first response under that key for a day and replays it for a repeat, and rejects the same key with a different body.

---

## Entry 6 · Phase 1 · Threat model

**What was built.** `docs/SECURITY.md`: assets, actors, trust boundaries, numbered threats with a control and a test for each, mapped to the OWASP lists.

**Key concept: a threat model.** A written list of who might attack, what they want, how, and what stops them, made before building so each control answers a named threat and each threat has a test. Method: name the asset, draw the trust boundary, list how it breaks (spoofing, tampering, leaking, denying, escalating), then decide the control.

**A token** is a small proof of identity the server hands out after sign-in. Ours: a 15-minute access token kept in memory, and a 7-day refresh token that is rotated on every use; if an old one is ever replayed, the whole family is revoked because that means it was stolen.

**New for AI apps:** text from job posts and emails can contain instructions aimed at the model (prompt injection). We treat all outside text as data, verify quotes in code, give models no tools that write, and allow only proposals the owner approves.

**Interview question.** "How do you protect an LLM agent from prompt injection?" **Answer.** Assume it will happen: separate instructions from untrusted data, validate output against a schema, verify claims in code, give the agent least-privilege tools with no direct write or send ability, and require human approval for any change.


---

## Entry 7 · Phase 2 · Docker and containers

**What was built.** `docker-compose.yml` runs PostgreSQL (with pgvector) and Redis on your laptop, using Docker Engine inside Ubuntu on WSL 2.

**Key concept: a container** is a sealed box holding one program and everything it needs, started from a ready-made **image**. **Docker** runs containers; **Compose** starts several from one file. Data lives in a **volume**, so stopping a container keeps your data (`down`), while `down -v` deletes it.

**Why not install PostgreSQL directly?** The same image runs on your laptop and in CI, one command starts both services, and removing them leaves Windows clean. Ports are bound to `127.0.0.1`, so only your computer can reach them.

**A lesson from this task.** We first planned Docker Desktop. Reading its requirements showed Windows 10 Home is not a listed edition, so the plan changed (D-041). Check requirements before you rely on a tool.

**Interview question.** "What is the difference between an image and a container?" **Answer.** An image is the read-only template; a container is a running instance of it, with its own writable layer. Volumes keep data beyond the container's life.

---

## Entry 8 · Phase 2 · Environment variables and configuration

**What was built.** `api/app/config.py`, three `.env.example` files, and `check-config`.

**Key concept: an environment variable** is a named value given to a program from outside its code, such as `DATABASE_URL`. The same code runs on your laptop and in production with different values, and secrets never enter git. A `.env` file is a convenient local list of them.

**How ours works.** One module reads every setting. If one is missing or wrong, the program stops with a message that names it and never prints its value. Passwords use a "secret" type, so printing the settings shows stars.

**Interview question.** "How do you handle secrets in a project?" **Answer.** Outside the code in environment variables or a secret store, templates with names only in git, `.env` ignored, a secret scanner before commits and in CI, redaction in logs, and rotation if one leaks.

---

## Entry 9 · Phase 2 · The API skeleton, health checks and migrations

**What was built.** A FastAPI app with one error shape, JSON logs with a request id, health routes, and the first Alembic migration.

**Key concepts.** A **migration** is a versioned file that changes the database one step; `0001` switches on the `vector` extension, and `downgrade` reverses it. A **liveness** check (`/health`) says the program runs; a **readiness** check (`/api/health/ready`) says it can reach what it needs, and returns **503** when it cannot. The app does not connect at start-up, so a slow database cannot cause a crash loop.

**A real bug we avoided.** The database driver cannot use Windows' default event loop (the engine that juggles many tasks at once), so `app/core/loop.py` picks the other one. Reading the library's code before writing ours found it.

**Interview question.** "Why separate liveness and readiness?" **Answer.** A platform restarts a program that is not alive, but should only stop sending it traffic when it is not ready. Restarting cannot fix a database that is down.

---

## Entry 10 · Phase 2 · Tests

**What was built.** 32 API tests (25 need nothing running, 7 use real PostgreSQL and Redis), 4 component tests and 2 browser tests.

**Key concepts.** A **unit** test checks a small piece; an **integration** test checks pieces together with the real database; an **end-to-end** test drives a real browser the way you would. A **fixture** is prepared setup a test asks for. Our integration tests empty their database, so they refuse to run unless its name ends in `_test`.

**Interview question.** "Why not mock the database in integration tests?" **Answer.** A mock only repeats your assumptions. Real constraints, migrations, drivers and timeouts are exactly where bugs hide.

---

## Entry 11 · Phase 2 · Linters, pre-commit and CI

**What was built.** Ruff and mypy for Python; ESLint, Prettier and TypeScript checks for the web; pre-commit hooks with a secret scanner; a GitHub Actions workflow and Dependabot.

**Key concepts.** A **linter** reads code without running it and flags likely mistakes; a **formatter** fixes layout; a **type checker** verifies that values are used as their declared types. A **pre-commit hook** runs checks before git saves a commit. **CI** (continuous integration) runs all checks on a clean machine after every push, so "works on my laptop" is not enough. Its first results are still to be checked (KI-006).

**Supply chain.** Dependencies are locked to exact versions, new releases wait 7 days, and CI actions are pinned to a commit hash.

**Interview question.** "What do you put in a CI pipeline for a small project?" **Answer.** Install from the lockfile, lint, type check, tests against real services, build, a browser smoke test, a dependency audit and a secret scan, with least-privilege permissions.

---

## Entry 12 · Phase 3 · Design tokens and themes

**What was built.** `tokens.css` mapped to Tailwind classes, light and dark themes, and a test for readable colours.

**Key concept: a design token** is a named design value, such as `--ink` for the main text colour. Screens use the name, never the number. Dark mode changes the values behind the names in one place, and every screen follows.

**How the theme avoids a "flash".** A tiny script runs before the page is drawn, reads your saved choice (or your system setting) and writes `data-theme` on the page. Without it, a dark-mode user would see white for a moment.

**Interview question.** "How would you add dark mode to a web app?" **Answer.** Colours as CSS variables, a second set under an attribute or media query, a small early script to apply the saved choice before first paint, and contrast checks for both sets.

---

## Entry 13 · Phase 3 · Components and props

**What was built.** Buttons, fields, switches, tabs, drawers, badges and states in `web/src/components/`, and a showroom at `/design`.

**Key concepts.** A **component** is a function that returns a piece of screen. **Props** are its inputs: `<Button variant="primary" loading>`. We use **Radix** for the hard parts of dialogs and menus (keyboard, focus, screen readers) and write the looks ourselves.

**Why it matters to a founder.** Change a button once and every screen changes. New screens become cheaper and look consistent.

**Interview question.** "When do you use a library for UI parts?" **Answer.** When the behaviour is hard to get right (focus, keyboard, screen readers), such as dialogs and menus. Simple visual parts can be written directly.

---

## Entry 14 · Phase 3 · Responsive layout and routes

**What was built.** A side menu for wide screens (icons only on mid-size ones), a bottom tab bar for phones, and one folder per screen.

**Key concepts.** A **route** is an address such as `/jobs`; in Next.js the folder name makes it. A **layout** wraps many routes (the menus are written once). **Responsive** means the same page rearranges by width: our line is 768 px. **Server components** are drawn on the server; only parts that react to you (marked `"use client"`) send code to the browser.

**Interview question.** "How do you support phones and desktops?" **Answer.** One code base with breakpoints: start from the phone layout, add rules for wider screens, and test the sizes in between, including 200% zoom.

---

## Entry 15 · Phase 3 · Empty, loading and error states

**What was built.** Placeholders while loading, a "what to do next" message for every empty screen, an error with Retry, an offline notice and a 404 page.

**Key concept: every screen has four states** (loading, empty, error, success). Designing only success is why apps show blank pages. NxtRole never fills an empty screen with sample data.

**Interview question.** "What is a skeleton screen?" **Answer.** Grey shapes where content will appear. It shows that something is happening and stops the page jumping when data arrives.

---

## Entry 16 · Phase 3 · Accessibility and visual tests

**What was built.** Automatic accessibility checks on every screen, keyboard and zoom tests, and 112 approved screen pictures.

**Key concepts.** **Accessibility** means people can use the app with a keyboard, a screen reader, zoom or reduced motion. **Contrast ratio** measures how readable text is; 4.5:1 is the minimum for normal text. A **visual test** compares a new screenshot with an approved one and fails on a difference.

**What the tests caught.** Links marked by colour alone on the sign-in page, and a landing header wider than a 320 px phone. Looking at the pictures beside the mocks caught more: the phone header, the setup screen and the safety numbers did not match.

**Interview question.** "Are automated accessibility checks enough?" **Answer.** No. They find a part of the problems (labels, contrast, structure). Keyboard and screen-reader use still need a person.

---

## Entry 17 · Phase 4 · A limited database user and row-level security

**What was built.** The API now connects to the database as a user that owns nothing, and the database itself hides other people's rows. `setup-local` prepares this on your laptop.

**Key concepts.** **Least privilege** means each program gets only the rights it needs. **Row-level security** is a rule inside the database: "show a row only if it belongs to the current user". Your code also filters by user; the database rule catches the day someone forgets.

**Interview question.** "How do you stop one user reading another's data?" **Answer.** Take the user from the verified token, filter every query by it, enforce it again in the database, answer "not found" for other ids, and test it on every table and route.

---

## Entry 18 · Phase 4 · Hashing is not encryption

**What was built.** Passwords and recovery codes are stored as Argon2id hashes; refresh tokens as SHA-256 hashes.

**Key concepts.** **Encryption** is reversible with a key. **Hashing** is one-way: you can check a guess but not recover the original. Passwords use a deliberately **slow** hash with a random **salt** (so equal passwords look different). A long random token needs only a fast hash, because it cannot be guessed.

**Interview question.** "Why not encrypt passwords?" **Answer.** Whoever gets the key gets every password. A slow salted hash leaves an attacker guessing one at a time.

---

## Entry 19 · Phase 4 · Access tokens, refresh tokens and cookies

**What was built.** Sign-in returns a 15-minute access token and a 7-day refresh cookie; the app renews the first with the second.

**Key concepts.** A **JWT** is a signed note: readable by anyone, changeable by nobody without the secret. The **access token** lives in memory, so it disappears with the tab. The **refresh token** is in an `HttpOnly` cookie that scripts cannot read, and it is replaced on every use (**rotation**). If an old one returns later, someone copied it, so the whole sign-in ends.

**Interview question.** "Where do you keep tokens in a web app?" **Answer.** The short-lived one in memory; the long-lived one in an HttpOnly, Secure, SameSite cookie limited to the refresh path, with rotation and reuse detection.

---

## Entry 20 · Phase 4 · Authentication, authorization and CSRF

**Key concepts.** **Authentication** asks "who are you?" (sign-in). **Authorization** asks "may you do this?" (is this your record?). **CSRF** (cross-site request forgery) is another website making your browser send your cookie. We block it with `SameSite=Strict`, a cookie only for `/api/auth`, and a custom header that other sites cannot add.

**Interview question.** "Does a bearer token in a header need CSRF protection?" **Answer.** No: the browser never adds it by itself. Cookies are added automatically, so cookie-based actions need protection.

---

## Entry 21 · Phase 4 · Proposals, history, undo and optimistic locking

**What was built.** One engine: a proposal waits for approval; applying a change writes a history row in the same transaction; undo writes the reverse. Your name is the first thing that uses it.

**Key concepts.** A **transaction** saves several changes together or none. **Optimistic locking**: every record has a version number, and a change based on an old version is refused instead of overwriting. **Idempotency**: repeating a request does not do it twice.

**Interview question.** "Two tabs edit the same record. What happens?" **Answer.** Each sends the version it read; the second no longer matches and gets "conflict, reload".

---

## Entry 22 · Phase 4 · Sign-in in the browser, and testing it

**What was built.** The sign-in state, one shared token refresh, tab syncing, the screen guard, and browser tests on a throw-away database.

**Key concepts.** **Single-flight**: many callers share one request. **BroadcastChannel** lets tabs of one site talk. A screen guard in the browser is for comfort; the **API is the real lock**. To trust a test, break the code on purpose once and watch it fail: we did that for four safety rules.

**Interview question.** "How do you handle an expired access token?" **Answer.** The API answers with a specific code; the client refreshes once, shared by all waiting requests, then retries each once.

---

## Entry 23 · Phase 5 · One gateway for every AI call

**What was built.** A single function that every AI call goes through: it checks the privacy locks, hides identity, watches the free limits, calls Groq, checks the answer and counts usage.

**Key concepts.** An **LLM** (large language model) predicts text; it does not look things up. A **token** is a piece of a word, and limits and prices are counted in tokens. **Temperature** is how much the model varies: we use 0.2, nearly the same answer each time. A **gateway** is one doorway, so each safety rule is written once.

**Interview question.** "Why not call the AI provider directly where you need it?" **Answer.** Limits, privacy, retries and logging would be repeated and one would be forgotten; one gateway enforces them all and can be tested.

---

## Entry 24 · Phase 5 · Hiding identity before AI reads anything

**What was built.** Code that replaces your name, email, phone, links and address with markers such as `[EMAIL_1]`, shows you the list first, and refuses the call if anything is left.

**Key concepts.** **Data minimisation**: send only what the task needs. A **regular expression** finds shapes such as phone numbers; it cannot know your name, so you confirm it. **Fail closed**: when unsure, stop.

**Interview question.** "How do you protect personal data when using a third-party model?" **Answer.** Redact before sending, verify nothing is left, choose a provider that does not train on inputs, turn off retention, and never log prompts.

---

## Entry 25 · Phase 5 · Typed answers, and checking them against the source

**What was built.** The model must answer in a fixed shape. Each fact comes with the words it came from, and code drops any fact whose words are not in your resume.

**Key concepts.** **Structured output**: the provider is made to produce JSON that matches a schema; Pydantic checks it again. A **hallucination** is a confident invention. A shape check proves the form, not the truth: the **quote check** is what tests the truth.

**Interview question.** "How do you stop an AI from inventing resume facts?" **Answer.** Ask for an exact quote per fact, verify it in code (including numbers and names), drop what fails, and let the person approve the rest.

---

## Entry 26 · Phase 5 · Prompt injection

**What was built.** Your resume is placed between tags with an instruction to treat it as data, and the answer can only become a suggestion.

**Key concepts.** **Prompt injection**: text inside a document says "ignore your instructions". No wording stops it for certain, so the real protection is that the model **cannot act**: no tools that write, a strict answer shape, checked quotes and your approval.

**Interview question.** "Can you prevent prompt injection completely?" **Answer.** No. Reduce it with clear separation, and limit the damage: least privilege, validation and human approval.

---

## Entry 27 · Phase 5 · Free limits, pacing and backup models

**What was built.** A counter per model per minute and per day, a short wait when the minute is full, a backup model when a model is limited, and a job that waits when all are.

**Key concepts.** **Rate limit**: how much you may ask in a time window; going over answers `429`. A **fallback chain** tries the next model. **Idempotent retry**: trying again does not create a second result.

**Interview question.** "What happens when your AI provider is rate limited?" **Answer.** Pace requests in advance, fall back to another model, and if none is available keep the work queued and say when to try again.

---

## Entry 28 · Phase 5 · Recorded answers (cassettes)

**What was built.** A way to record a real AI answer once and replay it in tests, plus stand-ins that simulate failures.

**Key concepts.** A **cassette** is a saved request and answer. It makes tests fast, free and repeatable, and needs no network or key. A **test double** is any stand-in for a real service. Recordings prove how we handle that answer, not that the model will answer well today: that is what evaluation sets are for.

**Interview question.** "How do you test code that calls an AI model?" **Answer.** Keep the call behind one interface, replay recorded answers and simulate errors in tests, and measure quality separately with an evaluation set.

---

## Entry 29 · Phase 5 · Accepting a file safely

**What was built.** Upload through a one-file pass, a check of the real contents, text from PDF and Word, and clear messages for scanned or locked files.

**Key concepts.** **Magic bytes**: the first bytes show a file's real kind; the name can lie. A **signed URL** (a pass) gives permission for one action for a short time. A **hash** such as SHA-256 is a fingerprint that finds the same file twice.

**Interview question.** "How would you accept file uploads from users?" **Answer.** Limit size, check contents not names, store privately under server-made paths, parse with limits, and never serve the file from a public address.

---

## Entry 30 · Phase 5 · Work that takes a while

**What was built.** Reading a resume is saved as a job, runs after the answer is sent, and the screen asks every 2 seconds how it is going.

**Key concepts.** A **background job** is work recorded in the database and done outside the request. `202 Accepted` means "I will do it". **Polling** is asking repeatedly. Ask what happens if the process dies between saving and starting: while connecting the screens we found a job that would have waited forever, and fixed it.

**Interview question.** "Your server restarts during a long task. What happens?" **Answer.** The job is a stored record with a state and a time; a stale one is detected and can be retried, so nothing is lost or done twice.

---

## Entry 31 · Phase 5 · Connecting screens

**What was built.** Screen parts that only show what they are given, containers that talk to the API, Undo for each change, and browser tests that upload a file and approve facts.

**Key concepts.** **Server state** (what the database holds, cached by TanStack Query) and **local state** (what you are in the middle of) are kept apart. After a change, the cache is **invalidated** so the screen reads the truth.

**Interview question.** "Where does state belong in a web app?" **Answer.** Keep server data in a cache that can be refreshed, keep only unfinished input locally, and derive what you can instead of storing it twice.

---

## Entry 32 · Phase 6 · Shared data and private data in one database

**What was built.** Ten tables for sources, companies, jobs, trust results and your choices. A job from a company board is stored once for everyone; a job you add by hand is visible only to you.

**Key concepts.** A **global** table holds facts that are the same for everybody. **Row-level security** can say more than "your own rows": the rule on `jobs` is "shared, or yours". The tables that belong to a job (sightings, contact fingerprints, trust results) have the rule "visible if you can see the job", so privacy follows automatically. **Least privilege**: the app may not delete a job, because closed jobs are kept.

**Interview question.** "How would you keep some rows of a shared table private?" **Answer.** Mark the owner on the row, let the database policy allow rows with no owner or the current user, make child tables depend on the parent's policy, and test it as the limited database user.

---

## Entry 33 · Phase 6 · Adapters, and being a polite visitor

**What was built.** One small adapter each for Greenhouse, Lever and Ashby, and one client that calls them: at most one request a second, with a time limit and three tries.

**Key concepts.** An **adapter** turns one outside format into ours, so the rest of the app never sees the difference. A **rate limit** answer (429) often says how long to wait. **Backoff** means waiting longer after each failed try.

**Interview question.** "An API you depend on starts failing. What does your system do?" **Answer.** Time out, retry a few times with growing waits, respect the provider's wait header, report that source as paused, and carry on with the others.

---

## Entry 34 · Phase 6 · Opening a link someone else gave you

**What was built.** A page reader that refuses private addresses, checks every redirect and connects to exactly the address it checked.

**Key concepts.** **SSRF** (server-side request forgery): a link tricks your server into reading its own network, such as a cloud's secret address. Checking the name is not enough: a name can point anywhere, and can change between the check and the connection, so we look it up ourselves and connect to that result while still verifying the certificate for the name.

**Interview question.** "How do you safely fetch a user's URL?" **Answer.** Allow https only, resolve the name, refuse non-public addresses, pin the connection to the checked address, re-check redirects, and limit size, time and content type.

---

## Entry 35 · Phase 6 · Cleaning messy text without guessing

**What was built.** Plain text from HTML, salary in rupees a year, one name per city, experience and notice period.

**Key concepts.** A rule that reads too much is worse than one that reads nothing: "loans from ₹50,000 to ₹5 Lakh" is not a salary, so pay must come with a word like CTC or a period like "per month". We tested the rules on real posts and on whole live boards.

**Interview question.** "How do you parse messy real-world text?" **Answer.** Collect real examples, require context, return "unknown" when unsure, keep the original wording, and add a test for every mistake found.

---

## Entry 36 · Phase 6 · The same job twice

**What was built.** A fingerprint of company, title and city; every id a job was listed under; reposts and closed jobs.

**Key concepts.** **Idempotent** saving: running the fetch twice changes nothing. A **fingerprint** (a hash) answers "have I seen this?". A job is called closed only after two checks miss it, and a failed check closes nothing. A database **advisory lock** stops two runs saving one board together.

**Interview question.** "How would you deduplicate records from several sources?" **Answer.** Normalise the fields that identify a thing, hash them, keep each source's id as a sighting of one record, and treat "missing" cautiously.

---

## Entry 37 · Phase 6 · Rules in code, one opinion from AI

**What was built.** Nine trust rules with the sentence or fact behind each, and one AI check for vague descriptions.

**Key concepts.** **False positive**: flagging something harmless. Real posts mention security deposits, bonds and WhatsApp as work, so a rule looks for a whole pattern such as being told to pay, and ignores warnings like "we never ask for a fee". Code rules are repeatable and explainable; AI is used only where judgement is needed, never to call a job a scam.

**Interview question.** "Why not let the AI decide whether a job is a scam?" **Answer.** Rules are consistent, free, testable and show evidence; a model can be wrong or be steered by text in the post, so it only adds one limited signal.

## Entry 38 · Phase 6 · Finding a company's job board

**What was built.** "Find their job feed": from an address, a careers page or just a name, NxtRole looks for the company's public board, shows sample job titles and adds it only when you agree. Routes for watching, listing and checking jobs.

**Key concepts.** An **endpoint** (or route) is one address of the API that does one thing. A **background task** runs after the answer is sent, so you are not kept waiting while 200 jobs are read. A **cursor** marks where a page of a list ended, so the next page starts there even if new jobs arrived.

**Interview question.** "Why page with a cursor instead of page numbers?" **Answer.** New rows shift page numbers, so items repeat or go missing; a cursor points at the last item seen and stays correct.

## Entry 39 · Phase 6 · Showing screens before connecting them

**What was built.** The Jobs screens with made-up values in a temporary preview page, pictured on desktop and phone, then deleted after approval.

**Key concepts.** A **view** only draws what it is given; a **container** fetches the data and hands it to the view. Keeping them apart lets a screen be judged before it is wired, and tested without a server. Pictures also catch bugs tests miss: the desktop job list had collapsed to zero width.

**Interview question.** "Why separate components that fetch from components that display?" **Answer.** The display part can be reused and tested with any data, and loading and error handling live in one place.

## Entry 40 · Phase 6 · A rule that was right and still wrong

**What was built.** The "open 30 days or more" warning now only informs. The WhatsApp switch hides only posts with no other contact.

**Key concepts.** **Signal and noise**: a warning on 75% of real jobs tells you nothing, even though each one is true. Measure a rule on real data before trusting it. A **rules version** number lets stored results be recomputed when a rule changes.

**Interview question.** "How do you know a detection rule is good?" **Answer.** Run it on real data and count both misses and false alarms; a rule that fires on most items needs a higher threshold or a weaker effect.

## Entry 41 · Phase 6 · Keeping the screen true to the server

**What was built.** The screens now load from the API, with Undo after each change.

**Key concepts.** **Query invalidation**: after a change, mark cached answers as old so they are read again. **Polling**: asking again every few seconds while the server is still working, with a time limit so it never goes on for ever. Tests found two real bugs: an empty "success" answer was read as "cannot be reached", and a hidden panel stayed "loading" on phones.

**Interview question.** "What does HTTP 204 mean?" **Answer.** The request succeeded and there is no body to send back.

## Entry 42 · Phase 6 · Checking before saying "done"

**What was built.** The security review: request limits on the actions that read other websites, dependency audits, secret scans, and every test again.

**Key concepts.** **SSRF** (server-side request forgery) tricks a server into opening a private address; NxtRole resolves the name itself and connects only to a public address it checked. A **rate limit** caps how often something may be asked, protecting your server and other people's.

**Interview question.** "A user pastes a link your server will open. What can go wrong?" **Answer.** It may point at internal services directly, by a redirect or by a name that resolves to a private address; so check the scheme, resolve and pin the address, re-check redirects, and limit size and time.

## Entry 43 · After Phase 6 · Letting people correct a guess

**What was built.** The suggested company name can now be changed before the company is added.

**Key concepts.** When software **guesses** (here, a name from a web address), show the guess and let the person correct it before it is saved. A **shared record** (one company row that jobs and watches point to) should not be renamed by a later add, so the screen says which name is kept.

**Interview question.** "Why check a name on the server when the form already checks it?" **Answer.** The form can be skipped; anything can send a request, so only the server's check protects the data. The form's check just answers sooner.

## Entry 44 · Phase 7 · Embeddings: meaning as numbers

**What was built.** Every job gets a list of 384 numbers made on this computer; similar meanings give similar numbers.

**Key concepts.** An **embedding** is a vector that places text by meaning. **Cosine similarity** measures the angle between vectors; PostgreSQL's pgvector finds the nearest ones, with an **HNSW index** that avoids comparing every row. The model was measured on real job posts to choose a cut-off.

**Interview question.** "Why average several chunks of a long document?" **Answer.** Models read a limited length; averaging keeps later content, such as requirements, from being cut off.

## Entry 45 · Phase 7 · Hybrid search

**What was built.** Search finds exact words and related meanings, merged.

**Key concepts.** **Full-text search** matches word stems and weighs titles. **Reciprocal rank fusion** adds 1/(60 + place) from each ranked list, so no two score scales need comparing.

**Interview question.** "Why combine keyword and vector search?" **Answer.** Keywords catch exact names; vectors catch other words for the same idea.

## Entry 46 · Phase 7 · Grounding: proof or nothing

**What was built.** The AI must quote the job post; code checks each quote word for word and drops invented ones.

**Key concepts.** **Grounding** ties a model's claim to a source your code can check. Scoring **twice** shows how stable the answer is: a gap marks it "unsure". A real run showed the two passes can differ by 8 points.

**Interview question.** "How do you reduce made-up claims from a model?" **Answer.** Ask for verifiable evidence, check it in code, and reject or flag what fails.

## Entry 47 · Phase 7 · Rules the owner controls

**What was built.** Rules filter jobs before any AI; similar skips suggest a rule that waits for Confirm.

**Key concepts.** Keeping rules as **database conditions** lets lists, counts and scoring agree. A rule never hides what a post does not say. **Soft delete** (marking instead of removing) keeps Undo possible.

**Interview question.** "Why should a learned rule wait for the user?" **Answer.** The pattern may be wrong; hiding things silently is hard to notice and undo.

## Entry 48 · Phase 7 · Testing the AI with your own labels

**What was built.** "Good fit / Not a fit" answers and a command comparing scores with them.

**Key concepts.** An **eval** is a repeatable test of AI quality. Examples shown to the model are left out of the test (**no data leakage**). Under 20 compared answers it refuses to say pass or fail.

**Interview question.** "What is data leakage in an eval?" **Answer.** Test items influencing the model's input, which makes results look better than real use.

## Entry 49 · Phase 8 · Scheduled runs that are safe to repeat

**What was built.** A morning run and an hourly radar as one command each.

**Key concepts.** **Idempotent**: running twice leaves the same result (unique keys, upserts). A **distributed lock** in Redis with an expiry stops two runs at
once and frees itself if a run dies. **Cron** times in GitHub are **UTC**: 00:00 UTC is 05:30 IST.

**Interview question.** "Why release a lock only if you still own it?" **Answer.** Your lock may have expired and another run taken it; deleting blindly would remove theirs.

## Entry 50 · Phase 8 · A queue of notifications

**What was built.** Alerts are saved first, then sent when your settings allow.

**Key concepts.** A **deduplication key** makes one event notify once. Writing before sending (an **outbox**) means nothing is lost or doubled if sending fails.

**Interview question.** "How do you avoid sending the same notification twice?" **Answer.** A unique key per event in the database, checked on insert.

## Entry 51 · Phase 8 · Web push and service workers

**What was built.** Phone alerts through the browser's push service.

**Key concepts.** A **service worker** is a small script the browser runs even when the page is closed. **VAPID** keys prove the message comes from your server.
Messages are encrypted for the one device. Allowing only known push services blocks **SSRF**.

**Interview question.** "Why must the server check push subscription addresses?" **Answer.** The address comes from the client; the server calls it, so anything could be targeted.

## Entry 52 · Phase 8 · Today, from stored data

**What was built.** The brief is made ahead of time and only read when you open the app.

**Key concepts.** **Precomputing** makes the screen fast. A **stale** label tells the truth when the latest run did not happen.

**Interview question.** "Why store the brief instead of computing it on each visit?" **Answer.** Speed, history of earlier days, and the same list for the alert and the screen.

## Entry 53 · Phase 9 · Optimistic screens and version conflicts

**What was built.** Moving a card shows at once; if the server refuses, the card goes back.

**Key concepts.** An **optimistic update** shows the expected result before the server confirms. Each card has a **version number**; a change must say
which version it saw, or it is refused with "409 conflict".

**Interview question.** "How do you stop two tabs overwriting each other?" **Answer.** Send the version you read; the server accepts only if it is still
current.

## Entry 54 · Phase 9 · Undo for a whole action

**What was built.** One history row holds just the fields an action changed, so undo is precise.

**Key concepts.** Storing **before and after** of changed fields lets undo check whether anything newer touched them.

**Interview question.** "When must undo be refused?" **Answer.** When a later change altered the same field, because undoing would silently destroy it.

## Entry 55 · Phase 9 · Money maths in code

**What was built.** Monthly pay in hand from tax slabs kept in a file per year.

**Key concepts.** A **slab** taxes only the income inside its range. **Marginal relief** stops one extra rupee from costing thousands. Language models can
get arithmetic wrong, so code does it and a hand-worked example tests it.

**Interview question.** "Why keep tax rates in a data file?" **Answer.** They change yearly; a new file is a small, reviewable change with its sources.

## Entry 56 · Phase 9 · Checking what the AI says

**What was built.** Clauses need a real quote; coach wording may use only counted numbers; drafts may hold no links.

**Key concepts.** A **guard** is a plain rule in code that rejects an AI answer it cannot verify. A **hallucination** is a confident invented detail.

**Interview question.** "How do you use an LLM where accuracy matters?" **Answer.** Give it only the facts, then verify its output with code and fall back
when it fails.

## Entry 57 · Phase 9 · Small samples

**What was built.** Reply rates appear only for groups of five or more.

**Key concepts.** With few examples, a percentage swings wildly; saying "too few" is more honest than a number.

**Interview question.** "One of two applications got a reply. Is the reply rate 50%?" **Answer.** Arithmetically yes, but it is no basis for a decision.

## Entry 58 · Phase 9 · Days and time zones

**What was built.** Follow-up days are counted on India's calendar; interview times are stored as written, with the zone's proper name.

**Key concepts.** A zone name such as `America/New_York` knows when clocks change; a fixed offset does not.

**Interview question.** "Why not store 'UTC-5' for New York?" **Answer.** In summer it is UTC-4; the name applies the right rule for each date.

## Entry 59 · Phase 10 · An agent is a graph, not a magic loop
- **Built:** The research and application pack agents with LangGraph.
- **Key concept:** A **graph** is a set of steps (nodes) joined in an order. A single AI call answers once; an agent runs several steps, may loop
  (write, check, write again) and uses **tools** (functions we allow it to call). Our code decides the order and the limits.
- **Interview question:** *Why give an agent a budget?* A loop or a bad tool could run forever or spend all the tokens; a budget turns that into a
  clean stop.

## Entry 60 · Phase 10 · Checkpoints and pausing for a person
- **Built:** Saved progress in PostgreSQL, resume after a restart, and the approval pause.
- **Key concept:** A **checkpoint** is the saved state after each step. An **interrupt** stops the graph until a person answers
  (**human in the loop**). Without checkpoints a restart would lose the work and pay for it again.
- **Interview question:** *What must you watch when resuming?* Steps already done must not repeat their effects, so effects come after approval or
  are safe to repeat.

## Entry 61 · Phase 10 · Checking writing with code and a second model
- **Built:** The two-stage fact check of every pack line.
- **Key concept:** Code checks what can be counted (a skill or number not in your facts). A **judge model** from a different family checks meaning.
  What still fails after two rewrites is removed, not shipped with a warning.
- **Interview question:** *Why a different model as judge?* A model tends to accept its own mistakes; another family has different blind spots.

## Entry 62 · Phase 10 · Reading the web safely
- **Built:** The company research tools.
- **Key concept:** **SSRF** (server-side request forgery) is tricking a server into calling addresses it should not, such as its own network. We allow
  https only, check every resolved address at each redirect, and cap size and time. Page text is treated as data, never as instructions.
- **Interview question:** *Why is checking the first address not enough?* A redirect or a name that resolves differently can point somewhere private.

## Entry 63 · Phase 10 · Printing and LaTeX
- **Built:** The resume builder's exports.
- **Key concept:** **Print CSS** lets the browser turn one part of a page into a PDF. In **LaTeX**, characters such as `&`, `%` and `#` are commands,
  so they are **escaped** (written in a safe form).
- **Interview question:** *Why one column?* Hiring software reads a PDF as plain text; columns and tables can scramble the order.

## Entry 64 · Phase 11 · Tool calling
- **Built:** Ask NxtRole's agent and tools.
- **Key concept:** In **tool calling** the model only chooses which function to run and with what; our code runs it. The model never touches the
  database, and the tool decides what it may see.
- **Interview question:** *Why not let the model write SQL?* SQL can ask for anything, including changing the setting that separates users. Fixed
  tools can only do what we wrote.

## Entry 65 · Phase 11 · Streaming with server-sent events
- **Built:** Answers that appear as they are written, with a Stop button.
- **Key concept:** **Server-sent events** keep one response open and send small `data:` pieces. Closing the connection stops the work; the server
  saves what exists.
- **Interview question:** *What is tricky about hiding names in a stream?* A placeholder can be split between pieces, so we hold back an unfinished
  one until it is whole.

## Entry 66 · Phase 11 · RAG, retrieval augmented generation
- **Built:** Search over notes by meaning, used by Ask.
- **Key concept:** **RAG** first **retrieves** the few relevant pieces (by words and by vectors), then lets the model write only from them, with
  sources.
- **Interview question:** *Why cut notes into pieces?* A vector of a long text blurs its topics; small pieces find the exact part and save tokens.

## Entry 67 · Phase 11 · MCP and scopes
- **Built:** The server at `/mcp` and tokens in Settings.
- **Key concept:** **MCP** is a standard way for AI apps to call tools. A **scope** limits what one token may do, and a **hash** lets us check a
  token without storing it.
- **Interview question:** *What should happen when a token leaks?* Revoke it, effective at the next request, and check the call log for its use.

## Entry 68 · Phase 12 · Webhooks and signatures
- **Built:** The address the Gmail script sends emails to.
- **Key concept:** A **webhook** is an address another program calls when something happens. Since no one signs in, each request carries a
  **signature** (HMAC: a code made from the message and a secret key). Only someone with the key can make it, and changing one letter breaks it.
- **Interview question:** *Why sign the time too?* So a captured request cannot be sent again later: old times are refused.

## Entry 69 · Phase 12 · Idempotency and doing the safe thing
- **Built:** The rules that read job emails.
- **Key concept:** **Idempotent** means doing something twice has the same result as once. We store each email's id first; a repeat finds it and
  stops. When the rules are not certain, NxtRole suggests instead of acting.
- **Interview question:** *Why can a rule be better than an AI here?* It is predictable, free, testable, and the email never leaves your server.

## Entry 70 · Phase 12 · OAuth and PKCE
- **Built:** Connect Google Calendar.
- **Key concept:** **OAuth** lets Google give NxtRole limited access without your password. A one-time **state** ties the answer to your request,
  and **PKCE** (a secret made fresh for each sign-in) stops a stolen code from being used by someone else.
- **Interview question:** *What is a refresh token?* A long-lived pass used to get short-lived ones; so we encrypt it.

## Entry 71 · Phase 12 · Observability and circuit breakers
- **Built:** Optional error reports and AI traces, and rest periods for failing services.
- **Key concept:** **Observability** is knowing what the app does from what it reports. A **circuit breaker** stops calling a service that keeps
  failing, then tries again later, so one broken service does not slow the rest.
- **Interview question:** *What must never be in an error report?* Passwords, tokens and personal data; remove them before sending.

## Entry 72 · Phase 13 · Traceability
- **Built:** A table from every requirement to the tests that prove it.
- **Key concept:** **Traceability** links what was asked to what proves it. A requirement with no test is either untested or not built, and the
  table shows which. A script checks that every named test exists, so the table cannot quietly go stale.
- **Interview question:** *Your tests all pass. Is the product complete?* Not necessarily: passing tests say nothing about what has no test.

## Entry 73 · Phase 13 · Browsers, keyboard and failure
- **Built:** Tests in Firefox and WebKit, at tablet widths, with a keyboard only, offline and with a sign-in that ends mid-form.
- **Key concept:** A **regression** is something that used to work and stopped. A **flaky test** passes and fails without a change; it is
  fixed or removed, never ignored.
- **Interview question:** *Why test with the keyboard?* People who cannot use a mouse, and screen reader users, move that way.

## Entry 74 · Phase 13 · Performance budgets
- **Built:** Speed checks on a slowed phone and with 5,000 jobs.
- **Key concept:** A **performance budget** is a limit the build must keep, such as "main content within 2.5 s". **p95** is the time that 95 of
  100 requests beat, so a few slow ones cannot hide behind a good average.
- **Interview question:** *What do you do with a slow query?* Measure it, read its plan with `EXPLAIN ANALYZE`, then add an index or change it.

## Entry 75 · Phase 13 · Testing AI that changes
- **Built:** Evaluations on recorded answers in CI.
- **Key concept:** Live models differ from run to run and cost allowance, so CI grades **recorded** answers: it catches changes in our own
  checking code. A live run, by hand, catches changes in the model.
- **Interview question:** *What does a recorded evaluation miss?* A change in the model's behaviour; that needs the live check.

## Entry 76 · Phase 14 · IDOR
- **Built:** A test that tries every record address with someone else's ids.
- **Key concept:** **IDOR** (insecure direct object reference) is reading another person's record by changing the id in the address. The cure
  is to check ownership on every request, and a second lock in the database (**row-level security**).
- **Interview question:** *Are random ids enough?* No: ids leak in links and logs. Ownership must be checked.

## Entry 77 · Phase 14 · XSS, CSRF, SSRF and CSP
- **Built:** The penetration checklist.
- **Key concept:** **XSS** runs an attacker's script on your page; a **content security policy** (CSP) lets only your scripts run. **CSRF**
  makes your browser act for another site. **SSRF** makes your server fetch addresses it should not.
- **Interview question:** *Why does a strict same-site cookie help against CSRF?* The browser does not send it with requests started by
  another site.

## Entry 78 · Phase 14 · Deleting data properly
- **Built:** Export and delete your account.
- **Key concept:** A **cascade** removes everything linked to a row in one step. Deletion matters because it is your right (India's DPDP Act
  and similar laws), and data that no longer exists cannot leak.
- **Interview question:** *What is often forgotten when deleting?* Files, caches, third-party tokens and backups.

## Entry 79 · Phase 14 · Rate limits
- **Built:** Limits with a time to retry.
- **Key concept:** A **rate limit** caps how often something may happen. `429 Too Many Requests` with `Retry-After` tells a well-behaved
  caller when to come back.
- **Interview question:** *Per user or per address?* Per user once signed in; per address before that, knowing many people can share one.

## Entry 80 · Phase 15 · Environments and settings
- **Built:** A production settings template and a check that names unsafe settings.
- **Key concept:** An **environment** is one place the app runs (your laptop, production) with its own settings and data. The code is the same;
  only the settings differ.
- **Interview question:** *Why must preview deployments not use production variables?* A half-finished change could damage real data.

## Entry 81 · Phase 15 · Serverless limits
- **Built:** Direct uploads, a streamed export, search without the model on the host.
- **Key concept:** **Serverless** hosting runs your code only while a request is being answered, with limits on size and time. Large things go
  around it (straight to storage) or leave in pieces (streaming).
- **Interview question:** *What is a connection pooler for?* Many short-lived processes share a few real database connections.

## Entry 82 · Phase 15 · Backups and restores
- **Built:** A nightly encrypted backup, a restore script and a practice drill that compares row counts.
- **Key concept:** A **backup** counts only once a **restore** has worked. Public-key encryption lets a robot lock the file while only you can
  open it. And a practice script must be unable to reach real data: this one once upgraded the development database, and a test now stops that.
- **Interview question:** *What do RPO and RTO mean?* How much recent data you can afford to lose, and how long restoring may take. Here: up to
  a day lost; about an hour to restore by hand (not yet timed on a host).

## Entry 83 · Phase 15 · Rollback and monitoring
- **Built:** A runbook and a health check that emails on failure.
- **Key concept:** **Expand then contract**: database changes only add things first, so the previous code still works and **rollback** means
  redeploying the old build.
- **Interview question:** *Why check "did the scheduled job run" and not only "is the site up"?* A job that silently stops produces no error.

## Entry 84 · Phase 16 · Launching and keeping it running
- **Built:** The launch checklist, a daily log, the maintenance routine, the changelog and draft release notes.
- **Key concept:** A **release** is a named, recorded version you can go back to. Launching is a decision with a checklist (**go / no-go**),
  and software that is not looked after slowly breaks: dependencies, models and other people's APIs change.
- **Interview question:** *What do you watch in the first week?* Whether scheduled jobs ran, errors, usage limits, failing sources, whether
  alerts arrived, and speed.

## Skills from this project you can talk about

Say only what you understand and can explain; the entries above are your notes.

| Skill | Where you met it |
|---|---|
| Next.js, React and TypeScript with accessible, responsive screens | Entries for Phases 3 onwards |
| FastAPI, Pydantic and async SQLAlchemy | Phases 2 and 4 |
| PostgreSQL: migrations, row-level security, pgvector | Phases 4 and 7 |
| Authentication: hashed passwords, rotating tokens, rate limits | Phases 4 and 14 |
| Using language models safely: typed output, redaction, evaluations, prompt injection | Phases 5, 7, 10 and 13 |
| Agents that pause for human approval (LangGraph) | Phase 10 |
| Tool use and the Model Context Protocol | Phase 11 |
| Webhooks, OAuth and third-party APIs | Phase 12 |
| Testing at several levels, including browser and accessibility tests | Phase 13 |
| Security review and privacy features | Phase 14 |
| Deployment, CI workflows, backups and runbooks | Phases 15 and 16 |

A good short story for an interview: "AI never changes my data directly. It proposes, I approve, the change happens in one transaction
with a history row, and I can undo it." Then show the code and a test.

