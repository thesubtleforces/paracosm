#!/usr/bin/env bash
# The game and the app on this machine, in one command: stand-in models, no keys, nothing
# spent, and nothing kept once it stops. Ctrl-C stops both.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d)"
api_port="${API_PORT:-8787}"
web_port="${WEB_PORT:-8081}"

# A game of its own, with its doors open and the app open to any install: it is yours alone.
printf '[access]\nmode = "open"\n' > "$work/paracosm.toml"
game() {
  ( cd "$here/../engine" && PYTHONPATH=src python3 -m paracosm \
      --config "$work/paracosm.toml" --home "$work/data" "$@" )
}
game switch app_devices on > /dev/null
# `exec`, so that the process started here is the engine itself and stopping it stops it.
( cd "$here/../engine" && PYTHONPATH=src exec python3 -m paracosm \
    --config "$work/paracosm.toml" --home "$work/data" api --fake-llm --port "$api_port" \
    --origin "http://localhost:$web_port" --origin "http://127.0.0.1:$web_port" \
    > "$work/api.log" 2>&1 ) &
api_pid=$!
trap 'kill "$api_pid" 2>/dev/null || true; wait "$api_pid" 2>/dev/null || true; rm -rf "$work"' EXIT
for _ in $(seq 1 60); do
  if ! kill -0 "$api_pid" 2>/dev/null; then
    echo "the game did not start:" >&2; cat "$work/api.log" >&2; exit 1
  fi
  curl -fs "http://127.0.0.1:$api_port/v1/health" > /dev/null 2>&1 && break
  sleep 0.5
done

echo "The game is running on stand-in models. Opening the app at http://localhost:$web_port"
cd "$here"
EXPO_PUBLIC_API_URL="http://127.0.0.1:$api_port" EXPO_NO_TELEMETRY=1 \
  npx expo start --web --port "$web_port"
