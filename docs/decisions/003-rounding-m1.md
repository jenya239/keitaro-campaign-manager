# ADR 003 — Remainder rule M1

## Context

After add, remove, or bring back, every active unpinned share is an integer. The pool is `P = 100 − (sum of pinned active shares)`. The base share is `floor(P / n)` and `r = P mod n` extra points are handed out one each. The recording shows `r = 1` only. Five different choices of who receives the extra point fit those rows. They are not the same rule at `n = 6` (`P = 100` gives `r = 4`) or `n = 7` (`r = 2`).

## Alternatives

- M5, give the extra points to the most recently added or restored links.
- M11, give them by remote list position.
- M12′, give them to the previously smallest share, breaking ties by remote position.
- M15, cumulative `floor(P * i / n) − floor(P * (i−1) / n)` in display order. At `r = 1` this matches M1. At `n = 6`, `P = 100` it yields `16, 17, 17, 16, 17, 17` rather than M1's `16, 16, 17, 17, 17, 17`.

M2 (first in display order), creation-order rules, offer-id rules, half-up, and banker's rounding disagree with a recorded row. They are not candidates.

## Decision

**M1.** Sort the active unpinned links by the display order they had before this redistribution. Give `floor(P / n)` to each. Give `+1` to the last `r` links in that order.

Display order, used both for the screen and as the M1 order, is:

1. Active links before removed or disabled links.
2. Higher share first.
3. Lower `creation_order` first.
4. Lower `offer_id` first, so a tie cannot depend on dict order.

`creation_order` is assigned once and is not changed by bring back. The sort uses the shares from before redistribution, so the rule is not defined in terms of the shares it just produced.

`P < 0` raises `pinned_over_100` and does not change any share. `n = 0` leaves pinned shares as they are. Removed and disabled links are stored at share 0 when they are outside the pool, except that a disabled link keeps the share Keitaro reported (it is not a participant and it is not rewritten to 0).

The function is pure. It does not read the clock, the database, or the network. The same input always returns the same shares. Feeding the output back in can move the extra points, because those points change which rows count as last. Callers run it once per add, remove, or bring back, using the shares from before that change.

## Consequences

- Every recorded pattern in `requirements.md` matches M1, including "the extra point went to the last displayed participant".
- Tests for `n = 6` and `n = 7` state the M1 numbers and are labelled as this decision.
- If a later measurement shows the original product used M15 or M5, this ADR is the place to change. The tests that would fail are the decision tests, not the recorded-pattern tests, except where those patterns already eliminated a rule.
