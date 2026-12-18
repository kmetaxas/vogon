#!/usr/bin/env bash
# Run inside nix develop; services use a disposable directory, never project data.
set -euo pipefail
project_root="${VOGON_DEV_ROOT:-$PWD}"
export VOGON_DEV_ROOT
VOGON_DEV_ROOT=$(mktemp -d)
cleanup() {
  vogon-services down >/dev/null 2>&1 || true
  rm -rf "$VOGON_DEV_ROOT"
}
trap cleanup EXIT
# Reserve distinct ephemeral ports while discovering them (small release/start race).
read -r VOGON_POSTGRES_PORT VOGON_TEMPORAL_PORT VOGON_TEMPORAL_UI_PORT VOGON_OLLAMA_PORT OLLAMA_CHECK_PORT < <(python - <<'PY'
import socket
sockets = [socket.socket() for _ in range(5)]
for sock in sockets:
    sock.bind(("127.0.0.1", 0))
print(*(sock.getsockname()[1] for sock in sockets))
PY
)
export VOGON_POSTGRES_PORT VOGON_TEMPORAL_PORT VOGON_TEMPORAL_UI_PORT VOGON_OLLAMA_PORT OLLAMA_CHECK_PORT
export PGPORT="$VOGON_POSTGRES_PORT"
export TEMPORAL_ADDRESS="127.0.0.1:$VOGON_TEMPORAL_PORT"
# Give the cluster an empty model cache so the real ~/.ollama cache is untouched.
export OLLAMA_MODELS="$VOGON_DEV_ROOT/.dev/ollama-models"
# Failure cases must fail.
if vogon-postgres invalid; then exit 1; fi
if vogon-postgres start; then exit 1; fi
if vogon-services bogus; then exit 1; fi
vogon-services up
vogon-services up          # idempotent
vogon-services status
vogon-services logs all | tail -n 5
psql -h 127.0.0.1 -U postgres -d vogon -v ON_ERROR_STOP=1 \
  -c "SELECT '[1,2,3]'::vector; SELECT similarity('vogon', 'vogon'); SHOW listen_addresses;"
if [[ "${VOGON_SMOKE_MIGRATE:-0}" == 1 ]]; then
  (cd "$project_root" && vogon-django check)
  (cd "$project_root" && vogon-django migrate --noinput)
fi
temporal operator cluster health
curl -fsS "http://127.0.0.1:$VOGON_TEMPORAL_UI_PORT" >/dev/null
curl -fsS "http://127.0.0.1:$VOGON_OLLAMA_PORT/api/tags" >/dev/null
test -s "$VOGON_DEV_ROOT/.dev/temporal.sqlite"
if [[ "${VOGON_SMOKE_OLLAMA:-0}" == 1 ]]; then
  # Verify the requested models exist in the user's real Ollama cache. If a
  # server is already answering on the default port, query it read-only;
  # otherwise start our pinned server against the real cache on a spare port.
  tags=""
  if ! tags="$(curl -fsS --max-time 3 http://127.0.0.1:11434/api/tags)"; then
    OLLAMA_MODELS="$HOME/.ollama/models" VOGON_OLLAMA_PORT="$OLLAMA_CHECK_PORT" \
      vogon-ollama serve >"$VOGON_DEV_ROOT/ollama-real.log" 2>&1 &
    real_pid=$!
    for _ in {1..60}; do
      tags="$(curl -fsS --max-time 3 "http://127.0.0.1:$OLLAMA_CHECK_PORT/api/tags" 2>/dev/null)" && break
      sleep 1
    done
    kill "$real_pid" 2>/dev/null || true
  fi
  for m in embeddinggemma nimble; do
    if ! printf '%s' "$tags" | grep -q "\"name\":\"$m"; then
      echo "model $m not found in ~/.ollama/models" >&2
      exit 1
    fi
  done
  echo "Cached models present: embeddinggemma, nimble"
fi
vogon-services down
vogon-services down        # idempotent
vogon-services status
if pg_isready -h 127.0.0.1 -p "$PGPORT"; then exit 1; fi
if curl -fsS "http://127.0.0.1:$VOGON_TEMPORAL_UI_PORT" >/dev/null 2>&1; then exit 1; fi
if curl -fsS "http://127.0.0.1:$VOGON_OLLAMA_PORT/api/tags" >/dev/null 2>&1; then exit 1; fi
test ! -e "$VOGON_DEV_ROOT/.dev/postgres.pid"
test ! -e "$VOGON_DEV_ROOT/.dev/temporal.pid"
test ! -e "$VOGON_DEV_ROOT/.dev/ollama.pid"
echo "Native PostgreSQL/pgvector, Temporal, Ollama, vogon-services and vogon-django smoke checks passed."
