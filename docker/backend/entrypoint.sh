#!/bin/sh

set -eu

# A persistent SSE/browser stream must not hold source reloads open forever.
# This bounds Uvicorn's connection/task drain, not the ASGI lifespan cleanup.
GRACEFUL_SHUTDOWN_SECONDS="${BACKEND_GRACEFUL_SHUTDOWN_SECONDS:-30}"
case "$GRACEFUL_SHUTDOWN_SECONDS" in
  ''|*[!0-9]*|????*)
    echo "BACKEND_GRACEFUL_SHUTDOWN_SECONDS must be an integer from 1 to 300" >&2
    exit 2
    ;;
esac
if [ "$GRACEFUL_SHUTDOWN_SECONDS" -lt 1 ] || [ "$GRACEFUL_SHUTDOWN_SECONDS" -gt 300 ]; then
  echo "BACKEND_GRACEFUL_SHUTDOWN_SECONDS must be an integer from 1 to 300" >&2
  exit 2
fi

wait_for_tcp() {
  host="$1"
  port="$2"
  label="$3"

  echo "Waiting for ${label} on ${host}:${port}..."
  python - "$host" "$port" "$label" <<'PY'
import socket
import sys
import time

host = sys.argv[1]
port = int(sys.argv[2])
label = sys.argv[3]

deadline = time.time() + 120
last_error = None

while time.time() < deadline:
    try:
        with socket.create_connection((host, port), timeout=2):
            print(f"{label} is reachable")
            raise SystemExit(0)
    except OSError as exc:
        last_error = exc
        time.sleep(1)

raise SystemExit(f"Timed out waiting for {label}: {last_error}")
PY
}

DB_HOST="${DATABASE_HOST:-postgres}"
DB_PORT="${DATABASE_PORT:-5432}"
REDIS_HOST_VALUE="${REDIS_HOST:-redis}"
REDIS_PORT_VALUE="${REDIS_PORT:-6379}"

wait_for_tcp "$DB_HOST" "$DB_PORT" "Postgres"
wait_for_tcp "$REDIS_HOST_VALUE" "$REDIS_PORT_VALUE" "Redis"

echo "Applying Alembic migrations..."
python -m alembic upgrade head

echo "Starting backend..."
if [ "${BACKEND_RELOAD:-false}" = "true" ]; then
  # WatchFiles adds the working directory even with --reload-dir /app/app.
  # Exclude non-application trees so helper scripts, tests and generated tools
  # do not restart the harness while it is authoring or verifying capabilities.
  # Keep cwd/import/resource resolution unchanged and retain app.py reloads.
  mkdir -p /app/generated_tools
  set -- python -m uvicorn app:app --host 0.0.0.0 --port 8000 --timeout-graceful-shutdown "$GRACEFUL_SHUTDOWN_SECONDS" --reload --reload-dir /app/app
  for candidate in /app/* /app/.[!.]* /app/..?*; do
    if [ -d "$candidate" ] && [ "$candidate" != "/app/app" ]; then
      set -- "$@" --reload-exclude "$candidate"
    elif [ -f "$candidate" ] && [ "$candidate" != "/app/app.py" ]; then
      case "$candidate" in
        *.py) set -- "$@" --reload-exclude "$candidate" ;;
      esac
    fi
  done
  exec "$@"
fi

exec python -m uvicorn app:app --host 0.0.0.0 --port 8000 --timeout-graceful-shutdown "$GRACEFUL_SHUTDOWN_SECONDS"
