#!/usr/bin/env bash
# Play the web build end to end in a real browser, against the real engine on stand-in
# models, with the engine serving the pages itself as it does on a server. Scenes to step
# into are started at a stand-in for the video vendor, and a scene's picture comes from a
# stand-in for the picture vendor, three seconds after it is asked for. Starts what it
# needs, and stops only what it started.
#
#   scripts/e2e.sh             build the pages afresh, then test them
#   SKIP_EXPORT=1 scripts/e2e.sh   test the pages that are committed in ../site
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d)"
port="${API_PORT:-8791}"
token="123456:test-token-for-the-mini-app"

pages="$(cd "$here/.." && pwd)/site"
if [ "${SKIP_EXPORT:-}" != "1" ]; then
  pages="$work/site"
  bash "$here/scripts/site.sh" "$pages"
fi

# The game is told where its pages are, as an installed one is: it reads from them which
# kinds of scene they can show, and offers nobody a kind they cannot. The maker's own
# commands, run by the test beside the game, read the same settings.
# A scene at a decision is held by the model's own pause here, and not by its words alone
# as the game ships: that is the way with more of the page in it (the pause asked for, the
# last picture kept on the screen, the scene let go on at the tap), and only a browser
# shows a kept picture. The other way is held by the screens' own tests.
printf '[access]\nmode = "open"\n[api]\nsite = "http://127.0.0.1:%s"\npages = "%s"\n[scenes]\nhold = "pause"\n' \
  "$port" "$pages" > "$work/paracosm.toml"
# The face of one of the two people in the demonstration story's plan, as an update leaves
# it on a machine with a picture key: beside the plan, named from what it was drawn from.
# The other has none, so that both are seen: a face, and the arch that stands in for one.
# The story's map is left beside them the same way, named from the places it was drawn from.
( cd "$here/../engine" && PYTHONPATH=src python3 - "$work/data" <<'PY'
import shutil
import sys
from pathlib import Path

from paracosm.game.demo import DEMO_ID, demo_spine, demo_world
from paracosm.media import faces, maps
from paracosm.paths import WORLDS_DIR

spines = Path(sys.argv[1]) / "worlds"
keeper = demo_spine().people[0]
kept = faces.folder(spines, DEMO_ID) / faces.face_name(demo_world().style, keeper.look)
kept.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(WORLDS_DIR / "silent-bell" / "hero-1.jpg", kept)  # any drawn face will do
charted = maps.folder(spines, DEMO_ID) / maps.map_name(demo_world().style, demo_spine().places)
charted.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(WORLDS_DIR / "silent-bell" / "opening.jpg", charted)  # and any picture, for a map
PY
)
# `exec`, so that the process started here is the engine itself and stopping it stops it.
( cd "$here/../engine" && PYTHONPATH=src PARACOSM_BOT_TOKEN="$token" exec python3 -m paracosm \
    --config "$work/paracosm.toml" --home "$work/data" api --fake-llm --stand-in-video \
    --stand-in-pictures 3 \
    --port "$port" --pages "$pages" --bot paracosm_test_bot > "$work/api.log" 2>&1 ) &
api_pid=$!
trap 'kill "$api_pid" 2>/dev/null || true; wait "$api_pid" 2>/dev/null || true; rm -rf "$work"' EXIT
for _ in $(seq 1 60); do
  if ! kill -0 "$api_pid" 2>/dev/null; then
    echo "the engine did not start:" >&2; cat "$work/api.log" >&2; exit 1
  fi
  curl -fs "http://127.0.0.1:$port/v1/health" > /dev/null 2>&1 && break
  sleep 0.5
done

cd "$here"
SITE_URL="http://127.0.0.1:$port" BOT_TOKEN="$token" SHOTS_DIR="${SHOTS_DIR:-}" \
  ENGINE_DIR="$here/../engine" GAME_CONFIG="$work/paracosm.toml" GAME_HOME="$work/data" \
  node tests/e2e.mjs
