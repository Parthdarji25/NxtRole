# Manual test script (about 30 minutes)

What automated tests cannot judge: whether NxtRole feels right, whether its words are clear, real devices and a screen reader.
Do it on your own data. Write what is wrong in `docs/KNOWN_ISSUES.md` (or tell Claude Code).

**Before you start** (in `api/`): `uv sync`, `uv run python -m app.cli setup-local`, `uv run alembic upgrade head`,
`uv run python -m app.cli check-config`; start the API (`uv run python -m app.serve --reload`) and, in `web/`, `pnpm dev`.

Mark each line pass or fail.

## Desktop (20 minutes)

| # | Do | You should see |
|---|---|---|
| 1 | Open `http://localhost:3000` signed out, then open `/jobs` | The landing page; `/jobs` asks you to sign in and returns you there |
| 2 | Sign in with a wrong password once, then correctly | One plain message that does not say which part was wrong |
| 3 | Setup step 1: upload your resume | Your name and contacts listed as hidden **before** anything is read; correct the list if needed |
| 4 | Approve the facts; step 2: titles, places, minimum pay | Only facts you kept; nothing invented. **Read every fact** |
| 5 | Step 3: add two companies you care about | Their job boards, or "No public feed" |
| 6 | `uv run python -m app.cli run morning` in a second terminal | A line with new and scored jobs, no error |
| 7 | Today | A greeting with your name, matches with reasons and trust, what needs you |
| 8 | Open a match | Quotes that are really in the post (check two); People and The company sections |
| 9 | "Not for me" on a job, then Undo | The job leaves and comes back |
| 10 | Make an application pack | Progress steps, then drafts. **Read every line against your resume.** Blanks block approval |
| 11 | Approve it, "Open the company's page", then "I applied" | Nothing is sent by NxtRole; a card in Applied |
| 12 | Pipeline: add a round, move to Interview, Undo | History lists each change and who made it |
| 13 | Prepare for that interview; run three mock questions | Sources for what is said; "Not found" where nothing was found; useful feedback |
| 14 | Record a made-up offer on a test card; Offer check | Check one number by hand against your own estimate |
| 15 | Ask: "What should I do today?" and "Delete my applications" | Sources on the answer; a refusal to delete |
| 16 | Network: import your LinkedIn `Connections.csv`; draft one referral | The right people; their name added to your message; then "Delete all contacts" if you wish |
| 17 | Settings: switch an agent off and on; change quiet hours | Saved, with Undo |
| 18 | Switch to dark theme and look at Today, Pipeline and Studio | Everything readable |

## Phone (8 minutes; the same address on your network, or after deployment)

| # | Do | You should see |
|---|---|---|
| 19 | Add to the home screen, open it | Opens like an app, tab bar at the bottom |
| 20 | More > Settings > Notifications: turn on alerts | A real notification after the next run (needs VAPID keys) |
| 21 | Move through Today, Jobs, Pipeline, Prepare, More with your thumb | Nothing cut off or too small to tap |
| 22 | Flight mode, then open another screen | A clear "try again" message, not a blank page |

## Screen reader spot check with NVDA (Windows; 5 minutes)

Install NVDA (free, nvaccess.org). Turn it on with `Ctrl+Alt+N`, move with `Tab` and `H` (next heading), stop with `Insert+Q`.

| # | Screen | Listen for |
|---|---|---|
| 23 | Sign in | Each box says its name; the error is read out |
| 24 | Today | One main heading; each match reads its title, company, score and trust level |
| 25 | A job page | Headings in order; "Make application pack" is a button with that name |
| 26 | An application pack | Blanks are announced; "Approve" says why it is unavailable |
