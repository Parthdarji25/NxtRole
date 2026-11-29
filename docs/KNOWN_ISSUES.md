# Known issues

Every defect or limitation that is known and not yet fixed. Add a row when you find one, and update its status when it is fixed.
A phase may not be marked done while a **critical** or **high** issue is open (see the Definition of Done in `CLAUDE.md`).

**Severity:** *critical* = data loss, security hole or app unusable · *high* = a main journey is broken or unsafe ·
*medium* = a feature is wrong but there is a workaround · *low* = cosmetic or rare.
**Status:** open · in progress · fixed (name the phase) · accepted (the founder decided to live with it).

| ID | Date found | Area | Description | Severity | Status | Phase to fix |
|---|---|---|---|---|---|---|
| KI-001 | 2026-11-27 | Laptop | The Windows system PATH is missing `C:\Windows\System32` and related folders. `cmd`, `powershell` and `taskkill` are not found by name: the web pre-commit check fails and `pnpm e2e` does not exit | medium | open (founder: README Troubleshooting, last row) | Phase 2 |
| KI-002 | 2026-11-27 | Laptop | Windows 10 is past Microsoft's normal support period | medium | open (founder: check the Windows 11 upgrade or extended security updates) | before launch |
| KI-003 | 2026-11-27 | Laptop, tools | Node 22.14.0 is old: it blocks jsdom 31 and misses later fixes. Updating to the current 22.x is recommended | low | open | any time |
| KI-004 | 2026-11-27 | Web tools | TypeScript 7 and ESLint 10 cannot be used yet (lint tooling support) | low | accepted (D-044) | when supported |
| KI-005 | 2026-11-27 | Local containers | WSL sometimes prints "Failed to start the systemd user session". Docker and the containers work | low | open, watching | - |
| KI-006 | 2026-11-27 | CI | The commits up to `bd78534` are on GitHub, but nobody has checked whether the CI workflow passed there (the GitHub command-line tool is not installed) | medium | open (founder: look at the repository's Actions tab) | now |
| KI-007 | 2026-11-27 | Local containers | The Linux user is in the `docker` group, which has root-level power inside Ubuntu | low | accepted (personal development laptop) | - |
| KI-008 | 2026-11-27 | Containers | Container images use moving tags (`pg17`, `7-alpine`), so the 7-day rule does not cover them | low | open | Phase 14 |
| KI-009 | 2026-11-27 | Landing | The 3D view of the "how it works" tour is not built; the picture area shows the step number (D-018 made it the last, optional task) | low | accepted for now: build later (D-049) | before launch |
| KI-010 | 2026-11-27 | Landing, design | The Landing mocks show two blue buttons (header and tour), against "one primary button per screen" | low | accepted (D-049) | - |
| KI-011 | 2026-11-27 | Visual tests | The approved screen pictures are for Windows only and are not compared in CI (D-046) | low | accepted (D-046) | - |
| KI-012 | 2026-11-27 | Legal pages | The founder approved the Terms, Privacy notice and About text (D-049); they have had no legal review, and must be checked against the finished features | medium | open | before launch |
| KI-013 | 2026-11-27 | Rendering | Every page is rendered on each request, because the security policy needs a new nonce each time. Check speed when pages have data | low | accepted: speed measured in Phase 13 | 13 |
| KI-014 | 2026-11-28 | Sign-in, production | The visitor's address as the API sees it is not yet reliable behind a forwarding server: the local web server passes a visitor-written `X-Forwarded-For` through unchanged. Locally all visitors look like one address, which is harmless. On the host this must be measured and `TRUSTED_PROXY_COUNT` set, or a stranger could lock the owner out | medium | open: measure on the host (runbook, deploy step 8) | 15 |
| KI-015 | 2026-11-28 | Sign-in | Password hashing settings were timed on the laptop only | low | open | 15 |
| KI-016 | 2026-11-28 | Sign-in | While Redis is down, an email without an account never locks, so a patient attacker could tell which email exists during that outage | low | accepted | - |
| KI-017 | 2026-11-28 | Database | Expired sign-in rows are removed only at the next sign-in; unused request keys only when reused. A clean-up job is planned | low | accepted: unused request keys are cleaned daily (Phase 14); old sign-in rows at the next sign-in | 8 |
| KI-018 | 2026-11-28 | AI | The real Groq service had not been used. On 28 Nov 2026 `check-ai` passed and Groq's answer to the synthetic resume was recorded and replayed: 22 facts, none rejected by the quote check. The founder's own resume is the remaining check (Phase 5 acceptance) | high | fixed (Phase 5) | 5 |
| KI-019 | 2026-11-28 | AI | The free-plan limits are NxtRole's defaults, not read from the founder's account | low | open (founder: send the numbers from Groq's Limits page) | 5 |
| KI-020 | 2026-11-28 | AI, terms | Groq's Services Agreement, section 2, says the services are not for consumer use. The founder has to read it and decide | medium | open | before launch |
| KI-021 | 2026-11-28 | Profile | Saved answers (FR-024) are not built. Notice period and expected pay are stored in preferences; there is no `saved_answers` table | medium | accepted: the values are kept in preferences and reused in packs | 10 |
| KI-022 | 2026-11-28 | Onboarding | Setup did not reopen where it stopped and had no finished screen | medium | fixed in Phase 8 | 8 |
| KI-023 | 2026-11-28 | Profile | No screen to delete a resume file or to see and restore older profile versions (the API can) | low | open | later |
| KI-024 | 2026-11-28 | Profile | A resume is read inside the API process: a restart interrupts it and it must be started again | low | open | 8 |
| KI-025 | 2026-11-28 | Files, production | Uploads go through the API to a local folder. The host allows requests of about 4.5 MB, so production needs the direct-to-storage upload of D-029 | medium | fixed in code (Phase 15); check on the host | 15 |
| KI-026 | 2026-11-28 | Files | A file reader that runs past 30 seconds is abandoned but keeps running, and has no memory limit | low | open | 8 |
| KI-027 | 2026-11-28 | Onboarding | After a failed reading, the failure shows again on each visit to step 1 until a new upload (it can be put aside each time) | low | open | 8 |
| KI-028 | 2026-11-28 | Preferences | A resume that says an old city name (for example Bangalore) is offered beside the saved name (Bengaluru) in setup step 2 | low | open | 8 |
| KI-029 | 2026-11-28 | Privacy, preferences | A city written only in the address line is hidden from AI with it, so no location fact is found and setup step 2 does not suggest the city. The owner types it | low | open | 8 |

Mock conflicts are tracked in `docs/mocks/MOCK_INVENTORY.md` (M1 to M22) and their decisions in `docs/DECISIONS.md`, not here.
| KI-030 | 2026-11-28 | Sources | There is no broad job search: jobs come only from companies the owner watches on Greenhouse, Lever or Ashby, and from jobs added by hand (D-056). Many Indian companies use none of the three | medium | accepted (D-056); alert emails in Phase 12 | 12 |
| KI-031 | 2026-11-28 | Sources | Nothing ran on a schedule | medium | fixed in Phase 8; the schedule is off until configured (KI-055) | 8 |
| KI-032 | 2026-11-28 | Sources | Last run, jobs read and errors are now shown; the banner still does not say how many jobs a recovered source added (FR-031) | low | accepted | - |
| KI-033 | 2026-11-28 | Jobs | The Company tab has no watching-since date, latest signal or alert switch (FR-040) | low | fixed 29 Nov (Phase 13) | 13 |
| KI-034 | 2026-11-28 | Jobs | Pay in another currency is shown as written, not converted to rupees (FR-043) | low | accepted | - |
| KI-035 | 2026-11-28 | Jobs | A posting that says only "Remote", with no country, is kept although it may be for another country | low | accepted | - |
| KI-036 | 2026-11-28 | Trust | A personal phone number without WhatsApp, or a post with no company contact at all, has no rule of its own (part of FR-053) | medium | fixed 29 Nov (Phase 13) | 13 |
| KI-037 | 2026-11-28 | Trust | The AI description check does not run for jobs added by hand | low | open | later |
| KI-038 | 2026-11-28 | Trust | Jobs showed no badge after a rules change until fetched; scheduled runs fetch hourly once switched on | low | fixed in Phase 8 (with the schedule) | 8 |
| KI-039 | 2026-11-28 | Jobs | A job added by hand is not merged with the same job later read from a board, and cannot be deleted (only set aside) | low | accepted | - |
| KI-040 | 2026-11-28 | Companies | A board guessed from a company's name can belong to another company with that name. Sample job titles are shown to check before adding | low | accepted; finder agent in Phase 10 | 10 |
| KI-041 | 2026-11-28 | Companies | Boards are read inside the API process after adding or retrying: a restart in that moment drops the reading until the next one | low | accepted | - |
| KI-042 | 2026-11-28 | Database | The words of closed jobs are never trimmed, so the free database slowly fills | low | fixed 30 Nov (Phase 14): the words of old closed jobs are trimmed | 14 |
| KI-043 | 2026-11-28 | Add a job | A careers page that builds its text with JavaScript cannot be read from its link; the details are typed by hand | low | accepted | - |
| KI-044 | 2026-11-28 | Tests | Three long browser tests have a longer time limit: two that visit every screen (about 80 seconds each alone) and the resume journey (about 36 seconds on 29 Nov 2026) | low | accepted | - |
| KI-045 | 2026-11-29 | Companies | A company already listed keeps its name: removing it and adding it again with the same name in different capitals, or the same job board with another name, does not rename it (D-059) | low | accepted | - |
| KI-046 | 2026-11-29 | Sources and memory | The screen said rules filter jobs before they did | medium | fixed in Phase 7 | 7 |
| KI-047 | 2026-11-29 | Tests | On the founder's computer (7.9 GB memory, little free) the Jobs browser tests fail when two or three run at once: requests are not answered in time. One at a time, all 276 browser tests passed (274 in one run; a keyboard test on rerun; the resume test after its longer limit). Phase 8 run (29 Nov 2026): 278 tests one at a time, 265 passed in one go while the computer slept for part of it; the other 13 passed on rerun after two screen links and the pictures were corrected, and the resume wait raised to 20 seconds. The cause of the slowness is not proven | medium | accepted: the tests run one at a time on this computer | - |
| KI-048 | 2026-11-29 | Scoring | The two passes often differ by 5 or more, even with the same model (30 and 22 in a real run), so many scores may be marked "unsure" | medium | open: review after real labels | 13 |
| KI-049 | 2026-11-29 | Scoring | The judge model hits its free limit quickly and the main model is used twice, which uses its allowance faster | low | open | 12 |
| KI-050 | 2026-11-29 | Search | The similarity floor (0.58) was measured on 13 recorded posts; it may need tuning on real jobs | low | open | 13 |
| KI-051 | 2026-11-29 | Hosting | The local model needs about 200 MB on disk and loads inside the API; whether it fits the free host is unchecked (search falls back to words) | medium | accepted: the model is off on the API host (D-069) | 15 |
| KI-052 | 2026-11-29 | Rules | Company types are unknown, so a company-type rule is shown as "not checked yet" (D-060) | low | accepted | - |
| KI-053 | 2026-11-29 | Scoring | Scores and the acceptance test have not run on the founder's real profile and jobs; 26 labels are needed for a pass or fail | medium | open (founder) | 16 |
| KI-054 | 2026-11-29 | Alerts | Push has been tested with a stand-in only: no real device has received an alert | medium | open (founder: set keys and try a phone) | 16 |
| KI-055 | 2026-11-29 | Schedule | The GitHub schedule is off: it needs a production database, Redis and secrets (Phase 15). Each run downloads the search model again, so 15 runs a day may use most of GitHub's free minutes | medium | open: switch on and watch the minutes (runbook, deploy step 9) | 15 |
| KI-056 | 2026-11-29 | Offline | Without a connection NxtRole shows its offline page. It does not show the last loaded screens read-only (FR-214): that would keep personal data on the device | low | accepted (D-069) | 15 |
| KI-057 | 2026-11-29 | Radar | The company hiring-signal radar (FR-034) is not built; the fresh-job radar is | medium | fixed in Phase 13 (company signals) | - |
| KI-058 | 2026-11-29 | Fresh jobs | "Make pack" is not offered until application packs exist | low | fixed (Phase 10) | 10 |
| KI-059 | 2026-11-29 | Tax | The surcharge, rebate and marginal relief figures were not read on incometaxindia.gov.in (the site refused automated reading). Slabs and the standard deduction were read in the government's Budget documents | medium | open (founder: check once on the official site) | 16 |
| KI-060 | 2026-11-29 | Tax | Only the tax table for FY 2026-27 exists. Add a file after each Budget; until then a later year shows no estimate | low | open (yearly) | 16 |
| KI-061 | 2026-11-29 | Offers | The in-hand estimate takes fixed pay as paid out: employer PF or gratuity inside it, tax on variable pay and state-specific professional tax are not worked out (stated on screen) | low | accepted | - |
| KI-062 | 2026-11-29 | AI | Follow-up drafts, offer clauses, interview answers and coach wording have been tested with a stand-in only, not with the real models | medium | open (founder: try each once with the Groq key) | 16 |
| KI-063 | 2026-11-29 | Coach | The coach compares referrals and packs now. It cannot compare resume versions: applications do not record which resume file was sent | low | accepted | - |
| KI-064 | 2026-11-29 | Pipeline | Cards are read all at once (no paging); fine for one person's hundreds of applications | low | accepted | - |
| KI-065 | 2026-11-29 | Research | Pages that need JavaScript, or refuse automated reading, give little; the brief then says "Not found" | low | accepted | - |
| KI-066 | 2026-11-29 | Agents | Runs happen in the API process after the answer. A host that stops the process early leaves them waiting until retried or the next scheduled run; the checkpointer on a pooled database is unchecked | medium | open: check on the host; scheduled runs finish cut-off work | 15 |
| KI-067 | 2026-11-29 | Resume | No `.docx` export (D-064). The PDF is the browser's print, so its page breaks differ a little between browsers; the one-page warning is an estimate from line counts | low | accepted | - |
| KI-068 | 2026-11-29 | Prepare | The mock interview is typed only; no voice (D-008) | low | accepted | - |
| KI-069 | 2026-11-29 | AI | In a live check, some cover-note sentences read more into a fact than it says (for example leadership or coordination). Code stops new skills, numbers and tacked-on results; meaning is judged by the second model, which is not perfect. Read every pack before approving | medium | open (founder: read; rerun `tests.eval_packs` after any prompt change) | 16 |
| KI-070 | 2026-11-29 | AI | One 20-post tailoring check uses most of a day's free allowance of the writing model. Packs on a real day may wait for the next day if many are asked at once | low | accepted | - |
| KI-071 | 2026-11-29 | Ask | Questions are answered in the API process. A host that cuts long requests would stop long answers; check the chosen host's streaming limit | medium | open: check on the host | 15 |
| KI-072 | 2026-11-29 | Network | Job boards give no closing date, so matches with contacts are ordered by score. Company names that differ a lot (a brand against a legal name) are not matched | low | accepted | - |
| KI-073 | 2026-11-29 | MCP | Claude Code, Cursor and VS Code setup commands are from their documentation and have not been tried against this server by hand | medium | open (founder: try once) | 16 |
| KI-074 | 2026-11-29 | Ask | The live check passed on 20 invented questions, not on the owner's own. Answers can be shorter or less complete than you would like; check the sources | medium | open (founder: try your own questions) | 16 |
| KI-075 | 2026-11-29 | Gmail | The alert readers and the email rules were written and tested on made-up examples. Real LinkedIn, Naukri and Instahyre alerts and real replies may differ; unread ones show "could not be read" or wait for you | medium | open (founder: forward real samples) | 16 |
| KI-076 | 2026-11-29 | Gmail | The script has never run in a real Google account | medium | open (founder: set up once a public address exists) | 16 |
| KI-077 | 2026-11-29 | Gmail | The script needs a public https `PUBLIC_URL`; it cannot reach a laptop | low | waits for the first deployment | 15 |
| KI-078 | 2026-11-29 | Calendar | Connect and sync are tested against a stand-in; never tried with real Google | medium | open (founder: set up the OAuth client) | 16 |
| KI-079 | 2026-11-29 | Observability | Sentry and Langfuse are untried with real accounts; the web sends no source maps, so browser traces show packed code | low | open | 16 |
| KI-080 | 2026-11-29 | Calendar | An event deleted inside Google Calendar is made again only when its round changes | low | accepted | - |
| KI-081 | 2026-11-29 | Security | The browser's push `auth` key is stored unencrypted, unlike the Phase 1 design | low | fixed 30 Nov (Phase 14) | 14 |
| KI-082 | 2026-11-29 | Gmail | Unclear replies are not sorted by AI (D-066): more of them wait for you | low | accepted | - |
| KI-083 | 2026-11-29 | Prepare | Interview research does not gather public interview reports (FR-149 asks for links) | low | open | later |
| KI-084 | 2026-11-29 | Landing | The 3D view of the tour is not built; step cards are shown (D-018) | low | open | later |
| KI-085 | 2026-11-29 | Legal | Terms, Privacy and About words were written by Claude Code and have not been reviewed by the founder or a lawyer | medium | open (founder: read before launch) | 16 |
| KI-086 | 2026-11-29 | Radar | A careers page that changes small things (counters, dates) can show "Their careers page changed" | low | accepted | - |
| KI-087 | 2026-11-29 | Speed | On a very slow network (1.6 Mbps) screens behind the sign-in show their content after 3.3 to 3.8 s, over the 2 s target (NFR-PERF-01). On ordinary 4G it is about 2 s. Going further needs less script or server-drawn screens | medium | open: accepted for a one-person app; server-drawn screens would be needed | later |
| KI-088 | 2026-11-30 | Speed | With 20 requests at once the one API process answers about 8 a second (95th percentile 3.8 s). Plenty for one person; more people would need more processes | low | accepted | 15 |
| KI-089 | 2026-11-30 | Backups | Uploaded files (resumes, offer letters) are not backed up; only the database is | medium | open: keep originals or use Export | 16 |
| KI-090 | 2026-11-30 | Secrets | There is no tool to re-encrypt stored connections: after changing `APP_ENCRYPTION_KEY`, connect Calendar, Gmail and alerts again | low | accepted | - |
| KI-091 | 2026-11-30 | Production | Nothing has run on Vercel, Supabase or Upstash: build size (estimated under the 500 MB limit), uploads, pooled database, streaming, background work, workflows, restore into Supabase and rollback are untested there | high | open (founder: follow `docs/runbook/deploy.md`) | 16 |
| KI-092 | 2026-11-30 | Search | On the API host search goes by words only; search by meaning works in the scheduled runs | low | accepted (D-069) | - |
| KI-093 | 2026-11-30 | Development | While the restore practice was built, the development database was upgraded to migration `0016` by mistake. Its data was checked and is intact; the script can now reach only the test database | low | open (founder: say if it should be undone) | - |
