#!/bin/sh
# Apply database migrations and import starter content (idempotent), then start the app.
set -e
python -m app.cli init-db
exec "$@"
