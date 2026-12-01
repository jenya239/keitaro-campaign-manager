# Testing

Tests are part of the contract. A recorded pattern and a project decision are not the same kind of test, and the names say which is which.

## Layers

| Layer | Where | What it may touch |
|---|---|---|
| Unit | `backend/tests/unit` | Pure functions only. No database and no HTTP. |
| Integration | `backend/tests/integration` | API, SQLAlchemy, Postgres, the fake gateway. |
| Contract | `backend/tests/contracts` | `HttpxKeitaroGateway` against `httpx.MockTransport` and prepared JSON. |
| Replay | `backend/tests/replay` | The recorded share patterns through the pure editor, plus one API run through the fake. |
| End to end | `frontend/e2e` | Playwright against the UI and a real API on Postgres. |

Contract tests do not claim the live tracker was called. The README repeats that.

## Unit

- M1 for `n = 1..7`, `r = 0`, `r = 1`, `r >= 2`.
- Pinned shares, including two pins, a full pin, and a sum above 100.
- The same input always produces the same shares. `creation_order` is unchanged. A second call on the output is not required to be a no-op, because the extra points change the pre-order.
- Add, remove, bring back, pin, unpin, cancel, fetch.
- Dirty and clean transitions.
- The invariants in `state-machine.md`.

Hypothesis checks, on generated link lists: every unpinned active share is `floor(P/n)` or one more, the extras sit on the last `r` links of the pre-order, pinned shares are unchanged, removed shares are 0, and the active sum is 100 when the pool can be filled.

## Integration

Migrations from an empty database. Create campaign. A fault on the second stream insert, then resume, with one campaign and two streams in the fake. Repeated resume. Fetch. Editor mutations and a reload through a new session. Push. Cancel does not increment the fake's read counter. Conflict. Push timeout leaves the row dirty. A retry after the fake has already applied the body does not create a second remote link id.

## Contract

For each method, the test asserts the path, the verb, the `Api-Key` header, and the JSON body against the mapping doc. Prepared responses are fictional: ids in the 500–900 range, host `tracker.example.test`.

## Replay

`tests/replay/test_recorded_patterns.py` walks VR-01 through VR-13 on the pure editor with fictional offer ids 101–105. In that file, push and the remote delete are snapshot edits, and the docstring says so. `tests/integration/test_replay_http.py` walks the same shares through the API and the fake tracker, including a real PUT. After that PUT a removed offer is `removed_synced`, so the following bring-back is `pending_restore`. The shares match the table in `requirements.md` either way.

`tests/replay/test_m1_decision_not_replay.py` states the n = 6 and n = 7 shares and is named as a decision, not as a replay.

## End to end

Playwright (`frontend/e2e/campaigns.spec.ts`) covers: an empty mirror, opening fictional campaign 510, creating a campaign and seeing both streams, search and add, remove, bring back, pin, push, cancel, a rejected push, a timed-out push, reload while dirty, and a conflict produced by the demo diverge route. The suite truncates the local mirror first and leaves the fake tracker in place.

## Commands

```bash
make lint
make typecheck
make test
make e2e
```

`make test` needs `DATABASE_URL` pointing at Postgres. The default in `.env.example` matches the Compose database and the local role used in CI.

## Secret scan

CI runs gitleaks over the checkout history. A failing leak blocks the workflow. Fixtures are reviewed as part of the same job by a small Python check that rejects private-key blocks and the header name paired with a long token in tracked files.
