# ADR 002 — Local mirror and staged editing

## Context

The recorded editor changes shares, then publishes them in a separate step. Fetch must tolerate a remote total that is not 100, and it must keep rows the remote no longer has. Pin exists only in the wrapper.

## Alternatives

- Edit Keitaro directly on every click. That contradicts the recorded dirty state, and it makes Cancel and conflict detection much harder.
- Store only the dirty diff. Fetch, Cancel, and "what will push send" then have to be reconstructed. A full mirror of the links we display is smaller than that machinery.

## Decision

`CampaignMirror`, `StreamMirror`, and `OfferLink` hold the working copy. `StreamMirror.snapshot` holds the last confirmed copy, including pin flags. A stream is dirty when the publishable projection (offer id, share, status) of the live links differs from the snapshot. Pin updates both copies, so it does not dirty the stream.

Keitaro is contacted by Fetch (read), Push (one PUT of the offer list), and by the create-campaign flow. Add, remove, bring back, pin, unpin, and cancel are local.

Links are unique on `(stream, offer_id)`. See `assumptions.md`.

## Consequences

- Reload shows the same edits, because the working copy is in Postgres.
- The snapshot can lag the remote if someone edits Keitaro after fetch. Push compares fingerprints and refuses on mismatch. It does not overwrite.
- We store offer names and remote link ids because the UI and the recreate check need them. We do not store clicks, filters of imported streams beyond what create wrote, or raw response archives.
