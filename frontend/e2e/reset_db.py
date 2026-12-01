"""Empty the local mirror before the browser suite. The fake tracker is untouched."""

import os

import psycopg

url = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://app:app@localhost:5432/campaigns",
).replace("postgresql+psycopg://", "postgresql://", 1)

with psycopg.connect(url) as connection:
    connection.execute(
        "TRUNCATE offer_links, stream_mirrors, sync_operations, campaign_mirrors "
        "RESTART IDENTITY CASCADE"
    )
    connection.commit()
