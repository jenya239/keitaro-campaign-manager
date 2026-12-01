# ADR 005 — Consistency when Keitaro and Postgres disagree

## Context

Creating a campaign is several HTTP calls: read the offer, read catalogues, create the campaign, create stream 1, create stream 2, read back. Push is a read, a compare, and a write. None of this is one transaction with Postgres. The Admin API does not document a compensating delete that is safe to fire automatically, and deleting a campaign is an archive operation we do not want to run on a guess.

## Alternatives

- On any failure, `DELETE` the campaign and any streams we created. A failed delete would make things worse, and a stream that the tracker created but whose response we lost would be orphaned while we deleted a different object.
- Hold one database transaction across the HTTP calls. A slow tracker would hold row locks, and a commit still could not roll back the tracker.

## Decision

A `SyncOperation` row is the journal. Each step is `pending`, `succeeded`, or `failed`, and a succeeded step stores the ids it created. The process commits the journal between remote calls.

Resume is explicit (`POST /api/operations/{id}/resume`):

- A succeeded step is not repeated.
- Before `POST /campaigns`, we `GET /campaigns` and adopt a campaign whose `alias` is the one this operation already chose.
- Before each `POST /streams`, we `GET /campaigns/{id}/streams` and adopt a stream with the same name and type.
- We never archive or delete as part of recovery.

Push:

- Compare the remote offer fingerprint with the fingerprint stored at the last fetch or push. A difference returns 409 and does not PUT.
- If the remote already equals the body we would send (a previous PUT succeeded and the local save did not), we adopt that remote state and clear dirty. That makes a retry safe.
- A timeout or a 5xx leaves the stream dirty. The client may retry. We do not loop.

The mirror status is `partial` once the remote campaign exists and `ready` only after verify passes. Verify failure is `needs_attention`. We do not pretend the campaign is ready.

## Consequences

- A crash between "stream 1 created" and "stream 2 created" is recoverable and does not duplicate stream 1.
- The user can see which step failed.
- There is a window where the tracker has a campaign we have marked partial. That is intentional. The retry button is the repair.
- Two different idempotency keys can still create two campaigns. The same key returns the same operation.
