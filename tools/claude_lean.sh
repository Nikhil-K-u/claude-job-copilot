#!/usr/bin/env bash
# Launch Claude Code through the Headroom compression proxy (RTK's Bash hook is global
# and works with or without this). Usage: tools/claude_lean.sh [claude args...]
#   tools/claude_lean.sh --stop     stop the shared background proxy
# The proxy is left running between sessions: its first request after start costs ~20s
# (compression model load); warm requests add no noticeable latency.
# Plain `claude` still works untouched; nothing is written to Claude settings.
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"
# Headroom's anonymous beacon is ON by default upstream; keep everything local.
export HEADROOM_BEACON=off HEADROOM_TELEMETRY=off DO_NOT_TRACK=1 HEADROOM_UPDATE_CHECK=off

PORT="${HEADROOM_PORT:-8787}"
LOG="$HOME/.headroom/proxy.log"
mkdir -p "$HOME/.headroom"

# Never lossy-compress tool results the apply workflow depends on field-for-field.
PROTECT="mcp__claude-in-chrome__javascript_tool,mcp__claude-in-chrome__form_input,mcp__claude-in-chrome__find,mcp__claude-in-chrome__file_upload,mcp__claude-in-chrome__browser_batch,mcp__claude-in-chrome__read_page"

if [ "${1:-}" = "--stop" ]; then
  pkill -f "headroom.* proxy --port $PORT" && echo "headroom proxy stopped" || echo "no proxy running"
  exit 0
fi

if ! command -v headroom >/dev/null 2>&1; then
  echo "headroom not installed; launching plain claude" >&2
  exec claude "$@"
fi

if ! curl -sf "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
  echo "starting headroom proxy (first request warms the model, ~20s)..." >&2
  nohup headroom proxy --port "$PORT" --no-rate-limit --protect-tool-results "$PROTECT" >>"$LOG" 2>&1 &
  STARTED=$!
  disown
  for _ in $(seq 1 60); do
    curl -sf "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && break
    sleep 0.5
  done
  if ! curl -sf "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
    echo "headroom proxy failed to start (see $LOG); launching plain claude" >&2
    kill "$STARTED" 2>/dev/null || true
    exec claude "$@"
  fi
fi

exec env ANTHROPIC_BASE_URL="http://127.0.0.1:$PORT" claude "$@"
