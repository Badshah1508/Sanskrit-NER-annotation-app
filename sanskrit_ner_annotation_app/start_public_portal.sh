#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
CLOUDFLARED_BIN="$ROOT_DIR/bin/cloudflared"

if [ ! -f "$FRONTEND_DIR/dist/index.html" ]; then
  echo "Building frontend..."
  (cd "$FRONTEND_DIR" && npm run build)
fi

if [ ! -x "$CLOUDFLARED_BIN" ]; then
  echo "Error: cloudflared binary not found at $CLOUDFLARED_BIN"
  exit 1
fi

cleanup() {
  echo ""
  echo "Shutting down portal..."
  if [ -n "${UVICORN_PID:-}" ] && kill -0 "$UVICORN_PID" 2>/dev/null; then
    kill "$UVICORN_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "Starting FastAPI + SQLite portal on http://127.0.0.1:8000 ..."
(
  cd "$BACKEND_DIR"
  exec "$BACKEND_DIR/.venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8000
) &
UVICORN_PID=$!

for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

echo "Starting Cloudflare Quick Tunnel..."
echo "Share the https://*.trycloudflare.com URL printed below with your scholars."
echo "Press Ctrl+C to stop both the server and the tunnel."
echo ""
"$CLOUDFLARED_BIN" tunnel --protocol http2 --url http://127.0.0.1:8000
