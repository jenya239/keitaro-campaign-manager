# ADR 001 — Modular monolith

## Context

The product is one backend and one browser UI. It talks to one external HTTP API and one Postgres database. The assignment asks for a structure a tech lead can read, and it rules out microservices, queues, and extra datastores.

## Alternatives

- Split create-campaign and the editor into separate services. They share the mirror and the Keitaro client, so a network boundary would duplicate both.
- A hexagonal framework with a factory per port. The only ports we need are the database session and the Keitaro client.

## Decision

One FastAPI process. Packages are `api` (HTTP), `services` (use cases), `domain` (pure rules), `persistence` (SQLAlchemy), and `integrations.keitaro` (HTTP and the fake). The Keitaro boundary is a `Protocol`. Services depend on that protocol. Tests pass the fake or a contract double. There is no DI container.

## Consequences

- A change to share maths cannot import FastAPI, SQLAlchemy, or HTTP.
- Demo mode and real mode are two implementations of one protocol, selected from configuration.
- Scaling out is a later problem. Nothing here prevents a second process from reading the same database, but we do not run one.
