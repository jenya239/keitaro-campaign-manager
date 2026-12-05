# Deployment

## Compose

From a clean checkout:

```bash
docker compose up --build
```

This starts Postgres 16, the API on port 8000, and nginx on port 8080. Those published ports bind to 127.0.0.1 only. Inside the API container, uvicorn still listens on 0.0.0.0 so nginx on the Compose network can reach it. nginx serves the built UI and proxies `/api/` to the API, so the browser is same-origin and CORS is not involved. The API container runs `alembic upgrade head` before uvicorn. `KEITARO_MODE=fake` and `SEED_DEMO=true`, so http://127.0.0.1:8080 opens in demo mode with campaign 510 available.

`KEITARO_MODE` is the only switch between the fake tracker and a real one. Real mode refuses to start unless `CAMPAIGN_NAME_PREFIX` looks like `test_<surname>_`. The startup log line names the mode, whether a key is present, and the prefix. It does not print the key or the tracker URL.

The frontend waits until `GET /api/health` succeeds. The first request can still be slow while pip and the image build finish; that is the build, not a missing migration.

Stop with `docker compose down`. The database volume `pgdata` is kept. `docker compose down -v` deletes it.

## Without Docker

Requirements: Python 3.12, Node 22, Postgres 16.

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.lock
.venv/bin/pip install -e ./backend --no-deps
createdb campaigns    # role and password must match DATABASE_URL
cp .env.example .env
.venv/bin/alembic -c backend/alembic.ini upgrade head
```

Run the API from `backend/` so the package imports resolve:

```bash
set -a && source .env && set +a
cd backend && ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another shell:

```bash
cd frontend && npm ci && npm run dev
```

The Vite server proxies `/api` to port 8000. Open http://127.0.0.1:5173.

## Tests

Export `DATABASE_URL` to a database the role can create tables in. Integration tests wipe the mirror tables only when the database name ends with `_test`.

```bash
make lint
make typecheck
make test
```

Playwright needs the backend package on `python3` (or set `PYTHON`) and Chromium:

```bash
cd frontend && npx playwright install chromium
PYTHON=.venv/bin/python DATABASE_URL=postgresql+psycopg://app:app@localhost:5432/campaigns_e2e_test make e2e
```

The browser suite wipes the mirror at startup. The wipe refuses to run unless the database name ends with `_test`. Create that database before the first run: `CREATE DATABASE campaigns_e2e_test OWNER app;`

## Dependencies

Python pins are `backend/requirements.txt` (the image) and `backend/requirements.lock` (tests, including the dev and mutation tools). Regenerate them with `pip-compile` from `backend/pyproject.toml`. The frontend uses `package-lock.json` and `npm ci`.

`npm audit` reports two findings in React Router 6 (`react-router` high, `react-router-dom` moderate): open redirects via a backslash or a tab in a redirect path, and constructor injection during SSR error hydration. The only fix npm offers is React Router 7.18.7, which is a major upgrade. This app does not use server rendering or `redirect()`, and its navigations are internal paths. The upgrade is deferred rather than forced.

## Real tracker

Put `KEITARO_MODE`, `KEITARO_URL`, and `KEITARO_API_KEY` in the backend environment. Leave `SEED_DEMO` false. Do not put the key in the frontend image or in git. `.env` is gitignored. `.env.example` has empty secrets and a commented example of a tracker origin.

`KEITARO_URL` is the origin only. The client appends `/admin_api/v1`. Real mode requires `CAMPAIGN_NAME_PREFIX` to look like `test_ivanov_`. The create form shows that prefix.

Real-Keitaro verification is pending. Contract tests do not call the URL you configure, and this repository does not record a live run. When a key is available:

```bash
KEITARO_MODE=real KEITARO_URL=https://your-tracker.example KEITARO_API_KEY=... \
  CAMPAIGN_NAME_PREFIX=test_ivanov_ SMOKE_OFFER_ID=101 make smoke-real
```

The command lists counts, then creates one prefixed campaign and runs fetch, add, push, remove, push, bring back, pin, cancel, and fetch. It prints no key and no response body, it does not edit other campaigns, and it does not delete. It is not part of CI. The property table in `docs/keitaro-api-mapping.md` stays unverified until that command succeeds.

## What is not deployed

There is no worker, cache, or second service. One API process and Postgres are the deployment.
