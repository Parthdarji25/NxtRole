# Changelog

What changed in each version. Newest first.

## Unreleased (proposed as 1.0.0)

Not tagged: a release waits for the [launch checklist](docs/launch/checklist.md) and your approval.

### Added

- Sign-in for one owner, sessions on several devices, and an approve-and-undo engine: AI suggests, you approve.
- Resume reading with your name and contacts removed before any AI call; a profile of facts you approve.
- Jobs from public Greenhouse, Lever and Ashby boards of the companies you watch, or added by hand, with duplicate merging.
- A trust check for scams and ghost jobs, with the reasons.
- Match scores with quotes from the job post and your profile; search; your own rules; a test of the scores against your labels.
- A morning brief, an hourly radar, company signals and phone alerts with quiet hours.
- Pipeline with interview rounds, notes and history; follow-up drafts; offer check with an in-hand estimate; progress and a weekly coach.
- Application packs with claim checking, a studio, a one-page resume, company research and interview preparation with a typed mock interview.
- Ask NxtRole with sources, notes search, contacts from your LinkedIn export, and a read-only connection for other AI apps (MCP).
- Optional Gmail script, Google Calendar, error reports and AI tracing.
- Export all your data, delete your account, automatic clean-up of old data.
- An offline page, light and dark themes, phone and desktop layouts.
- Production settings, deployment workflows, encrypted nightly backups, a restore script, a health check and a runbook.

### Security

- Row-level security in the database, rate limits, strict browser security headers, safe fetching of outside pages, and an owner-checked address test.
- Fixed before release: deleting an offer letter that belonged to someone else answered as if it had worked (nothing was deleted).

### Not included

- Nothing is ever sent or applied for you.
- Not built, by decision: jobs abroad, browser extension, share sheet, Telegram or email alerts, `.docx` export, spoken mock interview, invited users.

### Known limits

See [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md). The most important: nothing has run on a real host yet.
