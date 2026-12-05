"""Postgres advisory locks for one campaign or one create operation.

The lock is session-level, so the connection is held only while the caller is
inside the context. It is not a row lock, and it ends when the process unlocks
or the connection closes. Keitaro itself has no lock and no ETag.
"""

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine, text

from app.services.errors import ServiceError


def lock_key(namespace: str, identity: str) -> int:
    digest = hashlib.sha256(f"{namespace}:{identity}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def session_engine(bind: object) -> Engine:
    if isinstance(bind, Engine):
        return bind
    raise RuntimeError("session factory has no database engine")


@contextmanager
def advisory_lock(engine: Engine, namespace: str, identity: str, *, block: bool) -> Iterator[None]:
    key = lock_key(namespace, identity)
    connection = engine.connect()
    locked = False
    try:
        locked = _acquire(connection, key, block=block)
        yield
    finally:
        try:
            if locked:
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                connection.commit()
        finally:
            connection.close()


def _acquire(connection: Connection, key: int, *, block: bool) -> bool:
    if block:
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": key})
        connection.commit()
        return True
    got = connection.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": key}).scalar()
    connection.commit()
    if got is not True:
        raise ServiceError(
            "busy",
            "Another change is already running for this campaign.",
            409,
        )
    return True
