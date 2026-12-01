# ADR 006 — Fake Keitaro adapter

## Context

A reviewer has to run the product without a tracker and without an API key. The fake must be good enough to exercise create, fetch, push, conflict, and failure. A second, thinner code path for demo mode would let the demo pass while the real client is wrong.

## Alternatives

- Record and replay HTTP fixtures only. That covers the contract tests and does not give the UI a tracker that changes when the user pushes.
- A standalone mock server in another process. Same behaviour, more moving parts. The assignment asks for sufficient infrastructure.

## Decision

`KeitaroGateway` is a `Protocol`. `HttpxKeitaroGateway` is the real client. `FakeKeitaroGateway` is an in-memory tracker used when `KEITARO_MODE=fake` (the default). Application services take the protocol and do not branch on the mode, except the demo routes that arm faults and external edits. Those routes answer 404 when the mode is `real`.

The fake:

- Serves fictional domains, groups, sources, offers, filter catalogues, and one seeded campaign.
- Implements create campaign, create stream, get, list, and `PUT /streams/{id}` offer replace: the same `offer_id` keeps its link id, a new `offer_id` gets a new id, an omitted offer is removed.
- Can fail a chosen request a chosen number of times, and can replace a stream's offers as if a person edited the tracker.

The HTTP client is what the contract tests inspect. The fake is not used as evidence that the real tracker accepts a body.

## Consequences

- Demo and tests share the create and editor services with production.
- A bug in the fake's replace rule can hide a bug in push. Contract tests lock the HTTP client's body separately, and one integration test asserts the fake's id-preserving replace because that rule is what the editor's "new id after bring back" behaviour depends on.
- Switching to a real tracker is configuration only: `KEITARO_MODE=real`, `KEITARO_URL`, `KEITARO_API_KEY`.
