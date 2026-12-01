# Keitaro campaign manager

Creates a Keitaro campaign with two streams, then edits the offer shares on a landing stream. Edits stay in a local mirror until you push them. Demo mode runs the same services against an in-memory tracker, so the project can be reviewed without a Keitaro account.

![Harbor demo campaign in the editor](demo/editor.png)

## Quick start

```bash
docker compose up --build
```

Open http://localhost:8080. Postgres, the API, and the UI come up in demo mode. No API key is required. The fictional campaign **Harbor demo** (tracker id 510) is imported on startup.

```bash
make test          # unit, replay, contract, integration (needs Postgres)
make lint
make typecheck
make e2e           # Playwright; needs the API database and Python with the backend installed
make mutation      # mutmut on backend/app/domain only; not part of CI
```

`make test` reads `DATABASE_URL`. The default matches `.env.example` and the Compose database name `campaigns`, but the test suite uses whatever URL you export. CI points it at `campaigns_test`.

## What it does

**Create.** You give a name, a country code, and a Keitaro offer id. The app checks the offer, resolves a domain, a campaigns group, and a traffic source, then creates the campaign, a country-filtered redirect to Google, and a fallback stream that sends the remaining traffic to the offer. The steps are stored in an operation journal. If a later step fails, resume continues the same operation and does not create a second campaign.

**Edit.** Open a mirrored campaign and change offers on its landing streams: search, add, remove, bring back, and pin. Shares of unpinned active offers are recalculated locally. Nothing is sent until **Push to Keitaro**. **Cancel** restores the last confirmed snapshot and does not read the tracker. **Fetch** reloads the campaign, but it is refused while a draft is unsaved. If Keitaro changed after the snapshot, push stops and shows the conflict instead of overwriting it.

## Demo without a key

`KEITARO_MODE=fake` is the default. The fake tracker ships with fictional offers 101–108, domain 7, group 3, and source 4. Campaign 510 is the seeded editor example.

On a landing stream in demo mode the page can:

- replace the tracker stream with offer 108 at share 100, so the next push conflicts
- reject the next push once
- time out the next push once

Those controls return 404 when the mode is `real`.

## Real Keitaro

Set these on the **backend only**. The browser never sees them.

```bash
KEITARO_MODE=real
KEITARO_URL=https://your-tracker.example
KEITARO_API_KEY=...
SEED_DEMO=false
```

`KEITARO_URL` is the tracker origin, without `/admin_api/v1`. The client sends `Api-Key` and times out after 10 seconds. This repository has not been run against a live tracker. Requests are checked against the Admin API document in contract tests with fictional responses. Rows that a live tracker might still reject are marked **unconfirmed** in [docs/keitaro-api-mapping.md](docs/keitaro-api-mapping.md).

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

The recorded share patterns VR-01..VR-13 are in `tests/replay` and again through the API in `tests/integration/test_replay_http.py`. n = 6 and n = 7 are covered as an explicit rounding decision, not as a replay. Details are in [docs/testing.md](docs/testing.md).

## Decisions

- Modular monolith. [ADR 001](docs/decisions/001-modular-monolith.md)
- Local mirror, edits staged until push. [ADR 002](docs/decisions/002-local-mirror-staged-editing.md)
- Remainder rule M1: floor division, extras to the last rows of the pre-change display order. [ADR 003](docs/decisions/003-rounding-m1.md)
- Cancel restores the last confirmed snapshot and does not re-fetch. [ADR 004](docs/decisions/004-cancel-snapshot.md)
- A remote change blocks push. No automatic delete. [ADR 005](docs/decisions/005-consistency-under-errors.md)
- One gateway interface, fake and HTTP. [ADR 006](docs/decisions/006-mock-adapter.md)

Offer links are matched by `(stream, offer_id)`. The remote link id is stored and is not the identity. That resolves the research contradiction between matching by offer id and treating that match as only a hypothesis.

## Out of scope

Manual share entry, click statistics, trend charts, offer preview, a local offer catalogue page, user accounts, and any claim that a live Keitaro was called. The original product mutated through GET links. This one does not.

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
