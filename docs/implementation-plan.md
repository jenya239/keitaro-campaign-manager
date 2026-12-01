# Implementation plan

The work lands as a sequence of commits. Each commit is made after the checks named on that line pass. Dates are the real commit times.

1. **docs: define requirements and acceptance criteria.** This file, `requirements.md`, `functional-model.md`, `assumptions.md`.
2. **docs: design architecture and sync state model.** `architecture.md`, `data-model.md`, `state-machine.md`, `keitaro-api-mapping.md`, the ADRs.
3. **chore: bootstrap application and CI.** Python package, FastAPI app, Vite app, Compose, Makefile, Ruff, mypy, pytest, GitHub Actions, gitleaks. The app answers `/api/health`.
4. **feat: add persistence models and migrations.** The four tables. A migration test applies Alembic on Postgres.
5. **feat: implement deterministic offer allocation.** Failing unit tests first, then M1, including Hypothesis properties.
6. **feat: introduce Keitaro gateway and fake adapter.** Protocol, HTTP client, contract tests against prepared responses, fake tracker.
7. **feat: create campaigns with ordered streams.** Journal, partial failure, resume.
8. **feat: reconcile campaign streams from Keitaro.** Fetch, offer-id matching, no normalisation, dirty guard.
9. **feat: implement staged offer editing.** Add, remove, bring back, pin, unpin, dirty.
10. **feat: implement push and cancel workflows.** Fingerprint conflict, snapshot cancel, retry adoption.
11. **feat: build campaign creation interface.**
12. **feat: build stream editor interface.**
13. **test: cover video replay and failure scenarios.** Recorded patterns, Playwright, fault injection.
14. **docs: finalize demo and deployment guide.** README, demo script, screenshots, `engineering-process.md`.

Refactors and fixes are extra commits when a check fails or a review finds a defect. They are not folded back into earlier commits.

`engineering-process.md` is written at step 14 from what actually happened.
