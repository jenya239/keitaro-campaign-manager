# ADR 004 — Cancel restores the local snapshot

## Context

Cancel, in the recording, dropped an offer that had been added and not pushed, and restored the four equal shares from the last successful publish. Two mechanisms fit that frame:

- Restore a snapshot saved at the last fetch or push, with no remote read.
- Run fetch again, which would also drop an unpublished add and would also show the remote shares.

They differ as soon as Keitaro changes after the snapshot. The recording did not contain that situation.

## Alternatives

- Re-fetch on cancel. The screen would then jump to whatever Keitaro has now, including another person's edit, and a dirty remove would be undone only because the remote still had the link. That couples "discard my draft" to "accept remote edits", which is a surprising pair.
- Ask the user which of the two they want. One extra choice on the only cancel path is harder to explain than a single rule.

## Decision

Cancel copies the snapshot back onto the live links and does not call Keitaro. The snapshot is the last fetch or the last successful push, with pin flags written through on pin and unpin (ADR 002).

So:

- An unpublished add disappears.
- An unpublished remove or bring back is undone.
- Shares return to the confirmed numbers, even if Keitaro was edited later. Those remote edits stay remote. The next fetch, or a push that loses the fingerprint check, is how they become visible.
- A pin on a snapshotted offer remains, because pin already updated the snapshot.

## Consequences

- The conflict banner and Cancel do different jobs. Cancel discards the draft. It does not resolve a remote conflict. After cancel, a fetch loads the remote state.
- The test `test_cancel_restores_snapshot_without_remote_read` changes the fake remote after the snapshot and asserts the editor still shows the snapshot.
- We do not implement the re-fetch interpretation. The limitation is stated in the README.
