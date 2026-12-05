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

Playwright (`frontend/e2e/campaigns.spec.ts`) covers: an empty mirror, opening fictional campaign 510, creating a campaign and seeing both streams, search and add (including Enter when there is one match), remove, bring back, pin, push, cancel, a rejected push, a timed-out push, reload while dirty, and a conflict produced by the demo diverge route. The suite truncates the local mirror first and leaves the fake tracker in place.

## Accessibility

`frontend/e2e/a11y.ts` runs `@axe-core/playwright` on the three main screens: the empty campaign list, the create form, and the Harbor demo editor. A violation whose impact is `serious` or `critical` fails the test. Moderate and minor impacts are reported by axe and do not fail the suite.

The run of the seven Playwright tests on 1 December 2026 reported no serious or critical violations, so nothing is waived. If a later run fails, fix the page or add a waiver here with the rule id, the screen, and why the failure is accepted.

## Mutation

`make mutation` runs mutmut 2.5.1 on `backend/app/domain` only. The extra is `pip install -e "./backend[dev,mutation]"`, and `python` on `PATH` has to be that environment. The runner is `backend/scripts/mutmut_pytest.py`. It runs `tests/unit` and `tests/replay`, and it exits 1 for any pytest failure. mutmut treats only exit code 1 as a killed mutant; a mutant that breaks collection makes pytest exit 2 or 4, which would otherwise be counted as a survivor. The make target passes `--test-time-multiplier 8` so a killed mutant that is merely slower than the default 2× baseline is not labeled suspicious.

It is not a CI job. One run executes the unit and replay suites once per mutant. The run below was 271 mutants, after `apply_name_prefix` was added.

Result of `python -m mutmut run --test-time-multiplier 8` on 1 December 2026, from a clean checkout of main plus the blank-name unit test:

| Result | Count |
|---|---|
| Killed | 238 |
| Survived | 33 |
| Timeout | 0 |
| Suspicious | 0 |

238 / 271 is 87.8%. mutmut exited 2 because survivors remain. The cache and `mutants/` are gitignored.

One survivor in that function was not equivalent. Rewriting `not trimmed or not marker` as `not trimmed and not marker` makes a blank name plus a prefix return the prefix alone. `test_blank_name_stays_blank_when_a_prefix_is_set` kills it. The integration create test already rejected that body with 422. mutmut does not run the integration suite, so the unit test is what the mutation run sees.

The tests added for mutants that changed behaviour cover: a pinned sum of exactly 101, display order when a removed offer has a higher share than an active one, `is_dirty`, fingerprint ordering by offer id, the first creation order on an empty stream, both gone-remote sync states on bring back, a disabled offer, a duplicate local offer id (the later offers must stay), a disabled push response, and offers that appear only in the push response.

The 33 survivors are equivalent for the behaviour these tests specify:

- Fourteen `@dataclass(frozen=…, slots=…)` flips. The tests never assign to a field and never depend on `__slots__`.
- Eight rewrites of the `Literal` status aliases, including replacing the alias with `None`. The values that actually flow through the functions are plain strings.
- Seven error-message wrappers. The tests assert `code`, which is what the API returns as `error.code`.
- Two initial shares (`0` changed to `1` on add, and on the removed row before redistribution). `allocate` replaces both before the function returns.
- The display-order sentinel `else 1` changed to `else 2`. Active is `0`, and every non-active status shares one bucket, so the two sentinels sort the same.
- The JSON `:` separator in `remote_fingerprint`. The payload is a list, and `json.dumps` uses the comma separator for that.

## Commands

```bash
make lint
make typecheck
make test
make e2e
make mutation
make smoke-real
```

`make test` needs `DATABASE_URL` pointing at Postgres. The default in `.env.example` matches the Compose database and the local role used in CI.

`make smoke-real` is a manual check, not a CI job, and it is not evidence that a live tracker was called. It exits 2 until `KEITARO_MODE=real`, `KEITARO_URL`, `KEITARO_API_KEY`, and a `CAMPAIGN_NAME_PREFIX` of the form `test_<surname>_` are set. It prints counts, not names, the key, or response bodies. With `SMOKE_OFFER_ID` it then creates one prefixed campaign and runs fetch, add, push, remove, push, bring back, pin, cancel, and fetch again. It does not edit any other campaign and it does not delete. Without `SMOKE_OFFER_ID` the read-only half runs and the process still exits 2. Real-Keitaro verification stays pending until someone runs it successfully. The emulator at `keitaro-for-tests.etolegko.com` was not usable on 2026-12-05: TLS 1.2 and 1.3 failed with SSL alert 40, and plain HTTP returned 500.

## Secret scan

CI runs gitleaks over the checkout history. A failing leak blocks the workflow. Fixtures are reviewed as part of the same job by a small Python check that rejects private-key blocks and the header name paired with a long token in tracked files.
