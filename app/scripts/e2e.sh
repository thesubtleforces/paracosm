#!/usr/bin/env bash
# Play the web build end to end in a real browser, against the real engine on stand-in
# models. Starts what it needs, and stops only what it started.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d)"
api_port="${API_PORT:-8791}"
site_port="${SITE_PORT:-8090}"
token="123456:test-token-for-the-mini-app"

printf '[access]\nmode = "open"\n[api]\nsite = "http://127.0.0.1:%s"\n' "$site_port" > "$work/paracosm.toml"
# `exec`, so that the process started here is the engine itself and stopping it stops it.
( cd "$here/../engine" && PYTHONPATH=src PARACOSM_BOT_TOKEN="$token" exec python3 -m paracosm \
    --config "$work/paracosm.toml" --home "$work/data" api --fake-llm --port "$api_port" \
    --origin "http://127.0.0.1:$site_port" --bot paracosm_test_bot > "$work/api.log" 2>&1 ) &
api_pid=$!
trap 'kill "$api_pid" 2>/dev/null || true; wait "$api_pid" 2>/dev/null || true; rm -rf "$work"' EXIT
for _ in $(seq 1 60); do
  if ! kill -0 "$api_pid" 2>/dev/null; then
    echo "the engine did not start:" >&2; cat "$work/api.log" >&2; exit 1
  fi
  curl -fs "http://127.0.0.1:$api_port/v1/health" > /dev/null 2>&1 && break
  sleep 0.5
done

cd "$here"
if [ "${SKIP_EXPORT:-}" != "1" ]; then
  node scripts/legal.mjs
  EXPO_PUBLIC_API_URL="http://127.0.0.1:$api_port" EXPO_NO_TELEMETRY=1 CI=1 \
    npx expo export --platform web > "$work/export.log" 2>&1 || { tail -30 "$work/export.log"; exit 1; }
fi
SITE_DIR="$here/dist" SITE_PORT="$site_port" BOT_TOKEN="$token" SHOTS_DIR="${SHOTS_DIR:-}" \
  ENGINE_DIR="$here/../engine" GAME_CONFIG="$work/paracosm.toml" GAME_HOME="$work/data" \
  node tests/e2e.mjs
