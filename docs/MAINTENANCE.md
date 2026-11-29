# Maintenance

The routine that keeps NxtRole healthy, accurate and up to date. Weekly takes about 20 minutes, monthly about an hour.

## Weekly

| Do | How | Done when |
|---|---|---|
| Review dependency updates | GitHub, Pull requests from Dependabot (releases at least 7 days old). Merge only when every check passes; read the release notes of a major version first | No update waits more than two weeks; security updates the same week |
| Source health | Jobs screen and the Agent log | No source paused for more than a day |
| AI limits | Settings, AI models | Nothing stuck waiting |
| Scoring check | Label a few new jobs (**Good fit** / **Not a fit**), then `uv run python -m app.evals scoring` | At least 85% agreement |
| Coach sanity check | Progress, Coach | Its advice matches what really happened that week |
| Minutes used | GitHub, Billing | On course to stay inside the free allowance |

## Monthly

| Do | How |
|---|---|
| Restore test | [Backups](runbook/backup-restore.md): restore the newest backup into a scratch project, or at least run `uv run python -m tests.restore_drill` |
| Models and terms | `uv run python -m app.cli check-ai`; read Groq's model deprecation page and any change to its terms and data settings; confirm Zero Data Retention is still on |
| Job feeds | Check the Greenhouse, Lever and Ashby feed documentation for changes. A changed answer format needs a newly recorded fixture and an adapter test |
| Hosting limits | Supabase, Upstash, Vercel and GitHub usage pages |
| Old data | Cleared by the morning run (Settings, Privacy lists the periods). Check the database size in Supabase |
| Known issues | Review [KNOWN_ISSUES.md](KNOWN_ISSUES.md): close, fix or accept |
| Feedback | Turn [FEEDBACK.md](FEEDBACK.md) into priorities in [ROADMAP.md](ROADMAP.md) |
| Full tests | `uv run pytest` in `api/`; `pnpm test` and `pnpm e2e` in `web/`; `uv run pip-audit`; `pnpm audit` |

## Yearly

| When | Do |
|---|---|
| After each Union Budget (about February to April) | Add the new financial year's file in `api/app/offers/tax_tables/` from the official documents, with source and date; check one example by hand (D-063) |
| Once a year | Change long-lived secrets ([rotate-secrets.md](runbook/rotate-secrets.md)); check two-factor sign-in and who has access to each account |

## After any change

1. Tests pass on the laptop and in CI.
2. A changed prompt or model: new prompt version and the AI evaluations again (`docs/TESTING.md` section 6).
3. A database change: a new migration (never edit an applied one), additive first.
4. Deploy ([deploy.md](runbook/deploy.md) step 10) and smoke test.
5. Update the documents that describe what changed.

## When something breaks

[incidents.md](runbook/incidents.md). A bug gets an entry in KNOWN_ISSUES, a test that shows it, then the fix.

## Before inviting anyone else

NxtRole is built and described for one person. Do not invite anyone until these are done:

- Decide it in `docs/DECISIONS.md` (it changes D-003).
- Written consent, and a privacy notice that matches what happens, reviewed for India's Digital Personal Data Protection Act.
- A limit per person on AI use, and a cost review: free tiers are shared, and Vercel's free plan is for non-commercial use.
- Groq's terms (KI-020) settled.
- An independent security check.
- A way to create accounts safely (there is no sign-up, on purpose).
