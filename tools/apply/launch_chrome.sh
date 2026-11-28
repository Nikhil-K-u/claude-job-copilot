#!/bin/bash
# =============================================================================
# Launch Chrome with the Page Digest Bridge extension + remote debugging.
#
# Idempotent: if Chrome is already listening on 127.0.0.1:9222, this does
# nothing and exits 0. Otherwise it starts a fresh Chrome instance with:
#   --remote-debugging-port=9222   (CDP endpoint for the apply agent)
#   --load-extension=.../extension   (page_digest bridge: __digest, __act, __autofill)
#   --user-data-dir=.../.chrome-profile  (isolated profile, keeps cookies/session)
#
# Usage:
#   tools/apply/launch_chrome.sh        # start (blocks, runs in foreground)
#   tools/apply/launch_chrome.sh --bg   # start detached, return immediately
# =============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXT="$ROOT/tools/page_digest/extension"
PROFILE="$ROOT/.chrome-profile"
PORT=9222
HOST="127.0.0.1"

mkdir -p "$PROFILE"

# If Chrome already has a debugging endpoint, reuse it.
if curl -sf "http://$HOST:$PORT/json/version" >/dev/null 2>&1; then
  echo "[chrome] already running on $HOST:$PORT (pid $(curl -sf "http://$HOST:$PORT/json/version" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("browser","?"))' 2>/dev/null || echo ?))"
  exit 0
fi

# Kill any stale chrome with our profile dir (avoid "profile in use" errors).
pkill -f "Google Chrome.*--remote-debugging-port=$PORT" 2>/dev/null || true
sleep 1

CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
if [ ! -x "$CHROME" ]; then
  echo "[chrome] ERROR: $CHROME not found" >&2
  exit 1
fi

if [ "${1:-}" = "--bg" ]; then
  nohup "$CHROME" \
    --remote-debugging-port="$PORT" \
    --remote-debugging-host="$HOST" \
    --user-data-dir="$PROFILE" \
    --load-extension="$EXT" \
    --no-first-run \
    --no-default-browser-check \
    --disable-features=Translate \
    >"$ROOT/tools/apply/chrome.log" 2>&1 &
  echo "[chrome] started detached (pid $!), debugging on $HOST:$PORT"
  echo "[chrome] log: $ROOT/tools/apply/chrome.log"
else
  exec "$CHROME" \
    --remote-debugging-port="$PORT" \
    --remote-debugging-host="$HOST" \
    --user-data-dir="$PROFILE" \
    --load-extension="$EXT" \
    --no-first-run \
    --no-default-browser-check \
    --disable-features=Translate
fi
