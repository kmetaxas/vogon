#!/usr/bin/env bash
# vogon-django: run manage.py with defaults matching the local Nix dev cluster.
# These values are exported before Django starts, so they take precedence over
# .env (python-dotenv does not override already-set variables). Override any
# of them per command, e.g.: DJANGO_DB_PORT=55432 vogon-django migrate
set -euo pipefail

[[ -f manage.py ]] || { echo "Run vogon-django from the Vogon repository root." >&2; exit 1; }

export DJANGO_DB_HOST="${DJANGO_DB_HOST:-127.0.0.1}"
export DJANGO_DB_PORT="${DJANGO_DB_PORT:-${VOGON_POSTGRES_PORT:-5432}}"
export DJANGO_DB_NAME="${DJANGO_DB_NAME:-vogon}"
export DJANGO_DB_USER="${DJANGO_DB_USER:-postgres}"
export DJANGO_DB_PASSWORD="${DJANGO_DB_PASSWORD:-postgres}"
export TEMPORAL_HOST="${TEMPORAL_HOST:-127.0.0.1:${VOGON_TEMPORAL_PORT:-7233}}"
export DJANGO_ALLOWED_HOSTS="${DJANGO_ALLOWED_HOSTS:-localhost,127.0.0.1}"

if [[ -n "${VIRTUAL_ENV:-}" && -x "$VIRTUAL_ENV/bin/python" ]]; then
  exec "$VIRTUAL_ENV/bin/python" manage.py "$@"
fi
exec python manage.py "$@"
