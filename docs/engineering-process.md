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

## UI review

After the screens existed, the frontend was reviewed with [unslop-anything](https://github.com/erkamyaman/unslop-anything) at commit `53e59eb98dae077d73ee8247857a7fc1f7f7e95a`. The clone stayed in a temp directory. It is not a dependency, and it did not write a `.unslop-anything/` directory into this repo. It is not in CI: the check is a local read of the source, and a pinned clone in GitHub Actions would be another network step for a non-blocking scan.

`node scripts/detect.js frontend/src --platform web` scanned 10 files and exited 2 with three hits.

- `placeholder-label` on the offer search input. Waived. The input has `<label htmlFor>`. The placeholder is a hint, not the label. The detector does not see a label that is a sibling.
- `tracked-caps-label` on `.mode` and `.kicker`. Waived. Those are the mode stamp and the "Campaigns" breadcrumb, not a capitalised eyebrow on every section. Flattening them would sand off the ledger voice for no gain in the task.

The task walk found snags the detector did not. Enter in the offer search did nothing, so a keyboard user with a single match still had to click Add. Enter now adds that one offer, and the field says so. A search with several matches still requires a choice, because the first row is only the highest id. Buttons and inputs have a 44px minimum height, and `:focus-visible` uses the existing teal. The domain line no longer says the tracker "echoed" an id. Below 800px the offer row kept three columns, so the offer name was crushed beside Pin and Remove; that row now stacks, and the demo actions use the full width so their labels stay whole. Secondary text was measured against the card, the offer row, and the page; each pair is above 4.5:1, so the colour stayed.

Not profiled. No separate reviewer was given the after screenshots. Playwright was re-run, including a new check that Enter adds the only search match. The editor was opened at 375 and 1280 pixels wide after the narrow-layout fix. 768, 1920, 200% zoom, and a dark theme were not checked. The product has no dark theme.

## Heuristic audit

A separate pass scored the list, the create form, and the editor against Nielsen's ten heuristics. The write-up is [docs/ux-audit.md](ux-audit.md). It is not the unslop-anything scan.

Three gaps were fixed. The campaign list now says "unsaved changes" when a stream has a draft. The create form's alert is tied to the field that failed (`aria-invalid` and `aria-describedby`). The editor sets `aria-busy` and says "Working…" while a request is in flight, and a search with several matches says that Enter will not pick one. Remove still has no confirm dialog: bring back is the undo. Leaving the short create form still drops typed values, because nothing has been sent.

## Browser pass and checklist

Two more references were cloned outside this repo and were not added as dependencies. Neither was allowed to write into the tree.

[webapp-testing](https://github.com/anthropics/skills) at `e4bb5d960d87126ff3b3a8af1a104b7db67560ba` (`skills/webapp-testing`, Apache-2.0). `scripts/with_server.py --help` was run, then the helper started the API on port 8000 and Vite on port 5173. A Python Playwright script waited for `networkidle`, walked the list, the create form, and the editor at 1280 and 375 pixels, and saved screenshots and the console log under `/tmp`. `pageerror` was empty. The only console `[error]` was Chromium reporting the 422 from submitting GEO `ZZ`. That response is the validation failure. React Router printed two future-flag warnings. `GET /api/health` was aborted once (`net::ERR_ABORTED`) because the health effect cancels its request on cleanup; React Strict Mode does that on the first mount in development.

[ux-audit](https://github.com/narenkatakam/ux-audit) at `72753bb7d3ee7ac296408c480735cb93ab371c94` (`skills/ux-audit`, Apache-2.0) was used as a checklist, not as a restyle. Forms, buttons, tables, modals, and `references/ui-states.md` were applied to the same three screens.

Changes from that pass:

- A rejected country code now says "Use a two-letter country code, for example AU." The GEO field shows that example before the user submits, and the check also runs when the field is left.
- Domain, group, and source are marked optional on the label. Id fields set `autocomplete="off"`.
- Create stays the filled button on the list. Open is the outline button, and its width does not jump when the label becomes "Opening…".
- Buttons have hover and pressed backgrounds. Campaign rows highlight on hover.
- The empty mirror has the heading "No campaigns yet" and keeps the explanation and the existing Create action. "Loading campaigns…" waits 300ms, and the list is `aria-busy` until the rows arrive.

Left as they are:

- There are no modals. Remove stays on the row because Bring back undoes it.
- The campaign list and the offer list are short lists, not data tables. They do not get sort headers, pagination, or a sticky header.
- Banners stay text on a tint. The product has no icon set, and an emoji would not be added for the error.
- The create button stays enabled. The alert says what is wrong, instead of a disabled button with no explanation.
- Country `AU` and offer `101` stay filled in on the create form. They are the demo defaults.
- No skeleton, and no dark theme. The list length is not known ahead of the response, and a fast local load should not flash a placeholder.

## What was not verified

Real-Keitaro verification is pending. The HTTP client was not pointed at a live Keitaro, and `make smoke-real` has not been run against one. `group_id` as a JSON number, the `offers` replace semantics of `PUT /streams/{id}`, the filter name `country`, and the action key `http` are marked unconfirmed in the mapping doc. Domain binding is sent as `domain_id` and is recorded as unconfirmed unless a read-back echoes it. The fake does not echo it.

## How did you use AI agents?

Cursor cloud agents built this repository after the design documents. Allocation and stream reconciliation started from failing tests (`7dd6595` then `ee47793`, and `bd5228c` then `22c7a53`). Create, the editor, push, and the UI were written together with their tests. Later passes used review tools cloned outside the repo and not vendored: unslop-anything (`53e59eb`) for UI friction, axe-core in Playwright for serious and critical issues, mutmut on `backend/app/domain` (238 killed, 33 survived, 87.8%, not in CI), a Nielsen pass in `docs/ux-audit.md`, Anthropic webapp-testing (`e4bb5d`) against the running app, and a ux-audit checklist (`72753bb`) for forms, buttons, tables, modals, and UI states. The agents did not call a live Keitaro. Demo data is fictional. No secrets were committed. The research repository was not modified, and repository visibility was left as the owner set it.

## What would you finish or improve?

Real-Keitaro verification is pending. I would set `KEITARO_URL` and `KEITARO_API_KEY`, run `make smoke-real` (offers, domains, groups, sources), then one create with `SMOKE_CREATE=1`, `SMOKE_OFFER_ID`, and `CAMPAIGN_NAME_PREFIX` set to the required `test_<surname>_` prefix. I would record whether `group_id` as a number, offer replace on `PUT`, the filter name `country`, the action `http`, and `domain_id` on the campaign response match the mapping doc. The script does not delete that campaign. Still out of this MVP: manual share entry, click statistics, trend charts, offer preview, a local offer catalogue, and user accounts. The mutation score is 87.8% (238 killed, 33 equivalent survivors, of 271), and it is not a CI gate. Dark theme, 768 and 1920 widths, and 200% zoom were not checked. This work does not change the repository from private to public.
