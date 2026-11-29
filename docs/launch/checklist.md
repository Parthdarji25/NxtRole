# Launch checklist (go / no-go)

*Go / no-go* means: before launching, each line is checked, and you decide whether to go ahead.

**Decision today (30 Nov 2026): no-go yet.** The software is built and tested on the laptop. The production accounts, your real data and a real phone have not been used. Only you can do those, because they need your accounts and keys.

Mark each line when you have done it.

## What Phases 15 and 16 still need

Both phases are **not complete**: their files are ready, but these acceptance criteria need your accounts, your data and time.

| Phase | Criterion | State |
|---|---|---|
| 15 | Production live at the `vercel.app` address and every smoke test passing | Not met |
| 15 | Scheduled runs working in production, failures alerting you | Not met |
| 15 | A backup restored into a scratch database | Met on the laptop with the test database; not with a production backup |
| 15 | Runbook written and the rollback drill worked | Written; drill not done |
| 15 | `check-config` passing in production mode | Not met (the check is built and tested) |
| 16 | Seven mornings in a row with your real data and no critical error | Not started |
| 16 | Scoring test on your labels at target, or an agreed plan | Not started |
| 16 | Every journey working on desktop and phone with real data | Not started |
| 16 | Release notes and maintenance routine written; tag only with your approval | Written; no tag made |

## 1. Production readiness (ROADMAP H)

| Done | Item | State on 30 Nov 2026 | How to finish |
|---|---|---|---|
| ☐ | Every phase accepted by you | Phases 0 to 16 were built and committed under your instruction to continue without waiting; your acceptance is still to come | Try the [manual test script](../qa/manual-test-script.md) |
| ☐ | Tests, AI evaluations and accessibility checks green in CI | Green on the laptop. GitHub's Actions tab has not been checked (KI-006) | Open the Actions tab on the latest commit |
| ☑ | Security review done, no critical or high security finding, dependencies audited | Done in Phase 14; audits clean on 30 Nov 2026. It was the author's own review, not an independent one | [Penetration notes](../security/pentest-2026-11-30.md) |
| ☐ | Production accounts; `check-config` passes every line | Not created | [Deploy](../runbook/deploy.md) steps 1 to 6 |
| ☐ | Migrations on production; pgvector on; Data API off | Not run | Deploy steps 1 and 3 |
| ☐ | Secrets only in Vercel and GitHub; nothing in git | Nothing secret in git (scanned). Hosts not filled in | Deploy steps 7 and 9 |
| ☐ | HTTPS and security headers on the live address | Headers tested locally | Deploy step 8 |
| ☐ | Sentry and Langfuse receiving events (optional) | Never tried with real accounts (KI-079) | `docs/DEPLOYMENT.md`, "Phase 12" |
| ☐ | Daily backup running; one restore tested | Practised on the laptop only | [Backups](../runbook/backup-restore.md) |
| ☐ | Runbook written and rollback tried once | Written, not tried | [Rollback](../runbook/rollback.md) |
| ☐ | Smoke test of every journey on desktop and phone | Browser tests only | Section 4 below |
| ☑ | Privacy notice in the app; export and delete work | Built and tested | Read the words before launch (KI-085) |

## 2. Open issues to decide on before launch

The one **high** issue blocks a launch until the deployment has been done and checked.

| Issue | What you decide or do |
|---|---|
| **KI-091 (high)** Nothing has run on a real host | Follow the deploy runbook |
| KI-020 Groq's terms say the services are not for consumer use | Read section 2 of their agreement and decide |
| KI-085 Terms, Privacy and About not reviewed | Read them; get advice if others will use NxtRole |
| KI-059 Tax figures partly unverified | Check once on the official income-tax site |
| KI-014 Visitor address on the host | Measure (deploy step 8) |
| KI-089 Uploaded files are not backed up | Keep your resume originals |
| KI-053, KI-048 Scores never tested on your data | Section 3, accuracy check |
| KI-054 No real phone has received an alert | Section 3, first runs |
| KI-062, KI-069, KI-074 AI writing tried mostly with stand-ins or invented data | Read everything it writes before you use it |
| KI-073, KI-075, KI-076, KI-078 Claude connection, Gmail and Calendar never tried for real | Try the ones you want |
| KI-093 Your development database was upgraded to `0016` by mistake | Say if you want it undone (it will be backed up first) |

Everything else open is medium or low and listed in [KNOWN_ISSUES](../KNOWN_ISSUES.md).

## 3. Your data and the first runs

On the live address, signed in on the laptop and the phone.

| Done | Step |
|---|---|
| ☐ | Install the app on the phone (browser menu, "Add to Home screen") and turn alerts on (Settings, Notifications) |
| ☐ | Upload your resume; check what will be hidden; approve only true facts |
| ☐ | Set job titles, places, minimum pay and notice period |
| ☐ | Add the companies you want to watch (their public Greenhouse, Lever or Ashby boards) |
| ☐ | Optional: the Gmail script; your LinkedIn `Connections.csv`; Google Calendar |
| ☐ | GitHub, Actions, **Scheduled runs**, run `morning`. Read the brief: are the jobs real, the trust levels sensible, the quotes really in the posts? |
| ☐ | Run `radar`. Confirm one alert arrives on the phone |
| ☐ | **Accuracy check:** on at least 26 scored jobs press **Good fit** or **Not a fit** (some of each). Then, with `NXTROLE_ENV_FILE=.env.production`, `uv run python -m app.evals scoring`. The target is 85% agreement. The first few labels are shown to the AI as examples and are not counted |
| ☐ | If under 85%: look at the disagreements together before changing anything. A changed prompt gets a new version and is tested again, only with your approval |

## 4. Every journey, on desktop and phone

The journeys are in `docs/PRD.md` section 4.

| Journey | Desktop | Phone | Notes |
|---|---|---|---|
| UJ-1 Set up | ☐ | ☐ | |
| UJ-2 Morning | ☐ | ☐ | |
| UJ-3 Apply | ☐ | ☐ | |
| UJ-4 Track | ☐ | ☐ | |
| UJ-5 Follow up | ☐ | ☐ | |
| UJ-6 Prepare | ☐ | ☐ | |
| UJ-7 Decide | ☐ | ☐ | |
| UJ-8 Improve | ☐ | ☐ | |
| UJ-9 Ask | ☐ | ☐ | |

While doing this, compare each screen with its mock (`docs/mocks/MOCK_INVENTORY.md`) in light and dark.

## 5. Watch these on the first days

| Case | What to look for | If it happens |
|---|---|---|
| Very few jobs | An empty or thin brief that says what to do next | Add companies; widen places or titles |
| Very many jobs | Slow screens; the AI limit reached | Normal waiting; raise nothing without checking the free limits |
| A source fails | "Source paused" | [Incidents](../runbook/incidents.md) |
| No alert | Permission, installed app, quiet hours | Incidents, "Phone alerts" |
| Odd resume facts | A wrong or exaggerated fact | Edit it and approve again; report the pattern |
| A scam or ghost job gets through | A suspicious post marked trusted | On the job, report a wrong result under its trust check, and ask for a new rule **with a test** |

Safety on launch day: turn on two-factor sign-in for GitHub, Vercel, Supabase, Upstash and Google; check the host logs hold no personal text; change any key that was ever shown anywhere.

## 6. The first seven days

Copy [day-log-template.md](day-log-template.md) to `day-log-YYYY-MM-DD.md` each day (about ten minutes). The launch is a success when NxtRole has run **seven mornings in a row** with your real data and no critical error.

## 7. Version 1.0

When sections 1 to 6 are done: read [release-notes-v1.0.0.md](release-notes-v1.0.0.md), correct them, and say **"tag v1.0.0"**. No tag has been made.
