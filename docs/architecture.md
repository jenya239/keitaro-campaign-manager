# Architecture

A modular monolith. One FastAPI process owns the rules and the mirror. The browser talks only to that process. Keitaro is reached only from the backend.

```text
browser (React)
    |  HTTPS JSON, same origin via the frontend proxy
    v
api          FastAPI routes, pydantic bodies, status codes
    |
    v
services     create campaign, fetch, editor mutations, push, cancel
    |                \
    v                 v
domain            integrations.keitaro
allocation        Protocol
editor rules      HttpxKeitaroGateway   FakeKeitaroGateway
ordering
    |
    v
persistence   SQLAlchemy 2, Postgres, Alembic
```

## Request path

Routes validate shapes and call one service function. Services do not import FastAPI. Domain functions do not import services, SQLAlchemy, or HTTP. The gateway implementation is constructed once at startup from `KEITARO_MODE` and stored on `app.state`.

## Processes

`docker compose up` starts Postgres, the API on port 8000, and nginx on port 8080. nginx serves the built UI and proxies `/api/` to the API. Alembic runs in the API container before uvicorn. The UI container waits until `GET /api/health` succeeds.

Demo mode is the default. `FakeKeitaroGateway` lives in the API process. It is not a separate service.

## Create campaign

The service walks the journal in `state-machine.md`. Bindings are resolved, not invented:

- Domain: `domain_id` on `POST /campaigns`. This is the campaign URL domain. The domain index campaign is a different field and is left alone.
- Group and traffic source: required ids on the same body, chosen from the live lists.
- Streams: two `POST /streams` calls, forced redirect first, default landings second, because position rotation checks forced streams before the default stream.

## Editor

The browser loads the mirror. Mutations call the editor service, which loads rows, runs a pure function, and saves. Push and fetch are the only editor calls that touch Keitaro. The fingerprint compared on push is a SHA-256 of the canonical JSON array of `{id, offer_id, share, state}` sorted by offer id.

## Errors

| Situation | HTTP | Code |
|---|---|---|
| Bad body | 422 | validation from pydantic |
| Unknown local id | 404 | `not_found` |
| Unknown offer, or remote 404 | 404 | `not_found` |
| Duplicate add, dirty fetch, non-editable stream, conflict | 409 | `duplicate_offer`, `dirty`, `not_editable`, `remote_conflict` |
| Pinned sum above 100 | 422 | `pinned_over_100` |
| Tracker rejected the body | 502 | `keitaro_rejected` |
| Tracker timeout, connection error, or 5xx | 502 | `keitaro_unavailable` |
| Real mode without URL or key | 503 | `keitaro_not_configured` |

The response body is `{"error": {"code", "message", "details"}}`. `details` for a conflict includes `base`, `remote`, and `local`. Messages do not include the API key.

## Configuration

| Variable | Role |
|---|---|
| `DATABASE_URL` | SQLAlchemy URL. |
| `KEITARO_MODE` | `fake` (default) or `real`. This is the only mode switch. Startup logs the mode, whether a key is present, and the prefix. It does not log the key or the URL. |
| `KEITARO_URL` | Tracker origin, no path. Used only when mode is `real`. |
| `KEITARO_API_KEY` | Sent as `Api-Key`. Backend only. |
| `CORS_ORIGINS` | Comma-separated browser origins. Default is the local Vite origins. The Compose UI is same-origin and does not need CORS. |
| `LOG_LEVEL` | Default `INFO`. |
| `SEED_DEMO` | When true, and mode is `fake`, startup imports fictional campaign 510 if it is not already mirrored. Compose sets this. Tests leave it false. |
| `CAMPAIGN_NAME_PREFIX` | Optional in fake mode. Required in real mode, and it must look like `test_<surname>_`. A new campaign name that does not already start with it gets it once, before the operation is stored. Real-mode open, fetch, and push refuse a campaign whose name does not start with it. |

## Frontend

Three routes: `/` the campaign list, `/campaigns/new` create, `/campaigns/:id` the editor. The typed client in `src/api` is the only fetch wrapper. There is no global store. After each mutation the page replaces its state with the response.

Visible states, and the only ones the screens render: loading, error, empty, unsaved (dirty), saved (clean), sync error, conflict, and Keitaro unavailable. A control that does not call the API is not rendered.
