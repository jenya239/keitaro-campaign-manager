# Assumptions and decisions

Items the recording or the Admin API do not settle. Each one is a project decision. Tests that lock these behaviours are named as decisions, not as a replay of the recording.

## Identity of an offer link

The recording cannot separate "match by offer id" from "match by the remote link id", because the only recreate happened after a push this wrapper itself performed. One acceptance line in the research notes says links are matched by offer id, and another tags that match as a hypothesis.

**Decision.** The unique key is `(stream_mirror_id, offer_id)`. `keitaro_link_id` is stored and updated. Fetch of a recreated remote link updates the same row. See ED-04.

## Where the +1 remainder goes

Several remainder rules fit every recorded row. They diverge at n = 6 and n = 7. **Decision: M1**, specified in `decisions/003-rounding-m1.md`.

## Cancel

The recording shows that cancelling an unpublished add restores the previous shares and drops that add. The control used for cancel looks similar to the control used for fetch, so a re-fetch is also possible. The remote tracker was not reloaded at that moment, so the two stories predict the same screen.

**Decision.** Cancel restores the last confirmed local snapshot and does not read Keitaro. See `decisions/004-cancel-snapshot.md`.

## Pin write-through

Pin does not mark the stream dirty and is not a Keitaro field. **Decision.** Pin and unpin update the live row and the snapshot's pin flag together. Cancel therefore keeps a pin that was applied to an offer which is still in the snapshot. A pin on an offer that only exists as an unpublished add disappears with that add, because the add is not in the snapshot.

Unpin does not redistribute. The share stays until the next add, remove, or bring back. This mirrors the recorded fact that pin itself does not redistribute.

## Removed rows and pending adds

Remove of a link that has never been pushed deletes the row instead of keeping a removed tombstone. The recording showed cancel, not remove, for that case. Remove of a synced link keeps a tombstone at share 0.

Bring back of a tombstone whose remote link still existed at the last snapshot returns the row to `synced` (the id is still known) and redistributes, which makes the stream dirty. Bring back of a tombstone whose remote link is gone uses `pending_restore`. Push then expects a new remote id.

Adding an offer that is already active returns 409. Adding an offer that is only a tombstone is the same operation as bring back.

## Fetch while dirty

Not shown. **Decision.** Fetch returns 409 and changes nothing. The user cancels or pushes first. This avoids a silent discard of unpublished edits.

## Pinned shares above 100

Not shown. **Decision.** Add, remove, and bring back refuse to redistribute and leave shares unchanged. The error code is `pinned_over_100`. Pin itself can still be applied to the current share; the refusal happens at the next redistribution if the pinned sum already exceeds 100.

If every active link is pinned and the pinned sum is below 100, redistribution leaves those shares alone. There is no unpinned link to absorb the remainder. The active sum stays below 100 until an unpinned link exists.

## Disabled remote links

Not shown. **Decision.** `state: disabled` is stored as disabled, excluded from the pool, and included unchanged in the next push body so a full `offers` replace does not delete it.

## Offer search

The Admin API list endpoint has no query parameters. **Decision.** This backend downloads the list and filters it. Matching is by decimal id substring or case-insensitive name substring. The UI starts searching at 2 characters, which is the shortest query the recording showed. The API accepts a query of length 1 or more. Results are ordered by offer id descending and capped at 20 rows. Offers already present on the stream (active, removed, or disabled) are omitted from that stream's search.

## Stream order and which streams are editable

The recording showed the higher position above the lower one, and did not show the body of the redirect stream. **Decision.** This UI orders streams by position ascending (the forced stream, position 1, is first). Offer editing is enabled only when `schema` is `landings`. A redirect stream is displayed as a redirect, including its target URL and country filter.

## Creation order of a newly fetched link

**Decision.** Links that already exist keep their `creation_order`. Links seen for the first time are appended in the order of the `offers` array on that GET. Whether Keitaro returns that array in creation order is unconfirmed. Display order does not trust the array order; it sorts by the rule in the M1 ADR.

## First-time import

**Decision.** The campaign list is the local mirror. An existing Keitaro campaign is opened by id, which runs the same fetch path and inserts a mirror if one does not exist. Demo mode seeds one fictional campaign so the editor can be opened without creating anything.

## Group id JSON type

`CampaignRequest.group_id` is typed as a string. `Campaign.group_id` is an integer, as are `domain_id` and `traffic_source_id`. **Decision.** The client sends all three as JSON numbers. The string type is treated as a spec inconsistency. Live acceptance of a number is unconfirmed. See the API mapping.

## Alias

`alias` is required by the create schema, and the response description says an empty alias is generated by the tracker. **Decision.** We send a non-empty alias derived from the operation id (`cm` plus 12 hex characters). Resume looks up that alias before posting again.

## Filter and action names

The current OpenAPI does not enumerate filter names or action keys. The country filter name `country` and the redirect action `http` are present in the 2018 Admin API description and match the current filter mode enum `accept` (the 2018 text said `allow`). **Decision.** Before creating a campaign we require `GET /stream_filters` to contain `country` with an accept mode, and `GET /streams_actions` to contain key `http`. The values are unconfirmed on a current live tracker. The fake catalogue contains them.

## Clicks, "filter by", and the old page chrome

Not part of this product. The editor shows stream name, position, type, schema, and the Keitaro stream id.

## Synchronous handlers

Handlers are synchronous. A request performs a short, ordered series of HTTP calls. Async would not make the remote calls atomic and would add a second style of session handling.
