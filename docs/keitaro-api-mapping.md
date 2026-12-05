# Keitaro Admin API mapping

Base path `/admin_api/v1`. Authentication header `Api-Key`. Source: the Admin API OpenAPI document shipped with the research material (`info.version = v1`) and the product pages for flows and campaign domains. Nothing here was checked against a live tracker. Rows marked **unconfirmed** are the ones a live call could still reject.

`PUT` updates only the fields in the body. That is why push sends `offers` and does not resend filters, schema, or the redirect URL.

## Calls we make

| Step | Request | Body we send | Confirmed by |
|---|---|---|---|
| Offer exists | `GET /offers/{id}` | — | OpenAPI path and `Offer` response. |
| List offers for search | `GET /offers` | — | OpenAPI. No query parameters are documented, so filtering is local. |
| Domains | `GET /domains` | — | OpenAPI `Domain`. We require `state = active`. |
| Groups | `GET /groups` | — | OpenAPI `Group`. We require `type = campaigns`. |
| Sources | `GET /traffic_sources` | — | OpenAPI `Source`. |
| Filter catalogue | `GET /stream_filters` | — | OpenAPI `StreamFilter.value` is the filter name. |
| Action catalogue | `GET /streams_actions` | — | OpenAPI `StreamAction.key`. |
| Create campaign | `POST /campaigns` | See below. | `CampaignRequest` + `CampaignCreateRequired` (`alias`, `name`). |
| Read campaign | `GET /campaigns/{id}` | — | `Campaign`. |
| List campaigns (resume) | `GET /campaigns` | — | Used to adopt an alias after a lost response. |
| List streams | `GET /campaigns/{id}/streams` | — | Array of `Stream`. |
| Read one stream | `GET /streams/{id}` | — | `Stream`. |
| Create stream | `POST /streams` | See below. | `StreamRequest` requires `campaign_id`, `schema`, `type`, `name`, `action_type`. |
| Push offers | `PUT /streams/{id}` | `{"offers":[...]}` | `StreamRequestPut` references `StreamObject`, which contains `offers`. **Unconfirmed:** whether `offers` replaces the list. We send the full active set plus disabled echoes and treat omission as removal. The fake implements that. A live tracker might merge instead. |

We do not call `PUT /domains/{id}`, `DELETE`, report endpoints, or any click URL.

## Campaign body

```json
{
  "alias": "cmxxxxxxxxxxxx",
  "name": "<name>",
  "type": "position",
  "state": "active",
  "cost_type": "CPC",
  "cost_value": 0,
  "cost_currency": "USD",
  "cookies_ttl": 24,
  "group_id": 3,
  "traffic_source_id": 4,
  "domain_id": 7
}
```

- `type: position` matches rotation by position. Documented enum.
- `domain_id` is the campaign's domain (campaign URL `https://domain/<alias>`). Documented on `CampaignRequest` only. The `Campaign` response schema has no `domain_id`, so verify cannot require an echo. **Unconfirmed** that the server persists the field.
- `Domain.default_campaign_id` means "index page": the campaign that runs at the bare domain. Product documentation treats that as a separate setting, and one domain can serve many campaigns by alias. We do not set it.
- `group_id` is a string in `CampaignRequest` and an integer in `Campaign`. We send a JSON number, consistent with `domain_id`, `traffic_source_id`, and the response. **Unconfirmed** against a server that follows the request schema literally.
- `cost_type` on the request enum is `CPC`, `CPUC`, `CPM`. We send `CPC`. The response enum is wider. We do not send the wider values.
- `alias` is required. We send a generated token rather than an empty string. Empty-alias generation is described on the response field, not on the request. **Unconfirmed** whether empty would work.

## Stream bodies

Forced redirect (created first, position 1):

```json
{
  "campaign_id": 510,
  "name": "AU redirect",
  "type": "forced",
  "schema": "redirect",
  "action_type": "http",
  "action_payload": "https://www.google.com/",
  "position": 1,
  "state": "active",
  "collect_clicks": true,
  "filter_or": false,
  "filters": [
    {"name": "country", "mode": "accept", "payload": ["AU"]}
  ]
}
```

Default offer stream (position 2):

```json
{
  "campaign_id": 510,
  "name": "Fallback offer",
  "type": "default",
  "schema": "landings",
  "action_type": "http",
  "action_payload": "",
  "position": 2,
  "state": "active",
  "collect_clicks": true,
  "filter_or": false,
  "offers": [
    {"offer_id": 101, "share": 100, "state": "active"}
  ]
}
```

Why these shapes:

- Flow evaluation order is documented: forced streams first, then regular, then the default stream. A country gate must be forced (or regular) and the remainder must be default. We use forced so a later regular stream cannot jump the queue.
- `schema` enum is `landings`, `redirect`, `action`. Offers belong to `landings`. There is no `offers` schema in the current enum.
- `FilterStreamRequest.mode` is `accept` or `reject`. The 2018 description said `allow`. We send `accept`.
- Filter name `country` and action key `http` are not in the current OpenAPI as enums. They appear in the 2018 Admin API description (`action_type: http`, filter names as a catalogue). We resolve both from the live catalogue endpoints and abort before `POST /campaigns` if they are absent. **Unconfirmed** on a current tracker.
- `OfferStreamRequest` requires `offer_id` and `share` and has no `id`. Keeping a remote link id across a push is therefore the tracker's job. **Unconfirmed** that it matches by offer id. The fake matches by offer id, which is what the recorded id stability is consistent with.
- `collect_clicks: true` is a decision. The schema default is false. Without it a created campaign would record no clicks.
- `action_payload` may be a string or an object. We send a string URL for the redirect and an empty string for the landings stream. **Unconfirmed** whether the landings stream accepts an empty payload. The action field is required by `StreamRequest` even when offers do the routing.

## Push body

```json
{
  "offers": [
    {"offer_id": 101, "share": 38, "state": "active"},
    {"offer_id": 104, "share": 37, "state": "active"}
  ]
}
```

Disabled links, if any, are included with `state: disabled` and their stored share. Removed links are absent. No other stream fields are sent.

## Response reading

- Offer link objects are read as `id`, `stream_id`, `offer_id`, `state`, `share`, `created_at`, `updated_at`.
- `Filter.payload` is a string in the response schema and an array in the request schema. The reader accepts a JSON array, a JSON string of an array, or a single string.
- Extra fields are ignored. Missing `domain_id` on a campaign is expected.

## Live status

Every property below is **unverified**. Nothing in this repository was checked against a live tracker. `make smoke-real` is the check that would move a row to confirmed, and it has not been run. It does not delete, and it only writes the one campaign it just created.

| Property | Status | How smoke-real would confirm it |
|---|---|---|
| `GET /offers`, `/domains`, `/groups`, `/traffic_sources` return arrays of objects with integer ids | unverified | The read-only half prints a count for each. A typed parse error fails the command. |
| Offer `state` distinguishes active from deleted | unverified | The editor half picks a second offer whose state is active. |
| `POST /campaigns` accepts `group_id` and `traffic_source_id` as JSON numbers | unverified | Create sends numbers. A 400/422 fails the command before any later step. |
| Campaign `type` `position` is stored and read back | unverified | Verify reads `type`. A wrong value fails create. A missing value is recorded as unverifiable and does not fail. |
| Campaign `state` `active` is stored and read back | unverified | Same as `type`, for `state`. |
| `domain_id` is persisted even though it is absent from the documented response | unverified | Verify records domain as unverifiable when the read-back omits it, and as a mismatch when a different id comes back. The command still leaves the campaign in place. |
| Alias we generate is accepted | unverified | Create sends `cm` plus 12 hex characters. A rejection fails the command. |
| `POST /streams` accepts the forced redirect: position 1, schema redirect, action `http`, payload `https://www.google.com/`, filter `country` / `accept` / the GEO | unverified | Verify reads that stream. A wrong field fails create. A missing field is unverifiable. |
| `POST /streams` accepts the default landings stream at position 2 with one offer at share 100 | unverified | Verify reads that stream and its offer. |
| Stream `state` `active` and `collect_clicks: true` are accepted | unverified | A rejected body fails create. State is then read back the same way as the campaign state. |
| Filter catalogue contains `country` and action catalogue contains `http` | unverified | Create resolves both before `POST /campaigns`. A missing name fails create and does not post the campaign. |
| `GET /campaigns/{id}/streams` returns both streams in position order | unverified | Verify checks the count, the positions, and that the forced stream is before the fallback. |
| `PUT /streams/{id}` with `offers` replaces the set and the shares | unverified | The sequence adds an offer, pushes, reads the stream back, removes it, pushes, and reads again. A body the tracker did not keep leaves the draft dirty and fails the command. |
| A removed offer can be brought back and the link id is matched by offer id | unverified | Bring back runs after the second push, then pin and cancel run on that link, then fetch reads the stream again. |
| Pin is local and fetch does not require the tracker to store pins | unverified | Pin runs after bring back. The following fetch must succeed without the tracker echoing `pinned`. |
| Cancel restores the last local snapshot and does not call the tracker | unverified | Cancel is in the sequence. A live run that still succeeds after cancel shows the local restore did not need a remote read. |
| The tracker has no ETag and no lock | unverified | Not something smoke-real can prove. Two clients can still race. See `docs/decisions/007-local-concurrency.md`. |
| Empty offer list, pinned share 0, and a share sum other than 100 | unverified | smoke-real does not send those bodies. The local rules are in `docs/decisions/008-push-share-rules.md`. |

## Errors from the tracker

Documented response codes include 400, 401, 402, 404, 406, 500. Timeout is ours (10 seconds). Mapping to our HTTP errors is in `architecture.md`. A 401 in real mode is reported as `keitaro_unavailable` with the message "Keitaro rejected the API key" and without the key.
