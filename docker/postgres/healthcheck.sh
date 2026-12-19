#!/usr/bin/env bash
set -euo pipefail

# TCP is intentional: do not report the temporary initialization server healthy.
pg_isready -h 127.0.0.1 -U "$POSTGRES_USER" -d postgres > /dev/null

# Verify initialization reached the end, not merely that PostgreSQL accepts TCP.
ready="$(PGPASSWORD="$POSTGRES_PASSWORD" psql -X -h 127.0.0.1 \
  -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 -Atqc \
  'SELECT ready FROM bootstrap.status WHERE id = 1')"
test "$ready" = t
