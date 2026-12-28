#!/usr/bin/env bash
# Start both APIs in one container: Flask graph-admin :5555, FastAPI chat :8000.
# Gunicorn needs Linux (not installed-on-Windows-compatible); matches compose.
set -euo pipefail
cd "$(dirname "$0")"

echo "== waiting briefly for graphdb / weaviate (non-fatal) =="
for url in "${GRAPHDB_URL:-http://graphdb:7200}/rest/repositories" \
           "http://${WEAVIATE_HOST:-weaviate}:${WEAVIATE_HTTP_PORT:-8080}/v1/.well-known/ready"; do
  curl -sf --max-time 3 "$url" >/dev/null && echo "   up:   $url" || echo "   down: $url (continuing; /api/health will report it)"
done

gunicorn -w 2 -b 0.0.0.0:5555 --timeout 120 graph_api:app &
GUNICORN_PID=$!
trap 'kill -TERM "$GUNICORN_PID" 2>/dev/null || true' EXIT

echo "== chat API on :8000 =="
exec uvicorn main_api:app --host 0.0.0.0 --port 8000
