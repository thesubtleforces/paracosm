#!/usr/bin/env bash
# The App Store's pictures, made from the app itself with one real story.
#
#   GAME_HOME=/path/to/a/game's/data scripts/store-shots.sh
#
# It starts a game of its own on the REAL models and the real picture service, serving the
# pages committed in ../site, plays one story to its ending in a browser at an iPhone's
# size, and writes eight pictures at each of Apple's two sizes into
# ../docs/launch/iphone/screenshots. It stops only what it started.
#
# It needs what a real story needs: OPENROUTER_API_KEY and FAL_KEY in the environment, and
# a data folder whose starter worlds have their hidden plans (`paracosm worlds build`) and
# the faces of their people (`paracosm worlds art --people`).
# One story with its pictures costs about 45 cents (measured twice on 16 December 2026).
# It is booked to the budget line named in SHOTS_LINE (the seed's "starter_content" unless
# you say otherwise).
#
#   SHOTS_UNTIL=story   take only the first three (the shelf, who to play, the story
#                       opening). They ask nothing of any model, so they cost nothing.
#
#   SHOTS_DRY=1 SHOTS_DIR=/somewhere/else scripts/store-shots.sh
#                       try the script itself, on stand-in models and stand-in pictures,
#                       in a game of its own that is thrown away. Nothing is spent. Its
#                       pictures are not the store's: it will not write them into the kit.
#
#   SHOTS_PAGES=/a/build    serve another build of the pages than the one committed in ../site.
#
# The story is the mildest of the starter worlds, because Apple asks that the pictures on
# a store page suit every age even when the app does not.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
port="${API_PORT:-8793}"
work="$(mktemp -d)"
stand_in=()
if [ "${SHOTS_DRY:-}" = "1" ]; then
  [ -n "${SHOTS_DIR:-}" ] || { echo "a dry run's pictures are not the store's: say where to put them, SHOTS_DIR=..." >&2; exit 1; }
  home="$work/data"
  out="$SHOTS_DIR"
  # A scene's picture comes three seconds after it is asked for, as a real one comes late.
  stand_in=(--fake-llm --stand-in-pictures 3)
else
  home="${GAME_HOME:?say which game: GAME_HOME=/path/to/its/data}"
  out="${SHOTS_DIR:-$here/../docs/launch/iphone/screenshots}"
  [ -f "$home/main.db" ] || { echo "$home is not a game's data folder" >&2; exit 1; }
  [ -n "${OPENROUTER_API_KEY:-}" ] || { echo "OPENROUTER_API_KEY is not set: a real story needs it" >&2; exit 1; }
fi

# The doors are closed and the browser comes in by invitation, as a tester does. Someone
# let in while the doors are closed plays on the pilot's plan, which has pictures.
printf '[access]\nmode = "allowlist"\n[api]\nsite = "http://127.0.0.1:%s"\n[spend]\nline = "%s"\n' \
  "$port" "${SHOTS_LINE:-starter_content}" > "$work/paracosm.toml"
( cd "$here/../engine" && PYTHONPATH=src exec python3 -m paracosm \
    --config "$work/paracosm.toml" --home "$home" api ${stand_in[@]+"${stand_in[@]}"} --port "$port" \
    --pages "${SHOTS_PAGES:-$here/../site}" > "$work/api.log" 2>&1 ) &
api_pid=$!
trap 'kill "$api_pid" 2>/dev/null || true; wait "$api_pid" 2>/dev/null || true; rm -rf "$work"' EXIT
for _ in $(seq 1 60); do
  if ! kill -0 "$api_pid" 2>/dev/null; then
    echo "the game did not start:" >&2; cat "$work/api.log" >&2; exit 1
  fi
  curl -fs "http://127.0.0.1:$port/v1/health" > /dev/null 2>&1 && break
  sleep 0.5
done

cd "$here"
mkdir -p "$out"
SITE_URL="http://127.0.0.1:$port" SHOTS_DIR="$out" ENGINE_DIR="$here/../engine" \
  GAME_CONFIG="$work/paracosm.toml" GAME_HOME="$home" SHOTS_DRY="${SHOTS_DRY:-}" node tests/store-shots.mjs
echo "written to $out"
