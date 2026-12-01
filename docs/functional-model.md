# Functional model

Each operation lists the inputs, the checks, the local change, the Keitaro effect, the result, the errors, what a repeat does, and the test that locks it. Domain functions that implement add, remove, bring back, pin, unpin, cancel, fetch, and allocation take plain values and return plain values. Services persist the result and perform the HTTP calls.

Publishable projection of a link: `(offer_id, share, status)`. Dirty: the live projection differs from the snapshot's projection. Pin is not part of the projection.

## Create campaign

- **Inputs.** `name`, `geo`, `offer_id`, optional `domain_id`, `group_id`, `traffic_source_id`, `Idempotency-Key`.
- **Preconditions.** None. The operation row is created first.
- **Validation.** Name is 1–200 characters after trim. `geo` is an ISO alpha-2 code we recognise. `offer_id` is a positive integer. Optional ids are positive integers.
- **Local change.** Insert `SyncOperation`. As steps succeed, upsert `CampaignMirror` (`partial`, then `ready`) and `StreamMirror` rows, and one `OfferLink` at share 100 on the default stream.
- **Keitaro effect.** `GET /offers/{id}`, `GET /domains`, `GET /groups`, `GET /traffic_sources`, `GET /stream_filters`, `GET /streams_actions`, then `POST /campaigns`, `POST /streams` (forced), `POST /streams` (default), then `GET /campaigns/{id}` and `GET /campaigns/{id}/streams`. No domain update.
- **Result.** `201` with `operation`, `campaign`, and `error: null` when this request inserted the operation and verify passes. Validation failures never insert an operation.
- **Errors.** Unknown offer: operation `failed`, no campaign, HTTP 404 `not_found` (the architecture error table; a remote 404 uses the same code). Empty catalogues or a missing filter or action: operation `failed`, no campaign, HTTP 422. Tracker 5xx or timeout after a create: operation `failed`, mirror `partial` if the campaign exists, HTTP 502. Verify mismatch: `needs_attention`, HTTP 502. No automatic delete. Failures that already have an operation include that operation in the body so it can be resumed.
- **Repeat.** The same idempotency key returns the stored operation and does not call Keitaro again, including when the stored operation failed. Resume is a different call. A completed replay is HTTP 200.
- **Tests.** CC-01 through CC-10.

## Resume create

- **Inputs.** Operation id.
- **Preconditions.** The operation exists and is `failed` or `needs_attention`. `succeeded` returns the operation unchanged.
- **Validation.** The payload stored on the operation is the one that runs. The caller cannot swap the offer id.
- **Local change.** Failed steps reset to pending and run. Succeeded steps are kept.
- **Keitaro effect.** Only the remaining steps. Adoption rules are in ADR 005.
- **Result.** The same body as create. A resume that finishes successfully is HTTP 200, because the operation already existed.
- **Errors.** Same catalogue as create.
- **Repeat.** A second resume after success is a no-op.
- **Tests.** `test_partial_failure_resume_no_duplicates`.

## Open an existing campaign

- **Inputs.** Keitaro campaign id.
- **Preconditions.** The id exists in the tracker.
- **Validation.** Positive integer.
- **HTTP.** `POST /api/campaigns/open` with `keitaro_campaign_id`.
- **Local change.** If a ready mirror already has that remote id, return it. Otherwise insert a `partial` mirror after the campaign read succeeds, then run fetch. A `partial` mirror is fetched again. `geo` and `seed_offer_id` stay null. `domain_id` is set only when the campaign response echoes it.
- **Keitaro effect.** `GET /campaigns/{id}` and, when a fetch runs, the fetch reads above. A ready mirror is returned with no tracker call.
- **Result.** `200` campaign with streams.
- **Errors.** Remote 404 → 404. Remote 5xx → 502. Nothing is inserted if the campaign GET fails.
- **Repeat.** Returns the same mirror.
- **Tests.** `test_open_existing_is_idempotent`.

## Fetch

- **Inputs.** Local campaign id.
- **Preconditions.** The mirror has a remote campaign id. No stream is dirty.
- **Validation.** Campaign exists locally.
- **HTTP.** `POST /api/campaigns/{id}/fetch`.
- **Local change.** For each remote stream, upsert a `StreamMirror` by remote stream id. A local stream whose remote id is absent is deleted. Match links by offer id (ED-04). New offers are appended in the order of the offers array. Missing offers become `removed` at share 0 with sync `removed_remote`, keeping `creation_order` and pin, and clearing `keitaro_link_id`. Shares are copied. `state: active` is stored as active. Any other remote state, including `disabled`, is stored as disabled with the remote share so it stays out of the share pool. A missing offer name keeps the previous name. The snapshot and the fingerprint are replaced. Dirty becomes false. No redistribution. Campaign name, group, and source are refreshed from the campaign read. `geo` and `seed_offer_id` are left as they were.
- **Keitaro effect.** `GET /campaigns/{id}`, `GET /campaigns/{id}/streams`, and one `GET /offers/{id}` per distinct offer id. No write.
- **Result.** `200` campaign with streams.
- **Errors.** Any dirty stream → 409 `dirty`. Remote failure → 502, local rows unchanged.
- **Repeat.** A second fetch with the same remote state writes the same rows.
- **Tests.** ED-01, ED-02, ED-03, ED-04, ED-17.

## Search offers

- **HTTP.** `GET /api/offers?q=&stream_id=`.
- **Inputs.** Query string `q`, optional stream id.
- **Preconditions.** None.
- **Validation.** `q` is trimmed. Length 0 returns an empty list. Length greater than 64 is rejected.
- **Local change.** None.
- **Keitaro effect.** `GET /offers`, then filter in this process.
- **Result.** Up to 20 offers, highest id first.
- **Errors.** Remote failure → 502.
- **Repeat.** Read-only.
- **Tests.** ED-14.

## Add offer

- **HTTP.** `POST /api/streams/{id}/offers`.
- **Inputs.** Stream id, offer id.
- **Preconditions.** Stream schema is `landings`. The stream's campaign is `ready` or `partial` with a remote stream id.
- **Validation.** Offer id exists in Keitaro (`GET /offers/{id}` when the name is not already cached on the stream).
- **Local change.** Active duplicate → no write, 409. Removed duplicate → bring back. Otherwise append `pending_add` at share 0, unpinned, next `creation_order`, then M1. One database transaction.
- **Keitaro effect.** None, apart from the offer read when the name is unknown.
- **Result.** `200` campaign. The stream is dirty.
- **Errors.** Redirect stream → 409 `not_editable`. Unknown offer → 404. `pinned_over_100` → 422, no write.
- **Repeat.** A second add of the same active offer is 409 and does not redistribute again.
- **Tests.** ED-05, replay VR-02 and VR-04.

## Remove

- **HTTP.** `POST /api/streams/{id}/links/{link_id}/remove`.
- **Inputs.** Link id.
- **Preconditions.** The link belongs to the stream.
- **Validation.** Status is active. Disabled links are refused.
- **Local change.** A `pending_add` row is deleted. Any other active row becomes `removed`, share 0, sync `removed_local` (or returns to the snapshot's removed sync state if this undoes a bring back). Then M1. One transaction.
- **Keitaro effect.** None.
- **Result.** `200` campaign.
- **Errors.** Already removed → `200` with the same shares (no second redistribution). Disabled → 409. `pinned_over_100` → 422, no write.
- **Repeat.** Idempotent once removed.
- **Tests.** ED-06, replay VR-06.

## Bring back

- **HTTP.** `POST /api/streams/{id}/links/{link_id}/bring-back`.
- **Inputs.** Link id.
- **Preconditions.** Status is removed.
- **Validation.** Not disabled.
- **Local change.** Status `active`. Sync is `pending_restore` when the snapshot says the remote link is gone, otherwise `synced`. Then M1.
- **Keitaro effect.** None.
- **Result.** `200` campaign, dirty, unless the result equals the snapshot.
- **Errors.** Already active → `200` unchanged. `pinned_over_100` → 422, no write.
- **Repeat.** Idempotent while active.
- **Tests.** ED-07, replay VR-08 and VR-12.

## Pin

- **HTTP.** `POST /api/streams/{id}/links/{link_id}/pin`.
- **Inputs.** Link id.
- **Preconditions.** Status is active.
- **Validation.** None beyond that.
- **Local change.** `pinned = true` on the row and on the matching snapshot link. Shares unchanged. Dirty unchanged.
- **Keitaro effect.** None.
- **Result.** `200`.
- **Errors.** Removed or disabled → 409.
- **Repeat.** A second pin stays pinned. No share change.
- **Tests.** ED-08, replay VR-11.

## Unpin

- **HTTP.** `POST /api/streams/{id}/links/{link_id}/unpin`.
- **Inputs.** Link id.
- **Preconditions.** Status is active and pinned.
- **Local change.** `pinned = false` on the row and the snapshot. Shares unchanged.
- **Keitaro effect.** None.
- **Result.** `200`.
- **Errors.** Not pinned → `200` unchanged. Removed → 409.
- **Repeat.** Idempotent.
- **Tests.** `test_unpin_keeps_share`.

## Push

- **HTTP.** `POST /api/streams/{id}/push`.
- **Inputs.** Stream id.
- **Preconditions.** Schema is `landings`. The stream has a remote id.
- **Validation.** If the publishable projection already equals the snapshot, return `200` without calling PUT.
- **Local change.** On success, copy remote link ids and shares from the response, set pushed active links to `synced`, set removed links to `removed_synced` with a null remote id, replace the snapshot and the fingerprint, clear dirty. One transaction after the HTTP call returns.
- **Keitaro effect.** `GET /streams/{id}`. If the fingerprint differs and the remote offers are not exactly the body we would send, stop. Otherwise `PUT /streams/{id}` with `{"offers": [...]}` only. Active links are sent as `state: active` in `creation_order`. Disabled links are echoed with their share and `state: disabled`. Removed links are omitted.
- **Result.** `200` stream, clean.
- **Errors.** Fingerprint mismatch → 409 `remote_conflict` with `base`, `remote`, and `local`. No PUT. Timeout or 5xx → 502, stream stays dirty. The database is not updated.
- **Repeat.** A retry after a lost local save adopts the remote state when it already equals the intended body. A retry after success is the clean no-op above.
- **Tests.** ED-11, ED-13, `test_push_timeout_keeps_dirty`, `test_push_retry_adopts_matching_remote`.

## Cancel

- **HTTP.** `POST /api/streams/{id}/cancel`.
- **Inputs.** Stream id.
- **Preconditions.** The stream exists.
- **Local change.** Delete live links and insert the snapshot links. Dirty becomes false. One transaction.
- **Keitaro effect.** None. The gateway is not called.
- **Result.** `200` stream, equal to the snapshot.
- **Errors.** None beyond a missing stream (404).
- **Repeat.** A second cancel stays on the snapshot.
- **Tests.** ED-12, replay VR-05, `test_cancel_restores_snapshot_without_remote_read`.

## List campaigns

- **Inputs.** None.
- **Local change.** None.
- **Keitaro effect.** None. The list is the mirror, not a live scan.
- **Result.** `200` array. Empty array when nothing has been created or opened.
- **Repeat.** Read-only.
- **Tests.** Playwright empty state, then create.

## Demo controls

These exist so a reviewer can produce a conflict and a failed push without a tracker. They are not part of the product API.

- `POST /api/demo/faults` with `{method, path_contains, status_code}` arms one failure on the fake. `404 not_found` when `KEITARO_MODE` is not `fake`.
- `POST /api/demo/streams/{keitaro_stream_id}/diverge` replaces that stream's offers in the fake with offer 108 at share 100. The next push then sees a fingerprint mismatch. `404` outside fake mode, and `404` when the stream is not in the fake.
- **Tests.** `test_demo_controls_are_hidden_outside_fake_mode`. Playwright uses both routes.
