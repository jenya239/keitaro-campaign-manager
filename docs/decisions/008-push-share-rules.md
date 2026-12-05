# 008. What a push is allowed to send

## Context

The editor allocates shares locally (M1) and push sends that body. Keitaro is not documented here as accepting an empty offer list, a pinned share of 0, or active shares that do not sum to 100. There has been no live check.

## Decision

These rules are local safety checks. They run before any tracker call.

- Reject an empty offer set with `422 invalid_shares`. A replace with no offers could wipe the stream.
- Reject a push whose active shares do not sum to 100, with the same code. Disabled shares are excluded from the sum. M1 is supposed to produce 100, and a tracker might rescale or reject anything else.
- Allow a pinned share of 0 when the active shares still sum to 100. Pinning does not redistribute, so a zero pin is a real local state.

## Not verified

A live Keitaro might accept the bodies we reject, or reject the pinned zero we allow. `make smoke-real` is the check, and it has not been run against a reachable tracker.
