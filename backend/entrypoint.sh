#!/bin/sh
set -eu
if [ -f /srv/alembic.ini ]; then
  alembic upgrade head
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
