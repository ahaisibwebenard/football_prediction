# PredictPro

Live football fixtures, explainable match and goal probabilities, a daily Hottest 10 forecast page, and an audited administration panel.

**Stack:** Python 3.12+, FastAPI, SQLAlchemy, PostgreSQL, Alembic, native JavaScript ES modules, responsive CSS, and locally bundled Chart.js 4.4.8. The frontend uses the clean HTML/CSS/JavaScript option in the specification. FastAPI serves both frontend and API from one origin, so no Node installation, frontend build, CORS configuration, or second server is required.

**Predictions are statistical estimates, not guarantees, and not betting advice.**

## Start on Windows with VS Code

1. Extract the ZIP. In VS Code, select **File → Open Folder → PredictPro**. Open a PowerShell terminal inside this folder. Install Python 3.12 or newer first if `python --version` does not show a suitable version.
2. Run the following commands, one line at a time. Calling the virtual environment's Python directly avoids PowerShell activation-policy problems.

   Before running the seed command, set a private `SEED_ADMIN_USERNAME` and a unique `SEED_ADMIN_PASSWORD` in `.env`. No shared initial password is provided; keep `.env` out of source control.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/init_env.py
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m backend.seed.seed
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

3. Open **http://127.0.0.1:8000**. Use this hostname consistently: development CSRF checks expect the `APP_URL` in `.env`, which defaults to `http://127.0.0.1:8000`.
4. Sign in with the administrator credentials you set in `.env`. The server requires a new password before any protected feature can be used. Choose a unique password of at least 10 characters and at most 72 UTF-8 bytes. Passwords are bcrypt-hashed in the database.
5. Create a normal user through **Create an account** on the sign-in screen, or create one in the administrator's **Manage users** page. Administrator-created users must change their initial password too.

Do not rerun `init_env.py` to rotate an existing key: it deliberately preserves existing configuration. To change environment values, edit `.env` and restart the server. Keep this file out of source control.

## Start on Linux or macOS

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/init_env.py
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m backend.seed.seed
.venv/bin/python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

The same URL and initial administrator credentials apply. Stop the server with Ctrl+C. Create a PostgreSQL database and set `DATABASE_URL` in `.env` before running migrations. Repeating the migration and seed commands preserves existing accounts and does not reset administrator passwords.

## Included data and first use

Initialization creates the first administrator and site settings; it does not create matches, teams, leagues, predictions, or user activity. It removes previously seeded synthetic matches and their demo leagues. The bundled sample generator exists only for automated tests. No demo fixture is used as a real match or prediction.

## Live fixtures and results

1. Obtain your own football-data.org API token and confirm which competitions your plan permits.
2. Set `FOOTBALL_API_KEY` in `.env`, or sign in as admin and save it under **Admin → Site settings**. The form never returns an existing key. A saved empty key disables live sync even if an environment key exists; a blank form field retains the current saved key.
3. `FOOTBALL_COMPETITIONS=ALL` discovers every competition available to your football-data.org key (including Champions League `CL` and Europa League `EL` if your plan includes them). Set an explicit comma-separated list such as `PL,CL,EL` to restrict the sync. The server fetches on startup and every 15 minutes by default (`FOOTBALL_SYNC_INTERVAL_SECONDS`); the same scope can be changed in Admin → Site settings.
4. The connector uses `/v4/competitions` to discover accessible codes, then `/v4/competitions/{code}/matches` to import scheduled fixtures and finished results, deduplicate external IDs, and create forecasts for upcoming matches. Provider plan limits determine the available leagues; the app does not scrape the LiveScore website or invent unsupported competitions. In-play, suspended, and unknown statuses are not mislabeled as scheduled or finished.
5. Without a valid key or if the provider is unavailable, the dashboard shows no live fixtures and Site settings displays the latest sync status. It never substitutes synthetic fixtures. Provider coverage, rate limits, and historical results depend on your API plan. The daily shortlist opens on the next available matchday when no fixture is scheduled today.

To sync once from a terminal:

```powershell
.\.venv\Scripts\python.exe -m backend.worker --once
```

The web process refreshes automatically. If you run the optional worker separately, disable the in-process loop with `FOOTBALL_SYNC_ENABLED=false` to avoid duplicate provider requests:

```powershell
.\.venv\Scripts\python.exe -m backend.worker --interval 900
```

Linux/macOS equivalents use `.venv/bin/python`. Run one web worker with PostgreSQL. Follow a match before kickoff to receive its full-time notification when a later sync records the result. The browser polls notifications every 60 seconds while signed in. Notifications are in-app, not email or push alerts.

## Model and interpretation

The independent Poisson goal model calculates a score grid for 0–24 goals per team, normalizes its numerical mass, and derives Home/Draw/Away, Over/Under 1.5, 2.5 and 3.5, Both Teams To Score, expected goals, and the most likely exact score probabilities. The **Hottest 10** page ranks upcoming provider-sourced fixtures by their strongest estimated result or goals market; it is a probability ranking, not a guarantee or betting-value claim. Competitions are labeled and sorted by the provider's country/area metadata.

Each fixture receives a clear form-based pick from match result, goal totals, and both-teams-to-score markets. The selected pick must have model fair odds of at least 1.50; lower-priced selections are not recommended or shown as picks. Games to Watch shows a combined model fair price only when the displayed picks multiply to at least 10.00. These are estimates from historical results, not current BetPawa bookmaker quotes or a promise of profit. The project has no documented BetPawa odds feed configured, so actual prices must be checked with the bookmaker.

Corner forecasts are intentionally not shown: football-data.org's configured competition-match feed does not provide the historical match corner counts needed to estimate them responsibly. No corner data is invented. Other player or match-stat markets are likewise omitted unless a data provider supplies suitable historical inputs.

Features use only real completed matches in the same competition and data source with kickoff strictly earlier than the target fixture, within a two-year window. Synthetic test fixtures are excluded from model calibration and are never seeded for normal app use.

- League home and away goal means shrink toward 1.45 and 1.15 using 20 pseudo-matches. The separate rates encode home advantage.
- Each team's last ten scoring and conceding records shrink toward the league mean using five pseudo-matches. The displayed form guide shows the latest five, oldest first.
- Elo starts at 1500, updates chronologically with K=24, and uses a 65-point home adjustment when updating match expectations.
- Capped Elo, recent points-per-match and up to five earlier head-to-head meetings adjust expected goals. Expected goal means are capped between 0.2 and 4.5 for numerical stability.
- “Higher”, “Moderate” and “Low” confidence combine the largest outcome probability with recent-match sample counts. These are descriptive labels, not calibrated confidence intervals.
- Recommended picks are the most probable modeled market among selections whose model fair odds are at least 1.50. They are form-based estimates, not evidence of value against live bookmaker prices.

**Calibrate model** performs walk-forward grid selection of the Elo multiplier using real earlier results. It persists a versioned model setting for **new snapshots only**. Existing forecasts remain unchanged. Its report is a tuning-set score, not independent test accuracy. The predictor is an explainable Poisson/Elo statistical model, not a generative AI service; it needs real historical results and does not guarantee outcomes.

Predictions are immutable snapshots; result reconciliation updates evaluation fields. Sync also fills missing forecasts for stored upcoming fixtures when provider access is temporarily unavailable. For recent finished fixtures without a saved pre-kickoff snapshot, the app can reconstruct a clearly marked historical backtest from earlier results; it is not represented as a prediction that was actually recorded before kickoff and is kept out of live accuracy. The Past results page shows correct counts and percentages separately for live calls and historical backtests. Brier loss is the sum of squared errors across the three outcome probabilities, ranging from 0 to 2; lower is better. Real-world accuracy comes only from prospective live predictions. Injuries, lineups, player availability, weather and correlated goals are not modeled.

## Account recovery and support

**Forgot password:** enter the registered email. The response stays generic, whether or not an account exists. A random, single-use link expires after 30 minutes. Only the token's SHA-256 digest is stored. A successful reset invalidates all existing sessions and clears login locks. Suspension remains in force until an administrator activates the account.

**Local email:** without SMTP, development writes the recovery email into `backend/outbox/*.eml`, which is excluded from the archive and never served by the web server. Open the latest file locally and copy its link. Links use a URL fragment so their token is not placed in HTTP access-log query strings. You do not need a real SMTP account for local recovery testing.

**Production email:** set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` and `SMTP_STARTTLS` as appropriate for your provider. STARTTLS defaults to enabled. SMTP is optional at startup; password-reset emails cannot be delivered until it is configured, and delivery failures are logged while the public response stays generic. Administrators can use Manage users for account recovery in the meantime. Actual email delivery needs valid credentials and sender-domain configuration. Production still requires an HTTPS `APP_URL`. Update the initial admin email to an address you control.

**Administrator recovery:** Manage users offers a one-time link, a randomly generated temporary password, and activation/unlock. Temporary passwords are displayed once, stored only as bcrypt hashes, and require a change after login. Recovery revokes existing sessions. Existing reset tokens are invalidated when replaced or when a password changes.

**Impersonation:** “Log in as” is available for active USER accounts that have no lock or forced password change. A prominent banner identifies the user and offers **Return to admin**. The signed token binds the impersonation to the original administrator's active session and account version. Admin routes and password changes are blocked during impersonation. Start and return are audited. A revoked or demoted administrator loses the ability to continue that impersonation. If a target is suspended during support, the administrator can sign in normally again.

**Audit:** sensitive admin operations record actor identity, action, target, UTC timestamp, and request IP. Passwords, reset tokens and API-key contents are omitted. Audit rows survive account deletion. The panel does not offer log deletion. These are application audit records, not a tamper-proof external ledger.

## Security and operations

JWTs are signed, expiring, httpOnly cookies; server-side session records support logout and revocation. Cookies use SameSite Strict and become Secure with the `__Host-` prefix in production. Password changes rotate account versions and invalidate other sessions. Authenticated writes require a session-bound `X-CSRF-Token` and same-origin validation. Public authentication writes require JSON and reject foreign Origin headers; no cross-origin CORS access is enabled.

Login and recovery rate limits use shared PostgreSQL counters, rather than per-process memory. Five failed passwords lock an account for 15 minutes. Password hashing uses bcrypt cost 12. Pydantic validates payloads; SQLAlchemy binds query parameters; output is escaped before HTML insertion. The app applies a CSP, frame denial, content-type protection and production HSTS. Validation responses omit submitted input. PostgreSQL foreign keys and explicit transaction completion prevent broken references and false success responses.

Use a managed PostgreSQL database with backups and encryption. Protect the database and backups: administrator-configured provider keys are stored in the settings table and require database/access controls. Keep JWT and SMTP secrets in environment variables. Database migrations must run before application startup.

The code includes security controls and automated checks, but this delivery is not an independent penetration test or a certification of production readiness. Review dependency updates and your hosting configuration before exposing a deployment. Bootstrap the administrator privately and change the initial password before allowing public access.

## Tests and verification

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
```

Linux/macOS:

```bash
.venv/bin/python -m pytest backend/tests -q
```

Tests require `TEST_DATABASE_URL` to point to an isolated PostgreSQL database and never use the configured production database. They cover password hashing, forced first-login change, logout revocation, roles, CSRF/origin checks, validation, injection-shaped searches, login locks and rate limits, recovery expiry and reuse, recovery session revocation, user management, profile/favorites, audited impersonation/return, last-admin protection, probability normalization, snapshot integrity, chronological feature isolation, duplicate-safe notifications, catalog constraints, maintenance, mocked live ingestion, daily forecast markets, and no-demo fallback.

Optional first-party JavaScript syntax checks require Node 20+ (Node is not needed to run the app):

```bash
python scripts/check_frontend.py
```

See [VERIFICATION.md](VERIFICATION.md) for test results and smoke checks, and [FEATURE_CHECKLIST.md](FEATURE_CHECKLIST.md) for the acceptance walkthrough and measured limits. Browser visual/keyboard verification was unavailable in the authoring environment because its preview runtime could not access Python. Live HTTP provider calls and actual SMTP delivery require your credentials; tests substitute deterministic provider responses and capture email delivery.

## Deployment

**Render:** the committed blueprint creates a managed PostgreSQL database and supplies its connection string through `DATABASE_URL`. Set the exact HTTPS `APP_URL`, an explicit `ALLOWED_HOSTS` list, `APP_ENV=production`, a fresh random `JWT_SECRET`, and a private bootstrap administrator password in the host's environment. Configure SMTP if users need email-based password recovery; it is not required for the web service to start. Set `FOOTBALL_API_KEY` and `FOOTBALL_COMPETITIONS` for live fixture imports. Never put real passwords or API tokens in `render.yaml` or commit them. Without the provider key, existing fixtures can still be scored, but no new fixtures are imported. Install with `pip install -r requirements.txt`. Run migrations and seed on the running service before starting:

```bash
python -m alembic upgrade head
python -m backend.seed.seed
python -m uvicorn backend.main:app --host 0.0.0.0 --port "$PORT" --workers 1
```

Run migrations and seeding at service startup after the database is available. Protect initial access while changing the bootstrap password. The single web process syncs configured competitions every 15 minutes.

**Railway:** use a Python service and managed PostgreSQL, then use the same environment and migration/start sequence. Review the provider's current backup and startup documentation.

**Vercel:** the committed `vercel.json`, `pyproject.toml`, and `api`-free FastAPI entrypoint support Vercel's Python runtime. The application is intentionally still FastAPI: converting this full authenticated application to Django would be a separate rewrite, not a database-only change. Vercel Functions are stateless, so use Neon/PostgreSQL.

1. Create a Neon database through Vercel's Marketplace integration, or connect an existing Neon project. Keep the database in the same region as the Vercel Functions.
2. In Vercel Project Settings, set `APP_ENV=production`, `APP_URL=https://your-production-domain`, `ALLOWED_HOSTS=your-production-domain,*.vercel.app`, `JWT_SECRET` to a fresh random value of at least 32 characters, `SEED_ADMIN_USERNAME`, `SEED_ADMIN_PASSWORD`, `SEED_ADMIN_EMAIL`, and `CRON_SECRET` to a separate random value. The Neon integration supplies `POSTGRES_URL` and `POSTGRES_URL_NON_POOLING`.
3. Set `FOOTBALL_SYNC_ENABLED=false` for the Vercel deployment. The committed cron invokes `/api/cron/sync` every 15 minutes with `CRON_SECRET`; Vercel's cron scheduler is available on all plans. A live football API key remains optional.
4. Deploy. `buildCommand` runs Alembic against `POSTGRES_URL_NON_POOLING` and then the idempotent seed command. The runtime uses the pooled `POSTGRES_URL` with a serverless-safe `NullPool`.
5. Confirm `/api/health`, sign in with the bootstrap administrator, change the initial password, and verify the cron log. Preview deployments receive their own Neon branch when using the Vercel/Neon integration.

The Vercel setup does not run a persistent in-process sync loop. It uses a protected HTTP cron instead. PostgreSQL is the durable database; Vercel's filesystem remains ephemeral. Keep secrets in Vercel environment variables and never commit them.

Official references:

- https://docs.football-data.org/general/v4/competition.html
- https://docs.football-data.org/general/v4/match.html
- https://render.com/docs/deploy-fastapi
- https://render.com/docs/disks
- https://docs.railway.com/volumes

## Source navigation

`backend/routes` exposes API endpoints. `controllers` handles serialization and shared actions. `services` contains modeling, data ingestion and recovery delivery. `models` defines records. `middleware` checks sessions, roles and CSRF. `utils` contains password/token/rate utilities. `seed` contains bundled data and its deterministic generator. `migrations` contains the frozen initial SQL schema. `frontend` contains independent pages, shared components, state hooks, API services, styles and the complete vendored chart distribution.

See [API.md](API.md) for the endpoint reference. Interactive OpenAPI docs are at **http://localhost:8000/api/docs** in development (the optional Swagger UI requires internet); they and its OpenAPI schema are disabled in production. Direct API clients must send the CSRF token returned by login or `/api/auth/me` on authenticated writes.
