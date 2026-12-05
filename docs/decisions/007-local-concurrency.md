# 007. Local concurrency, and the race Keitaro still allows

Create resume and the editor can be called twice at the same time. Keitaro has
no record lock and no ETag, so this service only serializes its own writers.

## Decision

- One Postgres advisory lock per create operation. A second resume of that
  operation waits, then sees the journal. It does not post the campaign again.
  The lock is held for the whole resume, including the HTTP calls, on its own
  connection. The database transaction that writes the journal is still opened
  only after each HTTP call returns.
- One try-lock per local campaign for push, fetch, cancel, and local offer
  edits. The loser gets `409 busy` and does not call Keitaro.
- `campaign_mirrors.version` increments on those writes. A write that still has
  the previous version gets `409 stale` and does not overwrite the row.

## Residual race

Two of our own requests no longer interleave. A change made in the Keitaro UI,
or by another client with the same API key, can still land between our read and
our write. Push reads the stream back after the write and keeps the local draft
when the offer set or the shares differ. That detects the race; it does not
close it. A crash after the remote write and before the local commit is covered
by the create journal and by the push read-back, not by a remote lock.
