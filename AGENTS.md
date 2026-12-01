# Agents

This repository is a modular monolith: FastAPI and SQLAlchemy in `backend/`, React in `frontend/`. Read `docs/architecture.md` and `docs/assumptions.md` before changing sync behaviour.

- Domain code under `backend/app/domain` must stay free of FastAPI, SQLAlchemy, and HTTP.
- Keitaro access goes through `KeitaroGateway`. Do not call `httpx` from a service.
- Do not mutate state on GET. Do not log `Api-Key` or request bodies.
- Demo mode (`KEITARO_MODE=fake`) and real mode share the same services.
- Do not commit `.env`, API keys, tracker hostnames from customer data, or identifiers copied from the research recording.
- Tests: `make test` (Postgres required for integration). `make lint` and `make typecheck` should pass before a commit.
- Write or extend a failing test before changing domain logic in `backend/app/domain`.
- Do not call a UI change done until the affected screen has been used in a browser: click, type, and submit the path you changed.
- Never weaken, skip, or delete a test to make it pass. Fix the code or correct the assertion only when the assertion was wrong, and say which.
- A claim that something works names the command and the output. Do not report a check you did not run.
- No secrets in the repo, fixtures, screenshots, or commit history. Keitaro credentials stay in the backend environment.
- Record an open question as a decision in `docs/assumptions.md` instead of leaving a silent branch.
