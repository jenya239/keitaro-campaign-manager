# Keitaro campaign manager

Creates a Keitaro campaign with two streams, then edits the offer shares on a landing stream. Edits stay in a local mirror until you push them. Demo mode runs the same services against an in-memory tracker, so the project can be reviewed without a Keitaro account.

![Harbor demo campaign in the editor](demo/editor.png)

## Quick start

```bash
docker compose up --build
```

Open http://127.0.0.1:8080. Postgres, the API, and the UI are published on 127.0.0.1 only. They come up in demo mode. No API key is required. The fictional campaign **Harbor demo** (tracker id 510) is imported on startup.

```bash
make test          # unit, replay, contract, integration (needs Postgres)
make lint
make typecheck
make e2e           # Playwright; needs the API database and Python with the backend installed
make mutation      # mutmut on backend/app/domain only; not part of CI
```

`make test` reads `DATABASE_URL`. CI points the backend tests at `campaigns_test` and the browser tests at `campaigns_e2e_test`. A wipe refuses to run unless the database name ends with `_test`.

## What it does

**Create.** You give a name, a country code, and a Keitaro offer id. The app checks the offer, resolves a domain, a campaigns group, and a traffic source, then creates the campaign, a country-filtered redirect to Google, and a fallback stream that sends the remaining traffic to the offer. The steps are stored in an operation journal. The browser keeps the idempotency key until the create succeeds, so a lost response retries the same operation. The same key with a different request is rejected. If a later step fails, resume continues the same operation. A crash after the remote campaign exists is adopted by alias and does not create a second campaign.

**Edit.** Open a mirrored campaign and change offers on its landing streams: search, add, remove, bring back, and pin. Shares of unpinned active offers are recalculated locally. Nothing is sent until **Push to Keitaro**. After a write, push reads the stream back and keeps the draft if the offer set or the shares differ. An empty offer set, and active shares that do not sum to 100, are refused before any tracker call. A pinned share of 0 is allowed when the active shares still sum to 100. **Cancel** restores the last confirmed snapshot and does not read the tracker. **Fetch** reloads the campaign, but it is refused while a draft is unsaved. If Keitaro changed after the snapshot, push stops and shows the conflict instead of overwriting it. A second push, fetch, or cancel for the same campaign while one is running gets `409 busy`.

## Demo without a key

`KEITARO_MODE=fake` is the default. The fake tracker ships with fictional offers 101–108, domain 7, group 3, and source 4. Campaign 510 is the seeded editor example.

On a landing stream in demo mode the page can:

- replace the tracker stream with offer 108 at share 100, so the next push conflicts
- reject the next push once
- time out the next push once

Those controls return 404 when the mode is `real`.

## Real Keitaro

**Real-Keitaro verification is pending.** This repository has not been run against a live tracker.

Set these on the **backend only**. The browser never sees them.

```bash
KEITARO_MODE=real
KEITARO_URL=https://your-tracker.example
KEITARO_API_KEY=...
CAMPAIGN_NAME_PREFIX=test_ivanov_
SEED_DEMO=false
```

`KEITARO_MODE` is the only switch. Startup logs the mode, whether a key is present, and the prefix. It does not log the key or the URL.

`KEITARO_URL` is the tracker origin. Do not append `/admin` or `/admin_api/v1`. The client adds `/admin_api/v1`, sends `Api-Key`, and times out after 10 seconds. A commented example of an origin is in `.env.example`. The URL is not hardcoded in the application.

In real mode `CAMPAIGN_NAME_PREFIX` is required and must look like `test_<surname>_`. The API applies it once. Open, fetch, and push refuse a campaign whose name does not already start with it. Fake mode leaves the prefix optional. The create screen shows the prefix from `GET /api/health`.

```bash
CAMPAIGN_NAME_PREFIX=test_ivanov_ SMOKE_OFFER_ID=101 make smoke-real
```

That command is the live check to run once a key exists. It lists counts, then creates one prefixed campaign and runs fetch, add, push, remove, push, bring back, pin, cancel, and fetch. It does not print the key or response bodies, it does not edit other campaigns, and it does not delete. It exits non-zero when the key or the prefix is missing. It is not a CI job. Every property in [docs/keitaro-api-mapping.md](docs/keitaro-api-mapping.md) is unverified until that command succeeds. Contract tests use prepared responses. On 2026-12-05 the emulator at `keitaro-for-tests.etolegko.com` failed the TLS handshake (SSL alert 40 for TLS 1.2 and 1.3) and plain HTTP returned 500, so this repository does not claim a live run.

## Architecture

```text
browser (React)
    |  JSON, /api proxied by nginx in Compose
    v
api            FastAPI
    v
services       create, fetch, edit, push, cancel
    |                \
    v                 v
domain            KeitaroGateway
allocation        HttpxKeitaroGateway | FakeKeitaroGateway
editor rules
    v
Postgres       campaign, stream, and offer mirrors, plus the operation journal
```

Domain functions do not touch the database or the network. A database transaction is not held open across a Keitaro call.

## Features

- Campaign list (the local mirror), create, and open an existing tracker campaign by id
- Two-stream create: country redirect, then fallback offer
- Offer search, add, remove, bring back, pin, share redistribution
- Dirty state that survives a reload, push, cancel, fetch
- Conflict detection before overwrite
- Partial-failure resume for create
- Demo mode and a real HTTP client behind the same gateway interface

## Tests

| Layer | Where | Command |
|---|---|---|
| Unit and replay (no database) | `backend/tests/unit`, `backend/tests/replay` | `pytest tests/unit tests/replay` |
| Integration | `backend/tests/integration` | needs `DATABASE_URL` |
| Contract | `backend/tests/contracts` | prepared Admin API responses, not a live tracker |
| Browser | `frontend/e2e` | `make e2e` |
| Mutation | `backend/app/domain` only | `make mutation` (local, not CI) |
| Live tracker | `backend/scripts/smoke_real.py` | `make smoke-real` (manual, not CI, not yet run) |

The recorded share patterns VR-01..VR-13 are in `tests/replay` and again through the API in `tests/integration/test_replay_http.py`. n = 6 and n = 7 are covered as an explicit rounding decision, not as a replay. Details are in [docs/testing.md](docs/testing.md).

## Decisions

- Modular monolith. [ADR 001](docs/decisions/001-modular-monolith.md)
- Local mirror, edits staged until push. [ADR 002](docs/decisions/002-local-mirror-staged-editing.md)
- Remainder rule M1: floor division, extras to the last rows of the pre-change display order. [ADR 003](docs/decisions/003-rounding-m1.md)
- Cancel restores the last confirmed snapshot and does not re-fetch. [ADR 004](docs/decisions/004-cancel-snapshot.md)
- A remote change blocks push. No automatic delete. [ADR 005](docs/decisions/005-consistency-under-errors.md)
- One gateway interface, fake and HTTP. [ADR 006](docs/decisions/006-mock-adapter.md)
- Local locks only. Keitaro has no lock and no ETag, so two clients can still race between a read and a write. [ADR 007](docs/decisions/007-local-concurrency.md)
- A push may not send an empty offer set or active shares that do not sum to 100. A pinned zero is allowed when the rest still sum to 100. This is a local rule, not a live confirmation. [ADR 008](docs/decisions/008-push-share-rules.md)

Offer links are matched by `(stream, offer_id)`. The remote link id is stored and is not the identity. That resolves the research contradiction between matching by offer id and treating that match as only a hypothesis.

## Out of scope

Manual share entry, click statistics, trend charts, offer preview, a local offer catalogue, and user accounts. The original product mutated through GET links. This one does not.

## How this was built

Cursor cloud agents wrote the application, the tests, and the docs in this private repository. The design was fixed before the code. Tests were added before the behaviour they lock, including the later checks for push read-back, idempotency, create verification, the real-mode prefix, concurrency, share rules, the test-database wipe, and invalid tracker responses. Review aids used along the way, and not vendored, were axe-core in Playwright, mutmut on `backend/app/domain` (238 killed, 33 survived, 87.8%, not a CI gate), and the notes in `docs/ux-audit.md`. Demo data is fictional. No Keitaro key, real offer catalogue, or live tracker response was committed. The agents did not call a live Keitaro. Repository visibility was left private.

## Limitations

- No live Keitaro run. Every API property in the mapping doc is unverified. `make smoke-real` is ready for a later run and has not succeeded against a tracker.
- The tracker has no lock and no ETag. Two clients, or a change in the Keitaro UI, can still land between our read and our write. Push notices a mismatched offer set after the write and keeps the draft. It cannot prevent the race.
- Push share rules (no empty set, active shares must sum to 100, pinned zero allowed only then) are local. A live tracker might disagree.
- A missing field on a create read-back is reported as unverifiable. A wrong value fails verification and leaves the campaign in place. Nothing is deleted.
- React Router 6 has two `npm audit` findings. The only offered fix is React Router 7, a major upgrade, so it was not applied. See `docs/deployment.md`.
- Mutation testing is not in CI. Dark theme, 768 and 1920 widths, and 200% zoom were not checked.
- Inside Compose, uvicorn listens on 0.0.0.0 so nginx on the Docker network can reach it. The published ports are 127.0.0.1.

## Docs

- [Requirements](docs/requirements.md)
- [Architecture](docs/architecture.md)
- [Functional model](docs/functional-model.md)
- [State machine](docs/state-machine.md)
- [Data model](docs/data-model.md)
- [Keitaro mapping](docs/keitaro-api-mapping.md)
- [Assumptions](docs/assumptions.md)
- [Testing](docs/testing.md)
- [Deployment](docs/deployment.md)
- [Demo script](demo/script.md)
- [How this was built](docs/engineering-process.md)
