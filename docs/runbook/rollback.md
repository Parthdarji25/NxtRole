# Rolling back a release

*Rollback* means putting the previous working version back. **Not yet tried on a real host.** Try it once after your second release, so that you know the buttons before you need them.

## The code (most cases)

1. Vercel, the project that broke (web or API), **Deployments**.
2. Pick the last deployment that worked, open its menu, choose **Instant Rollback** (or **Promote to Production**).
3. If both changed in the same release, roll back both: web first, then API.
4. Smoke test: sign in, Today, Jobs, one change and Undo.
5. The scheduled runs use `main`, not Vercel. If the broken change affects them, switch them off (`NXTROLE_SCHEDULE` = `off`) until `main` is fixed.
6. Fix on the laptop, run the checks, push, and confirm Vercel's new deployment is the one in use (a rollback can stop new pushes from taking over until you promote one).

## The database

**Do not run a down-migration on production.** Migrations only add things, so the previous code works with the newer structure. If a migration damaged data:

1. Switch off the schedules and stop using the app.
2. Restore the latest good backup into a **new** project ([backup-restore.md](backup-restore.md)).
3. Check it, then point `DATABASE_URL` and `MIGRATION_DATABASE_URL` at the new project in Vercel and GitHub, and redeploy.
4. Keep the damaged project until you are sure; it may hold changes made after the backup.

Everything changed after that backup is lost unless you copy it by hand. For one wrong change made inside the app, use **Undo** (or the card's history) instead: it loses nothing else.
