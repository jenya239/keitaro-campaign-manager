# Requirements and acceptance

This document is the contract for the campaign manager. It is not a copy of the research notes. Observations, arithmetic, and choices are kept apart: a behaviour is **observed** only when the source recording showed it, **derived** when it follows from those observations, and a **decision** when the recording or the Admin API left it open. Decisions are specified here and tested as decisions.

Source of the observed editor behaviour: a screen recording of an external wrapper editing offer shares on Keitaro streams. Tracker identifiers, tokens, hostnames, and offer names from that recording are not reproduced. Numeric patterns are.

## Part A — Create a campaign

Inputs: campaign name, ISO 3166-1 alpha-2 country code, Keitaro offer id. Optional: domain id, group id, traffic source id, and an idempotency key.

The campaign is created in Keitaro with rotation by position and two streams:

1. A forced stream at position 1. Country filter in accept mode for the given code. Schema `redirect`. Action sends the click to `https://www.google.com/`.
2. A default stream at position 2. Schema `landings`. The chosen offer receives 100 percent of the traffic that reaches this stream.

The campaign is bound to an existing domain, an existing campaign group, and an existing traffic source. Binding the domain means sending `domain_id` on the campaign create request (the domain used in the campaign URL). It does not mean setting the domain's index campaign (`default_campaign_id`). See `keitaro-api-mapping.md`.

### Acceptance

| ID | Statement | Test |
|---|---|---|
| CC-01 | Create accepts name, GEO, and offer id and rejects blank names, unknown GEO codes, and non-positive offer ids. | `test_create_validation` |
| CC-02 | The offer is read with `GET /offers/{id}` before any create. A missing offer fails the operation with no campaign and no stream. | `test_missing_offer_creates_nothing` |
| CC-03 | Domain, group, and source are listed and checked before create. A missing catalogue entry fails with no campaign. Explicit ids are used when supplied; otherwise the first active domain, the first `campaigns` group, and the first active source are used. | `test_bindings_required`, `test_explicit_bindings` |
| CC-04 | The campaign body includes `domain_id`, `group_id`, and `traffic_source_id`. The client does not call `PUT /domains/{id}`. | contract `test_create_campaign_body` |
| CC-05 | Stream 1 is `forced`, position 1, schema `redirect`, action type `http`, payload `https://www.google.com/`, filter `{name: country, mode: accept, payload: [GEO]}`. | `test_stream_shapes` |
| CC-06 | Stream 2 is `default`, position 2, schema `landings`, one active offer at share 100. | `test_stream_shapes` |
| CC-07 | The country filter name and the `http` action are taken from `GET /stream_filters` and `GET /streams_actions`. If either catalogue does not contain the expected entry, create stops before `POST /campaigns`. | `test_catalog_missing_stops_early` |
| CC-08 | After the writes, the service reads the campaign and its streams and checks name, group, source, both stream shapes, and the offer share. | `test_verify_mismatch` |
| CC-09 | Each step is stored in `SyncOperation`. A failure after the campaign and stream 1 leaves a partial mirror. Resume continues at the failed step and does not create a second campaign or a second stream. | `test_partial_failure_resume_no_duplicates` |
| CC-10 | Nothing is deleted or archived automatically when a later step fails. | `test_partial_failure_resume_no_duplicates` |

`Campaign.domain_id` is not in the documented response schema. Verify records the id we sent and marks remote confirmation as unconfirmed unless the response happens to echo `domain_id`. That gap is not treated as success.

## Part B — Stream offer editor

Open a campaign that already exists in Keitaro, or one this app just created, and edit the offers of its `landings` streams. Redirect streams are shown and are not offer-edited.

Local edits do not call Keitaro until Push. Fetch, Push, and Cancel are separate operations.

### Acceptance

| ID | Statement | Kind | Test |
|---|---|---|---|
| ED-01 | Fetch loads streams and offer links from Keitaro and replaces the confirmed snapshot. | observed | `test_fetch_imports_links` |
| ED-02 | Fetch does not change shares to make them sum to 100. A 25/25 pair stays 25/25 and the stream is not dirty. | observed | `test_fetch_does_not_normalise`, replay |
| ED-03 | A link this app already knows, and which is absent remotely, stays in the list at share 0 with status removed. | observed | `test_fetch_marks_missing_removed`, replay |
| ED-04 | Links match on `(stream, offer_id)`. One row per offer. A remote recreate of the same offer updates `keitaro_link_id` in place. | decision, resolving the offer-id hypothesis against the "each link is matched by offer_id" acceptance line | `test_match_by_offer_id` |
| ED-05 | Add appends an active link, redistributes shares, and marks the stream dirty. Keitaro is unchanged. | observed | `test_add_is_local`, replay |
| ED-06 | Remove keeps the row, sets share 0 and status removed, redistributes the others, and marks dirty. | observed | replay |
| ED-07 | Bring back makes the row active, redistributes, and marks dirty. A later push creates a new remote link id when the previous remote link is gone. | observed / derived | replay, `test_push_recreates_link_id` |
| ED-08 | Pin freezes that share, does not redistribute, and does not mark dirty. Unpin is the inverse and also does not redistribute. | pin observed; unpin is a decision | `test_pin_not_dirty`, `test_unpin_keeps_share` |
| ED-09 | Shares follow the M1 rule in `decisions/003-rounding-m1.md`, including the recorded numeric patterns. | derived rule, M1 is a decision | `test_allocation.py`, replay |
| ED-10 | Dirty means the publishable set (offer id, share, status) differs from the snapshot. Pin is not publishable. | observed effect; definition is a decision | `test_dirty_transitions` |
| ED-11 | Push sends one `PUT /streams/{id}` whose `offers` array is the active links (plus disabled links echoed unchanged). Removed links are omitted. On success the snapshot becomes the response and the stream is clean. | push effect observed; the single PUT is a decision compatible with the Admin API | `test_push_body`, `test_push_clears_dirty` |
| ED-12 | Cancel restores the last confirmed snapshot and does not call Keitaro. | decision (the recording fits a snapshot and a re-fetch equally) | `test_cancel_restores_snapshot_without_remote_read` |
| ED-13 | If the remote stream's offer fingerprint differs from the snapshot's fingerprint, Push does not write. The API returns 409 with base, remote, and local sets. | decision | `test_push_conflict` |
| ED-14 | Offer search hits this backend, which reads `GET /offers` (no search parameters exist on that route) and filters locally. Empty query returns nothing. A query matches a decimal offer id or a case-insensitive name substring. | filter is a decision; "no server-side search parameters" is documented | `test_offer_search` |
| ED-15 | Dirty edits survive a reload because they are stored in Postgres. | decision consistent with a server-side wrapper | Playwright reload |
| ED-16 | When pinned shares already sum to more than 100, redistribution is rejected and shares stay as they were. | decision | `test_pinned_over_100` |
| ED-17 | Fetch is rejected with 409 while the stream is dirty, so a fetch cannot discard unpublished edits. | decision | `test_fetch_rejected_when_dirty` |
| ED-18 | A disabled remote link is stored, shown as disabled, left out of the share pool, and sent back as `state: disabled` on push so a replace does not drop it. | decision | `test_disabled_link_is_preserved` |

### Recorded numeric patterns

These are the share/order patterns the editor must reproduce. Letters are creation order, not tracker ids. `P` is pinned, `R` is removed. The list is top to bottom.

| Step | Action | Editor rows | Active sum | Dirty |
|---|---|---|---|---|
| VR-01 | Fetch | C 34, A 33, B 33 | 100 | no |
| VR-02 | Add D | A 25, B 25, C 25, D 25 | 100 | yes |
| VR-03 | Push | same | 100 | no |
| VR-04 | Add E | A 20, B 20, C 20, D 20, E 20 | 100 | yes |
| VR-05 | Cancel | A 25, B 25, C 25, D 25, and E is gone | 100 | no |
| VR-06 | Remove B | D 34, A 33, C 33, B 0 R | 100 | yes |
| VR-07 | Push | same, B still removed | 100 | no |
| VR-08 | Bring back B | A 25, B 25, C 25, D 25 | 100 | yes |
| VR-09 | Push | same | 100 | no |
| VR-10 | Remote deletes A and C, leaving B 25 and D 25. Fetch | B 25, D 25, A 0 R, C 0 R | 50 | no |
| VR-11 | Pin B | B 25 P, D 25, A 0 R, C 0 R | 50 | no |
| VR-12 | Bring back A | A 38, D 37, B 25 P, C 0 R | 100 | yes |
| VR-13 | Push | same, B still pinned | 100 | no |

VR-04 and VR-05 together are the recorded cancel of an unpublished add. The remote tracker was not observed at the moment of cancel, so the test asserts our snapshot decision, not a recorded remote read.

M1 expectations for remainder sizes the recording never showed (n = 6 and n = 7, and pinned shares) live in unit tests named as decisions, not as a replay.

## Non-functional

| ID | Statement |
|---|---|
| NF-01 | Admin API credentials are read from the environment on the backend. They are not returned by any API and not written to the frontend bundle. |
| NF-02 | Mutating operations are POST or PUT. This app does not mutate Keitaro or its own state with GET. |
| NF-03 | Keitaro HTTP calls use a bounded timeout (10 seconds). |
| NF-04 | Logs contain the method, path, and status. They do not contain `Api-Key`, the request body, or the response body. |
| NF-05 | A database transaction is not held open across a Keitaro call, and a successful remote call plus a local commit are not described as one atomic transaction. |
| NF-06 | Demo mode runs with the fake adapter and no API key. |
| NF-07 | Automated secret scanning covers the git history in CI. |

## Out of scope for this MVP

Manual share entry, click statistics, trend charts, offer preview, a local offer catalogue page, user accounts, and any claim that a live Keitaro tracker was exercised. A configurable name prefix and a manual `make smoke-real` check are in scope. Running that check against a live tracker is still pending.
