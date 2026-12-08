# Deploy ReviewGate to Vercel

ReviewGate uses Vercel's [FastAPI framework preset](https://vercel.com/docs/frameworks/backend/fastapi): `app.py` exports the ASGI application, `requirements.txt` declares Python dependencies, and the app mounts the same frontend files used by the local CLI. It does not run a long-lived HTTP server inside a function.

## Git import

1. In the Vercel project dashboard, create a project and import this repository.
2. Select **FastAPI** as Framework Preset (leave it if auto-detected), the repository root as Root Directory, and the default production branch. Leave **Install Command**, **Build Command**, and **Output Directory** on their defaults. There is no frontend build step.
3. Leave environment variables unset for the database-free demo and deploy. Verify the project URL, `/api/report`, and that recording a demo review works and survives refreshing the same tab.

The default hosted audit uses **browser session storage**. It is not shared, is not saved by Vercel, and resets when the tab session ends. This mode does not require a database, an account for a second service, or an environment variable. Browser storage being blocked falls back to temporary in-memory UI state.

## Optional Postgres-backed review sessions

Use a disposable demo database you control. Review notes must be fictional, not customer or personal data. Preview and production should have separate databases or schemas. Apply [the migration](../migrations/001_reviews.sql) once in your database's SQL console, then set these in the corresponding Vercel environment and redeploy:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Your Postgres connection URL. Use a pooled URL with TLS for hosted Postgres. Keep it out of Git and client code. |
| `REVIEWGATE_SESSION_SECRET` | An unguessable secret of at least 32 characters. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Keep the same secret across deployments of the same environment. |

A signed, Secure, HttpOnly cookie scopes every read and write to one browser session. There is no login or cross-device history. Clearing the cookie or rotating the signing key disconnects the browser from its prior audit. Records remain in the database until its operator purges them; configure retention and rate limits if making a durable demo public. If a configured database is unavailable, the benchmark still works but the UI disables review recording. No automatic database, migration, or paid resources are created by the app.

## Verify the hosted entry point locally

Install the deployment dependencies and run the ASGI entry point. In Windows PowerShell:

```powershell
py -3 -m pip install -r requirements.txt
py -3 -m uvicorn app:app --port 8765
```

Open <http://127.0.0.1:8765>. The server uses browser storage unless both database credentials are configured. The original stdlib SQLite CLI is documented in [RUN.md](RUN.md).

For the optional ASGI test client install `httpx` before using the normal Python test suite. For real-Postgres tests, point `REVIEWGATE_TEST_DATABASE_URL` at a disposable local database named `reviewgate_test`; without it the real database test is skipped. Browser smoke against the hosted path is available with `py -3 scripts/smoke_browser.py --hosted` after installing Playwright as described in [RUN.md](RUN.md).
