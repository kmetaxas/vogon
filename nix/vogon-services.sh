#!/usr/bin/env bash
# vogon-services: start/stop the local Nix dev cluster (PostgreSQL, Temporal, Ollama).
# Foreground logs go to .dev/logs/; data is never deleted by 'down'.
set -euo pipefail

cd "${VOGON_DEV_ROOT:-$PWD}"
mkdir -p .dev/logs

export PGPORT="${VOGON_POSTGRES_PORT:-5432}"
TPORT="${VOGON_TEMPORAL_PORT:-7233}"
UIPORT="${VOGON_TEMPORAL_UI_PORT:-8233}"
OPORT="${VOGON_OLLAMA_PORT:-11434}"
PG_PIDFILE=".dev/postgres.pid"
T_PIDFILE=".dev/temporal.pid"
O_PIDFILE=".dev/ollama.pid"
PG_LOG=".dev/logs/postgres.log"
T_LOG=".dev/logs/temporal.log"
O_LOG=".dev/logs/ollama.log"

pid_alive() { [[ -n "${1:-}" ]] && kill -0 "$1" 2>/dev/null; }
pg_accepting() { pg_isready -h 127.0.0.1 -p "$PGPORT" >/dev/null 2>&1; }
temporal_serving() { temporal operator cluster health --address "127.0.0.1:$TPORT" >/dev/null 2>&1; }
ollama_serving() { curl -fsS --max-time 2 "http://127.0.0.1:$OPORT/api/tags" >/dev/null 2>&1; }

pg_state() {
  if [[ -f "$PG_PIDFILE" ]]; then
    local pid
    pid="$(<"$PG_PIDFILE")"
    if pid_alive "$pid"; then echo running; return; fi
    rm -f "$PG_PIDFILE"
  fi
  if pg_accepting; then echo external; else echo stopped; fi
}

t_state() {
  if [[ -f "$T_PIDFILE" ]]; then
    local pid
    pid="$(<"$T_PIDFILE")"
    if pid_alive "$pid"; then echo running; return; fi
    rm -f "$T_PIDFILE"
  fi
  if temporal_serving; then echo external; else echo stopped; fi
}

o_state() {
  if [[ -f "$O_PIDFILE" ]]; then
    local pid
    pid="$(<"$O_PIDFILE")"
    if pid_alive "$pid"; then echo running; return; fi
    rm -f "$O_PIDFILE"
  fi
  if ollama_serving; then echo external; else echo stopped; fi
}

start_pg() {
  case "$(pg_state)" in
    running) echo "postgres: already running (pid $(<"$PG_PIDFILE"))" ;;
    external)
      echo "postgres: port $PGPORT is used by a process this setup does not manage; leaving it alone." >&2
      ;;
    stopped)
      vogon-postgres init >/dev/null
      nohup vogon-postgres start >>"$PG_LOG" 2>&1 &
      local pid=$!
      echo "$pid" >"$PG_PIDFILE"
      for _ in {1..60}; do pg_accepting && break; sleep 1; done
      if ! pg_accepting; then
        echo "postgres failed to become ready; last log lines:" >&2
        tail -n 20 "$PG_LOG" >&2
        rm -f "$PG_PIDFILE"
        return 1
      fi
      vogon-postgres setup >/dev/null
      echo "postgres: started (pid $pid), ready on 127.0.0.1:$PGPORT" ;;
  esac
}

start_temporal() {
  case "$(t_state)" in
    running) echo "temporal: already running (pid $(<"$T_PIDFILE"))" ;;
    external)
      echo "temporal: server on port $TPORT is not managed by this setup; leaving it alone." >&2
      ;;
    stopped)
      nohup vogon-temporal >>"$T_LOG" 2>&1 &
      local pid=$!
      echo "$pid" >"$T_PIDFILE"
      for _ in {1..120}; do temporal_serving && break; sleep 1; done
      if ! temporal_serving; then
        echo "temporal failed to become ready; last log lines:" >&2
        tail -n 20 "$T_LOG" >&2
        rm -f "$T_PIDFILE"
        return 1
      fi
      echo "temporal: started (pid $pid), grpc 127.0.0.1:$TPORT, ui http://127.0.0.1:$UIPORT" ;;
  esac
}

start_ollama() {
  case "$(o_state)" in
    running) echo "ollama: already running (pid $(<"$O_PIDFILE"))" ;;
    external)
      echo "ollama: port $OPORT is used by a process this setup does not manage; leaving it alone." >&2
      ;;
    stopped)
      nohup vogon-ollama serve >>"$O_LOG" 2>&1 &
      local pid=$!
      echo "$pid" >"$O_PIDFILE"
      for _ in {1..120}; do ollama_serving && break; sleep 1; done
      if ! ollama_serving; then
        echo "ollama failed to become ready; last log lines:" >&2
        tail -n 20 "$O_LOG" >&2
        rm -f "$O_PIDFILE"
        return 1
      fi
      echo "ollama: started (pid $pid), api http://127.0.0.1:$OPORT, models ${OLLAMA_MODELS:-$HOME/.ollama/models}" ;;
  esac
}

stop_one() {
  local pidfile="$1" name="$2"
  if [[ ! -f "$pidfile" ]]; then
    echo "$name: nothing to stop (no pidfile)" >&2
    return 0
  fi
  local pid
  pid="$(<"$pidfile")"
  if ! pid_alive "$pid"; then
    echo "$name: removed stale pidfile" >&2
    rm -f "$pidfile"
    return 0
  fi
  kill "$pid" 2>/dev/null || true
  for _ in {1..15}; do pid_alive "$pid" || break; sleep 1; done
  if pid_alive "$pid"; then kill -9 "$pid" 2>/dev/null || true; fi
  rm -f "$pidfile"
  echo "$name: stopped (pid $pid)"
}

status() {
  local pg_state_value t_state_value o_state_value
  pg_state_value="$(pg_state)"
  t_state_value="$(t_state)"
  o_state_value="$(o_state)"
  case "$pg_state_value" in
    running) echo "postgres: running (pid $(<"$PG_PIDFILE")) on 127.0.0.1:$PGPORT (log: $PG_LOG)" ;;
    external) echo "postgres: external process on 127.0.0.1:$PGPORT (not managed here)" ;;
    stopped) echo "postgres: stopped (port 127.0.0.1:$PGPORT)" ;;
  esac
  case "$t_state_value" in
    running) echo "temporal: running (pid $(<"$T_PIDFILE")) grpc 127.0.0.1:$TPORT, ui http://127.0.0.1:$UIPORT (log: $T_LOG)" ;;
    external) echo "temporal: external server on 127.0.0.1:$TPORT (not managed here)" ;;
    stopped) echo "temporal: stopped (grpc 127.0.0.1:$TPORT, ui 127.0.0.1:$UIPORT)" ;;
  esac
  case "$o_state_value" in
    running) echo "ollama: running (pid $(<"$O_PIDFILE")) api http://127.0.0.1:$OPORT (log: $O_LOG)" ;;
    external) echo "ollama: external server on 127.0.0.1:$OPORT (not managed here)" ;;
    stopped) echo "ollama: stopped (api 127.0.0.1:$OPORT)" ;;
  esac
}

logs() {
  local svc="${1:-all}"
  case "$svc" in
    postgres) tail -n 100 "$PG_LOG" 2>/dev/null || echo "no postgres log yet" ;;
    temporal) tail -n 100 "$T_LOG" 2>/dev/null || echo "no temporal log yet" ;;
    ollama) tail -n 100 "$O_LOG" 2>/dev/null || echo "no ollama log yet" ;;
    all)
      echo "== postgres =="
      tail -n 50 "$PG_LOG" 2>/dev/null || echo "(no postgres log yet)"
      echo "== temporal =="
      tail -n 50 "$T_LOG" 2>/dev/null || echo "(no temporal log yet)"
      echo "== ollama =="
      tail -n 50 "$O_LOG" 2>/dev/null || echo "(no ollama log yet)"
      ;;
    *) echo "Usage: vogon-services logs [postgres|temporal|ollama|all]" >&2; return 2 ;;
  esac
}

usage() {
  echo "Usage: vogon-services {up|start|down|stop|status|logs [service]}" >&2
  echo "  up     start PostgreSQL, Temporal and Ollama, wait until ready, run DB setup" >&2
  echo "  down   stop the processes this setup started (data is preserved)" >&2
  echo "  status show running state, endpoints, and log paths" >&2
  echo "  logs   tail service logs (.dev/logs/)" >&2
}

case "${1:-}" in
  up|start)
    start_pg
    start_temporal
    start_ollama
    echo "---"
    status
    ;;
  down|stop)
    stop_one "$O_PIDFILE" ollama
    stop_one "$T_PIDFILE" temporal
    stop_one "$PG_PIDFILE" postgres
    ;;
  status) status ;;
  logs) logs "${2:-all}" ;;
  *) usage; exit 2 ;;
esac
