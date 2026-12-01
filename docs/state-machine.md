# State machines

States are stored. A transition that says "one transaction" is a Postgres transaction and does not include a Keitaro call.

## Campaign mirror

```text
absent --create started--> partial --verify ok--> ready
partial --resume verify ok--> ready
partial --verify mismatch--> needs_attention
needs_attention --resume ok--> ready
```

`failed` is a status of the operation, not of the campaign. If the remote campaign was never created there is no campaign row.

Opening an existing campaign inserts the row only after `GET /campaigns/{id}` succeeds, then fetch runs. The row is `ready` when fetch completes. A fetch failure after the insert leaves `partial` and can be retried by fetching again.

## Operation journal

```text
running --all steps succeeded--> succeeded
running --step error--> failed
running --verify mismatch--> needs_attention
failed --resume--> running
needs_attention --resume--> running
succeeded --resume--> succeeded
```

Step order:

1. `check_offer`
2. `resolve_bindings`
3. `validate_catalog`
4. `create_campaign`
5. `create_filtered_stream`
6. `create_fallback_stream`
7. `verify`
8. `persist_mirror`

`persist_mirror` marks the campaign `ready`. The fallback offer link is written when `create_fallback_stream` succeeds. Earlier steps already stored the campaign and stream ids so a crash still has a partial mirror.

A step is `pending`, `succeeded`, or `failed`. The runner does not start a later step after a failure. Resume skips `succeeded` steps.

## Stream dirtiness

Dirty is not a stored flag. It is `publishable(live) != publishable(snapshot)`.

```text
clean --add / remove / bring back, result differs--> dirty
dirty --add / remove / bring back--> dirty
clean --pin / unpin--> clean
dirty --pin / unpin--> dirty
dirty --push success--> clean
dirty --cancel--> clean
clean --fetch--> clean
dirty --fetch--> rejected, stays dirty
```

## Offer link

`status` is what the user sees. `sync_state` is where that row sits relative to the last confirmed remote link.

| status | sync_state | Meaning |
|---|---|---|
| active | synced | Present remotely at the last snapshot, or brought back while the remote id was still known. Shares may now differ, which is what makes the stream dirty. |
| active | pending_add | Created locally, never pushed. |
| active | pending_restore | Was removed remotely, brought back, not pushed. |
| removed | removed_local | Removed locally, last snapshot still had it active. |
| removed | removed_synced | Removed locally and pushed, or confirmed gone. |
| removed | removed_remote | Fetch noticed it was gone. |
| disabled | disabled_remote | Remote state is disabled. Not in the share pool. |

```text
(none) --fetch, remote active--> active/synced
(none) --add--> active/pending_add
active/pending_add --push--> active/synced
active/pending_add --remove--> (deleted)
active/pending_add --cancel--> (deleted)
active/synced --remove--> removed/removed_local
removed/removed_local --push--> removed/removed_synced
removed/removed_local --cancel--> active/synced
removed/removed_local --bring back--> active/synced
removed/removed_synced --bring back--> active/pending_restore
removed/removed_remote --bring back--> active/pending_restore
active/pending_restore --push--> active/synced   (new remote id)
active/pending_restore --cancel--> removed/removed_synced or removed_remote, as snapshotted
active/synced --fetch, absent--> removed/removed_remote
(none) --fetch, remote disabled--> disabled/disabled_remote
```

Pin is a boolean beside this table. It moves between false and true without changing `status` or `sync_state`.

## Invariants

- A removed link has share 0.
- A disabled link keeps the share from the remote response that last mentioned it.
- After a successful redistribution with `P >= 0` and at least one active unpinned link, the sum of active shares is 100.
- After fetch, the sum of active shares equals the sum of remote active shares.
- `creation_order` is unique inside a stream and does not change for an existing offer id.
- At most one link per `(stream, offer_id)`.
- Push of a clean stream does not call PUT.
- Cancel does not call the gateway.
