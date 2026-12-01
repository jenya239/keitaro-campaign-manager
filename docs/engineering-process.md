# How this was built

The work was done in this repository, in small commits, after the research notes and the Admin API document had been read. The research repository was not modified. No recording, frame, token, customer host, or original tracker id was copied in.

## Order of work

Requirements and the acceptance table were committed before architecture. Architecture, the state model, the data model, and the six ADRs were committed before application code. The bootstrap (tooling, CI, Compose, an empty UI) came next, then persistence, then behaviour.

Two behaviours were specified with a failing test before the implementation existed: M1 allocation (`7dd6595`, then `ee47793`) and stream reconciliation (`bd5228c`, then `22c7a53`). Create, the editor, and push were written with their tests in the same commit. Those commits are not presented as test-first.

## Checks that were actually run

On each behaviour change: Ruff, mypy (strict, package `app` only), and pytest against local Postgres. The browser suite was run with Playwright and Chromium against the Vite server and the API in fake mode. A gitleaks 8.22.1 scan of the git history, plus `scripts/check_secrets.py`, was run locally before the branch was pushed. CI runs the same lint, types, pytest, Playwright, and gitleaks jobs.

Contract tests build HTTP requests with `httpx.MockTransport` and fictional JSON. They do not open a socket to a tracker. No live Keitaro call was made.

## What the checks caught

- Pytest refused to collect two modules both named `test_editor`. The integration module was renamed.
- mypy rejected a loop variable reused for two different row types, a JSON list appended as an untyped dict, and an `int()` call on `object`. Each one was a real type hole, not a silenced error.
- Ruff rejected lines over 100 characters and an unused response binding in the push test.
- The functional model said an unknown offer on create was 422. The architecture table said 404. The implementation and the functional model now say 404, which is what the service returns. Catalogue and binding problems stay 422.
- A browser test expected a Push button after bringing back an offer that had just been removed and not pushed. That bring-back restores the snapshot, so the stream is clean and Push is correctly absent. The test was wrong.
- A forced HTTP 500 was shown as "Keitaro is unavailable". That is the right banner for a timeout, and it hid the separate sync-error banner. The demo controls now arm a 422 and a 500 separately, and the browser test checks both.
- The pure replay represents push as "replace the snapshot with the draft". A real push marks a removed offer `removed_synced`, so the next bring-back is `pending_restore`. The HTTP replay asserts that. The shares in both files match VR-01..VR-13.
- "Simulate external edit" told the user to push even when the stream was clean and the Push button was not on the page. The message now says to fetch when there is no draft.

## Compose on this machine

`docker compose up --build` built both images, started Postgres, and ran the API container. The API's Alembic process could not open a TCP connection to Postgres. The host has both iptables-nft and iptables-legacy. The legacy FORWARD policy is DROP, and its Docker chain accepts `docker0` but not the Compose bridge. After an ACCEPT rule for that bridge, the same containers became healthy: Alembic applied `0001_initial`, the UI answered 200 on port 8080, `GET /api/health` reported fake mode, campaign 510 was mirrored as Harbor demo, and `POST /api/campaigns` created the redirect stream and the fallback offer. That firewall rule is a property of this VM, not of the Compose file. A host whose Docker rules match the bridge Docker created does not need it.

## What was not verified

The HTTP client was not pointed at a live Keitaro. `group_id` as a JSON number, the `offers` replace semantics of `PUT /streams/{id}`, the filter name `country`, and the action key `http` are marked unconfirmed in the mapping doc. Domain binding is sent as `domain_id` and is recorded as unconfirmed unless a read-back echoes it. The fake does not echo it.
