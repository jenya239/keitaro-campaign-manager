# Deployment

## Compose

From a clean checkout:

```bash
docker compose up --build
```

This starts Postgres 16, the API on port 8000, and nginx on port 8080. nginx serves the built UI and proxies `/api/` to the API. The API container runs `alembic upgrade head` before uvicorn. `KEITARO_MODE=fake` and `SEED_DEMO=true`, so http://localhost:8080 opens in demo mode with campaign 510 available.

The frontend waits until `GET /api/health` succeeds. The first request can still be slow while pip and the image build finish; that is the build, not a missing migration.

Stop with `docker compose down`. The database volume `pgdata` is kept. `docker compose down -v` deletes it.

## Without Docker

Requirements: Python 3.12, Node 22, Postgres 16.

```bash
python3 -m venv .venv
.venv/bin/pip install -e "./backend[dev]"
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

## Real tracker

Put `KEITARO_MODE`, `KEITARO_URL`, and `KEITARO_API_KEY` in the backend environment. Leave `SEED_DEMO` false. Do not put the key in the frontend image or in git. `.env` is gitignored. `.env.example` has empty secrets and a commented example of a tracker origin.

`KEITARO_URL` is the origin only. The client appends `/admin_api/v1`. Set `CAMPAIGN_NAME_PREFIX` when new campaigns must start with a fixed prefix, for example `test_ivanov_`. The create form shows that prefix.

Real-Keitaro verification is pending. Contract tests do not call the URL you configure, and this repository does not record a live run. When a key is available:

```bash
KEITARO_MODE=real KEITARO_URL=https://your-tracker.example KEITARO_API_KEY=... make smoke-real
```

That lists offers, domains, groups, and traffic sources and prints no key. Add `SMOKE_CREATE=1 SMOKE_OFFER_ID=<id>` to create one campaign through the same service, with the prefix applied. The script does not delete it. The command is not part of CI.

## What is not deployed

There is no worker, cache, or second service. One API process and Postgres are the deployment.
