# Changing a key or password

*Rotating* a secret means replacing it with a new one. Put the new value in every place listed, redeploy the API (and web if listed), run `check-config`, then delete the old one at the service. **Not yet tried on a real host.**

| Secret | Where it lives | Steps and side effects |
|---|---|---|
| Groq key | `.env`, Vercel, GitHub | New key in Groq's console; update; delete the old key |
| `JWT_SECRET` | `.env`, Vercel | Everyone is signed out |
| `APP_ENCRYPTION_KEY` | `.env`, Vercel, GitHub | Stored connections (Calendar, Gmail script key, alert keys) cannot be read with a new key and there is no re-encryption tool: disconnect and reconnect them afterwards (KI-090) |
| Database password (`nxtrole_app`) | Vercel, GitHub | `ALTER ROLE nxtrole_app LOGIN PASSWORD '...'` in Supabase's SQL editor, then update `DATABASE_URL`. Expect a minute of errors until the redeploy finishes |
| Database password (owner) | `.env.production`, GitHub | Reset in Supabase; update `MIGRATION_DATABASE_URL` |
| `SUPABASE_SECRET_KEY` | Vercel, GitHub | Create a new secret key in Supabase; update; delete the old one |
| Redis password | Vercel, GitHub | Reset in Upstash; update `REDIS_URL` |
| `VAPID_*` | Vercel (API), GitHub | `generate-vapid`; every device turns alerts on again |
| Google client secret | Vercel, GitHub | New secret in Google Cloud; update; reconnect Calendar |
| Sentry DSN, Langfuse keys | Vercel, GitHub | Make new ones at the service; update; delete the old |
| Gmail script key | The app | Settings, Connections, "Create new key"; paste the new script into Apps Script |
| MCP token | The app | Settings, Connections: revoke and create |
| Your sign-in password | The app | Settings, or `uv run python -m app.cli reset-password` |
| Backup key pair | GitHub variable, your password manager | Make a new pair; keep the old private key for 30 days, until the old backups are gone |
