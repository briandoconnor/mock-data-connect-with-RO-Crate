#!/usr/bin/env bash
# Start the mock Data Connect server.
# Usage: ./scripts/run_server.sh [host] [port]
set -euo pipefail

HOST="${1:-127.0.0.1}"
PORT="${2:-8000}"

# Run from the project root regardless of where the script is called from.
cd "$(dirname "$0")/.."

echo "Starting mock Data Connect on http://${HOST}:${PORT}"
echo "  docs:   http://${HOST}:${PORT}/docs"
echo "  tables: http://${HOST}:${PORT}/tables"
exec uvicorn app.main:app --host "${HOST}" --port "${PORT}" --reload
