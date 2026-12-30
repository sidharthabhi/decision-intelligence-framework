# Decision Intelligence Framework

[![CI](https://github.com/sidharthabhi/decision-intelligence-framework/actions/workflows/ci.yml/badge.svg)](https://github.com/sidharthabhi/decision-intelligence-framework/actions/workflows/ci.yml)

An employee performance evaluation system for small and medium businesses. Owners upload a monthly Excel sheet; the system scores every employee, tracks their trend, and gives an **explainable** suggestion (**Hike**, **Retain** or **Under Review**) with a confidence level. The owner then records what they actually decided.

> **Decision support, not automation.** The system advises; people decide. Every suggestion shows its reasoning, and overriding it only asks for a written reason.

![Dashboard](docs/screenshots/dashboard.png)

---

## What it does

| | |
|---|---|
| **7 business types, 30 roles** | Petrol bunk, retail store, electronics showroom, pharmacy, mall management, warehouse, small office. Each role has its own metrics, weights and red-flag rules. |
| **Excel in, analysis out** | Download a template generated for your business, fill one sheet per role, upload. A 7-stage pipeline validates every row, upserts employees, scores them and saves the results. Months can be uploaded out of order; back-filling an earlier month re-analyses the months after it. |
| **Weighted scoring** | Each role's metrics are converted to 0–100 and combined with role-specific weights (all in [`weights.py`](backend/app/services/weights.py)). |
| **Zero-tolerance rules** | Some violations override everything. For example, one pharmacist prescription error or one forklift safety violation sets the score to 0 and forces *Under Review*. |
| **Trend analysis** | Least-squares slope over the monthly history, with a volatility check, gives *Improving*, *Stable* or *Declining*, or *Insufficient Data* when there are fewer than 3 months or the scores swing too much. It is written in pure Python, with no numpy. |
| **Confidence score** | Starts at 100% and loses points for short history, missing metrics, high volatility and red flags. The floor is 30%, and the breakdown is shown to the user. |
| **Decision log** *(v2.1)* | The owner records the final decision next to the system's suggestion. If they go against it, a reason is required. The log shows how often owners override the system. |
| **PDF reports** *(v2.1)* | A one-page performance report per employee: suggestion, reasoning, monthly scores, decision history. |
| **Team analytics** *(v2.1)* | Score by role, month-over-month change, trend mix, top performers, people who need attention, override rate. |

<table>
<tr>
<td><img src="docs/screenshots/team-analytics.png" alt="Team analytics"></td>
<td><img src="docs/screenshots/employee-panel.png" alt="Employee panel"></td>
</tr>
<tr>
<td><img src="docs/screenshots/decision-log.png" alt="Decision log"></td>
<td><img src="docs/screenshots/pdf-report.png" alt="PDF report" width="420"></td>
</tr>
</table>

## How a suggestion is made

```
monthly metrics ──► score (0-100) ──► trend over history ──► confidence ──► suggestion
                       │                                                       ▲
                       └── zero-tolerance violation / red flags ───────────────┘ (take priority)
```

| Score | Improving | Stable / not enough data | Declining |
|---|---|---|---|
| **≥ 85** | Hike | Retain | Retain |
| **70 – 85** | Retain | Retain | Under Review |
| **< 70** | Under Review | Under Review | Under Review |

Any red flag or zero-tolerance violation means **Under Review**, whatever the score.

## Tech stack

| Layer | |
|---|---|
| Backend | Python 3.12 · FastAPI · SQLAlchemy 2.1 · PostgreSQL 16 (JSONB) · Alembic · PyJWT + bcrypt · openpyxl · fpdf2 |
| Frontend | React 19 · Vite 8 · Tailwind CSS 3 · Chart.js · Axios · React Router 7 |
| Quality | pytest (150 tests, unit + API against Postgres) · Ruff · ESLint · GitHub Actions |
| Run / deploy | Docker Compose · nginx · Render blueprint |

```
backend/
  app/
    models/     SQLAlchemy tables: users, businesses, employees, monthly_performance,
                suggestions, owner_notes, decisions, upload_history
    schemas/    Pydantic request/response validation
    routers/    HTTP only: auth, business, employees, upload, analytics
    services/   Business logic, no HTTP: scoring, trend, confidence, suggestion,
                excel pipeline, PDF report, weights (single source of truth)
    utils/      JWT + password hashing, auth dependencies
  migrations/   Alembic
  tests/
frontend/
  src/pages/       Login, Signup, BusinessSetup, Dashboard, TeamAnalytics
  src/components/  EmployeePanel, modals, Toast, ProtectedRoute
```

## Run it

### With Docker (one command)

```bash
docker compose up --build
```

Open <http://localhost:8080> and log in with the demo account, **raj@example.com / SecurePass123!**. It comes with six months of sample data for a petrol bunk with eight employees, and is read-only because its password is public. Sign up for your own account to upload data.

### Without Docker

You need Python 3.12, Node 20.19 or newer, and PostgreSQL.

```bash
# backend
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                   # set DATABASE_URL and SECRET_KEY
python scripts/migrate.py                              # create / upgrade tables
python seed.py --with-data                             # optional demo login + sample data
python run.py                                          # API on http://localhost:8000 (docs at /docs)

# frontend (second terminal)
cd frontend
npm install
npm run dev                                            # http://localhost:5173
```

**Upgrading from v2.0?** Your existing database works as it is. `python scripts/migrate.py` detects the v2.0 tables, marks them as the baseline and adds only the new `decisions` table.

### Tests

```bash
cd backend
createdb dif_test
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/dif_test pytest
ruff check .
```

## Deploy (Render, free tier)

1. Create a free project on [Neon](https://neon.com) and copy its connection string. Pick the region closest to your Render services.
2. On Render: **New → Blueprint**, pick this repo. [`render.yaml`](render.yaml) creates the API and the site.
3. When it asks for values:
   - `DATABASE_URL` = the Neon connection string. It contains a password, so never commit it.
   - `CORS_ORIGINS` = the site URL, e.g. `https://dif-web.onrender.com`
   - `VITE_API_URL` = the API URL, e.g. `https://dif-api.onrender.com`
4. The API runs migrations on every start. `SEED_DEMO=true` loads the demo login so visitors can try it. Set it to `false` for a real business.
5. If your API address is not `https://dif-api.onrender.com`, change it in the site's `Content-Security-Policy` in `render.yaml`, or the browser will block the API.

**Moving an existing deployment to Neon:** set `DATABASE_URL` on the `dif-api` service to the Neon string first, then merge this change. Tables and demo data are created on start. To keep other data, copy it with `pg_dump` and `pg_restore` before switching.

Free Render services sleep when idle, so the first request after a while takes about a minute. Don't keep the API awake with a ping service: its health checks would keep Neon running too and use up the free compute hours.

## API

Interactive docs at `/docs` when `ENVIRONMENT` is not `production` (in production, `/docs` and `/openapi.json` are switched off). Every endpoint below needs a bearer token except signup, login and refresh.

| | |
|---|---|
| `POST /api/v1/auth/signup` · `login` · `refresh` · `GET /me` | Authentication (30-day access token; `POST /logout` ends the session) |
| `GET/POST/PUT/DELETE /api/v1/business` · `POST /change-type` · `GET /roles` | Business setup |
| `GET /api/v1/upload/template?month=&year=` · `POST /api/v1/upload` · `GET /history` | Excel template, upload, upload history |
| `GET/POST /api/v1/employees` · `GET/PUT /{id}` · `POST /{id}/inactive` · `/reactivate` | Employees |
| `GET/POST /api/v1/employees/{id}/notes` · `/decisions` · `GET /{id}/report.pdf` | Notes, decision log, PDF report |
| `GET /api/v1/analytics/dashboard` · `/team` · `/decisions` · `/employee/{id}/history` | Analytics |
| `GET /health` | Liveness and database check |

## Security

- **Access:** every endpoint except signup, login and refresh needs a token, and each query is limited to the caller's own business. Users have a role: `owner` can change data, `viewer` is read-only. `tests/test_security.py` checks both on every route.
- **Sessions:** bcrypt password hashes; logging out ends the session on the server.
- **Limits:** rate limits on login, signup, uploads, PDF reports and the API as a whole. Counters are in memory, so use one API process. Behind a proxy, set `CLIENT_IP_HEADER` to a header that the proxy always overwrites.
- **Input:** length and character checks on all text, strict checks on every Excel cell and header, and caps on file size, unpacked size and rows.
- **Not included:** password reset and email verification (both need an email service).

## Changelog

### Unreleased

- **Database:** the deployment now uses Neon instead of Render's free Postgres, which expires after 30 days.
- **Scoring fixes:** in 13 roles, one or two weighted metrics read a column that was not in the Excel template, so everyone got the same fixed score for them. Eight now use the matching column. Six had no column, so the templates of electronics cashier and inventory staff, pharmacy cashier and store manager, and mall housekeeping and maintenance have a new one: download them again. High scorers whose score keeps falling are no longer described as "maintaining excellent standards".
- **After upgrading:** run `python scripts/recalculate.py` once (or start the API once with `RECALCULATE=true`) to re-score months that are already stored.
- **Fixed:** the Inactive tab was always empty, so nobody could be reactivated there.

- **Security:** read-only demo role, server-side logout, rate limits, stricter input and upload checks, CSP and HSTS, dependency updates. Everyone has to log in again once after upgrading.
- **Changed:** an Excel file with missing columns, or with unreadable or negative values, is now rejected with a list of the problems. Before, these were scored as if they were perfect or zero.
- **Fixed:** refreshing during business setup, or opening the site while the API was waking up, logged people out. Changing the business type now also deletes the upload history, as the warning says.

### v2.1

- **New:** decision log with override reasons, PDF reports, Team Analytics page, demo data seeding.
- **Upgrades:** Python 3.12, FastAPI 0.166, SQLAlchemy 2.1, psycopg 3, React 19.3, Vite 8.4. The unmaintained `python-jose`/`passlib` were replaced with PyJWT + bcrypt; existing passwords keep working. pandas and numpy were removed.
- **Production:** Alembic migrations, Docker Compose, GitHub Actions CI, config checked at startup (the default secret key is refused in production), CORS from env, `/health` checks the database, request logging, security headers.
- **Fixes:**
  - The team trend chart showed the *oldest* 12 months instead of the latest 12.
  - Back-filling an earlier month used later months to compute its trend, and later months were not re-analysed. Back-fills also reactivated employees who had left.
  - Re-uploading a month counted absent employees as missing twice. Missing-month counts are now recomputed from the data, so a corrected file fixes them, and an overwrite replaces the whole month.
  - Uploads lost rows from Excel files whose sheet-size tag was wrong (some exporters write a bad one).
  - The "sales below 60% of target" red flag never fired.
  - The volatility rule stopped employees with about 4 months of data from getting a Hike.
  - Employee lists and the dashboard ran 2–3 queries per employee; they now run a fixed handful.
  - Uploads were rejected for years after 2030.
  - PDF and template downloads could break on quotes or non-ASCII names; reports use a Unicode font (DejaVu Sans, licence in `backend/app/assets/fonts`).

### v2.0

Full-stack rebuild: FastAPI + React, 7 business types, Excel pipeline, explainable suggestions.

## Scope

This is a portfolio project built to show end-to-end system design: data ingestion, rule-based scoring, explainability, and a polished UI. Scoring is rule-based and transparent by design; there is no machine-learning model. The weights and thresholds in `weights.py` are reasoned defaults, not values validated against real HR outcomes. Review them before using this with a real team, and follow local labour law.

## License

MIT. See [LICENSE](LICENSE).
