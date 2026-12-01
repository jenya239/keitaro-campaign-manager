.PHONY: install lint format typecheck test test-unit test-integration e2e mutation smoke-real up down

export DATABASE_URL ?= postgresql+psycopg://app:app@localhost:5432/campaigns_test

install:
	python3 -m venv .venv
	.venv/bin/pip install -e "./backend[dev]"
	cd frontend && npm install

lint:
	cd backend && ruff check . && ruff format --check .

format:
	cd backend && ruff format . && ruff check --fix .

typecheck:
	cd backend && mypy app
	cd frontend && npx tsc --noEmit

test:
	cd backend && pytest

test-unit:
	cd backend && pytest tests/unit tests/replay tests/contracts

test-integration:
	cd backend && pytest tests/integration

e2e:
	cd frontend && PYTHON=$${PYTHON:-python3} npm run e2e

mutation:
	cd backend && python -m mutmut run --test-time-multiplier 8

smoke-real:
	cd backend && PYTHONPATH=. $${PYTHON:-python3} scripts/smoke_real.py

up:
	docker compose up --build

down:
	docker compose down
