"""Empty the local mirror before the browser suite. The fake tracker is untouched.

The database name must end with _test. The demo database is not a target.
"""

import os
import sys
from pathlib import Path

import psycopg

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from app.db import assert_test_database

url = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://app:app@localhost:5432/campaigns_e2e_test",
)
assert_test_database(url)
plain = url.replace("postgresql+psycopg://", "postgresql://", 1)

with psycopg.connect(plain) as connection:
    connection.execute(
        "TRUNCATE offer_links, stream_mirrors, sync_operations, campaign_mirrors "
        "RESTART IDENTITY CASCADE"
    )
    connection.commit()
