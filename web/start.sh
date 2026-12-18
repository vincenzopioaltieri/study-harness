#!/usr/bin/env bash
# Single-command launcher and clean shutdown manager for Tutor Studio Local Web App.
# Usage:
#   ./web/start.sh          # Build frontend if needed and serve on http://127.0.0.1:8000
#   ./web/start.sh --dev    # Run FastAPI (--reload) + Vite HMR dev server with joint cleanup
#   ./web/start.sh --stop   # Stop a running background/active instance cleanly
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_UVICORN="$ROOT/.venv/bin/uvicorn"
VENV_PYTHON="$ROOT/.venv/bin/python"
FRONTEND_DIR="$ROOT/web/frontend"
VITE_BIN="$FRONTEND_DIR/node_modules/.bin/vite"
DIST_INDEX="$FRONTEND_DIR/dist/index.html"
PID_DIR="$ROOT/web/.pids"
PID_FILE="$PID_DIR/server.pid"
HOST="127.0.0.1"
PORT="${PORT:-8000}"

is_our_process() {
  local pid="$1"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null || return 1
  if [ -r "/proc/$pid/cmdline" ]; then
    tr '\0' ' ' < "/proc/$pid/cmdline" | grep -qE 'uvicorn|vite' || return 1
  fi
  return 0
}

stop_pid_gracefully() {
  local pid="$1"
  if is_our_process "$pid"; then
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 1 25); do
      kill -0 "$pid" 2>/dev/null || return 0
      sleep 0.2
    done
    if is_our_process "$pid"; then
      kill -9 "$pid" 2>/dev/null || true
    fi
  fi
}

stop_existing() {
  if [ -f "$PID_FILE" ]; then
    local pid
    while IFS= read -r pid; do
      [ -n "$pid" ] || continue
      if is_our_process "$pid"; then
        echo "[tutor-studio] Stopping running process (PID $pid)..."
        stop_pid_gracefully "$pid"
      fi
    done < "$PID_FILE"
    rm -f "$PID_FILE"
  fi
}

remove_pid_file_if_owned() {
  local expected="$1"
  if [ -f "$PID_FILE" ] && [ "$(cat "$PID_FILE" 2>/dev/null || true)" = "$expected" ]; then
    rm -f "$PID_FILE"
  fi
}

if [ "${1:-}" = "--stop" ]; then
  stop_existing
  echo "[tutor-studio] Stopped."
  exit 0
fi

if [ ! -x "$VENV_UVICORN" ]; then
  echo "[ERROR] Missing $VENV_UVICORN. Create .venv and install fastapi + uvicorn first." >&2
  exit 1
fi

mkdir -p "$PID_DIR"
stop_existing

wait_for_api() {
  local child_pid="$1"
  "$VENV_PYTHON" - "$HOST" "$PORT" "$child_pid" <<'PY'
import os, sys, time, urllib.request
host, port, pid = sys.argv[1], sys.argv[2], int(sys.argv[3])
url = f"http://{host}:{port}/api/health"
for _ in range(40):
    try:
        os.kill(pid, 0)
    except OSError:
        sys.exit(1)
    try:
        with urllib.request.urlopen(url, timeout=0.5) as resp:
            if resp.status == 200:
                sys.exit(0)
    except Exception:
        time.sleep(0.25)
sys.exit(1)
PY
}

if [ "${1:-}" = "--dev" ]; then
  API_PID=""
  VITE_PID=""
  OWNED_CONTENT=""
  cleanup_dev() {
    trap - HUP INT TERM EXIT
    echo ""
    echo "[tutor-studio] Shutting down dev servers..."
    [ -n "$VITE_PID" ] && stop_pid_gracefully "$VITE_PID"
    [ -n "$API_PID" ] && stop_pid_gracefully "$API_PID"
    [ -n "$OWNED_CONTENT" ] && remove_pid_file_if_owned "$OWNED_CONTENT"
    wait 2>/dev/null || true
  }
  trap cleanup_dev HUP INT TERM EXIT

  cd "$ROOT"
  "$VENV_UVICORN" web.api:app --reload --host "$HOST" --port "$PORT" &
  API_PID=$!
  OWNED_CONTENT="$API_PID"
  printf '%s\n' "$OWNED_CONTENT" > "$PID_FILE"
  wait_for_api "$API_PID"

  (cd "$FRONTEND_DIR" && "$VITE_BIN" --host 127.0.0.1 --port 5173) &
  VITE_PID=$!
  OWNED_CONTENT="$(printf '%s\n%s' "$API_PID" "$VITE_PID")"
  printf '%s\n' "$OWNED_CONTENT" > "$PID_FILE"
  echo "[tutor-studio] Dev mode ready -> http://127.0.0.1:5173 (API: http://$HOST:$PORT)"
  wait -n "$API_PID" "$VITE_PID"
  exit 0
fi

needs_build=0
if [ ! -f "$DIST_INDEX" ]; then
  needs_build=1
elif [ -n "$(find "$FRONTEND_DIR/src" "$FRONTEND_DIR/index.html" -newer "$DIST_INDEX" 2>/dev/null)" ]; then
  needs_build=1
fi

if [ "$needs_build" -eq 1 ]; then
  echo "[tutor-studio] Building production frontend..."
  npm --prefix "$FRONTEND_DIR" run build
fi

SERVER_PID=""
cleanup_prod() {
  trap - HUP INT TERM EXIT
  if [ -n "$SERVER_PID" ] && is_our_process "$SERVER_PID"; then
    echo ""
    echo "[tutor-studio] Shutting down server (PID $SERVER_PID)..."
    stop_pid_gracefully "$SERVER_PID"
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  [ -n "$SERVER_PID" ] && remove_pid_file_if_owned "$SERVER_PID"
}
trap cleanup_prod HUP INT TERM EXIT

cd "$ROOT"
"$VENV_UVICORN" web.api:app --host "$HOST" --port "$PORT" --log-level warning &
SERVER_PID=$!
printf '%s\n' "$SERVER_PID" > "$PID_FILE"

if ! wait_for_api "$SERVER_PID"; then
  echo "[ERROR] Backend failed to become healthy on http://$HOST:$PORT" >&2
  exit 1
fi

echo "[tutor-studio] Ready at http://$HOST:$PORT (Ctrl+C or './web/start.sh --stop' to exit)"
wait "$SERVER_PID"
