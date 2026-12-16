#!/usr/bin/env bash
# Make the web build that the engine serves: plain files in ../site, committed with the
# code, so that a server running the game never needs Node.
#
#   scripts/site.sh            build it into ../site
#   scripts/site.sh --check    build it somewhere else, and say whether ../site is up to date
#   scripts/site.sh <folder>   build it into a folder of your choosing
#
# The engine serves these pages from the API's own address, so the build calls the API at
# no address at all ("/v1/..."): one way in from outside, and nothing to allow.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
kept="$(cd "$here/.." && pwd)/site"
check=0
out="$kept"
case "${1:-}" in
  --check) check=1; out="$(mktemp -d)/site" ;;
  "") ;;
  *) out="$1" ;;
esac

cd "$here"
node scripts/legal.mjs > /dev/null
log="$(mktemp)"
rm -rf "$out"
# EXPO_USE_METRO_REQUIRE names each module by its path. Left to itself the bundler numbers
# modules in the order it happens to reach them, which is not the same on every run: the
# same source would then build into different files, and --check could not be trusted.
if ! EXPO_PUBLIC_API_URL="" EXPO_USE_METRO_REQUIRE=1 EXPO_NO_TELEMETRY=1 CI=1 \
    npx expo export --platform web --output-dir "$out" > "$log" 2>&1; then
  tail -30 "$log" >&2
  exit 1
fi
rm -f "$log"
# Expo's own list of every route: a developer's page, and nothing a visitor needs.
rm -f "$out/_sitemap.html"
# The store's own code is for the iPhone build alone (src/lib/purchases.native.ts). If any
# of it is in these pages, something imported it from the wrong place.
if grep -rlE "RNPurchases|react-native-purchases|purchaseStoreProduct" "$out" > /dev/null 2>&1; then
  echo "The web build contains the store's purchase code. It must not: see src/lib/purchases.ts." >&2
  exit 1
fi

# The same goes for the phone's notification code (src/lib/push.native.ts): a browser is
# told nothing by this app.
if grep -rlE "getExpoPushTokenAsync|ExpoPushTokenManager" "$out" > /dev/null 2>&1; then
  echo "The web build contains the phone's notification code. It must not: see src/lib/push.ts." >&2
  exit 1
fi

# The video vendors' code is for the one page that shows a scene (src/lib/projector.web.ts
# and src/lib/oyster.web.ts). The bundler gives it files of its own, which only that page
# asks for: the page's own, the first vendor's, and the live-video code a world is shown
# with ("lib-..."). If any of it is in a file the other pages load, something imported it
# from the wrong place, and every visitor would download megabytes they never use.
scene_files='/_expo/static/js/web/(walk|reactor_wasm|hls|mp4box|lib-[A-Z0-9]+)-[0-9a-f]+\.js$'
vendors="@reactor-team|reactor_wasm|@reactor-models|HappyOysterEngine|AliRtcEngine"
if grep -rlE "$vendors" "$out" | grep -vE "$scene_files" | grep -q .; then
  echo "The video vendors' code is in pages that are not a scene's. It must not be: see src/lib/projector.ts and src/lib/oyster.ts." >&2
  grep -rlE "$vendors" "$out" | grep -vE "$scene_files" | head -5 >&2 || true
  exit 1
fi
if [ ! -f "$out/walk.html" ] || ! grep -rlE "@reactor-team" "$out/_expo/static/js/web" | grep -qE "$scene_files" \
    || ! grep -rlE "HappyOysterEngine" "$out/_expo/static/js/web" | grep -qE "$scene_files"; then
  echo "The scene's page (walk.html) or the code that shows a scene is missing from the web build." >&2
  exit 1
fi
# Which kinds of scene these pages can show, for the engine to read: it offers nobody a
# kind of scene its own pages cannot play. The list is the page's own (src/lib/walk.ts).
kinds="$(sed -n "s/^export const CAN = \[\(.*\)\] as const;.*/\1/p" "$here/src/lib/walk.ts" | tr "'" '"')"
if [ -z "$kinds" ]; then
  echo "src/lib/walk.ts no longer says which kinds of scene the page can show (CAN)." >&2
  exit 1
fi
printf '{"walk": [%s]}\n' "$kinds" > "$out/can.json"

if [ "$check" = 1 ]; then
  # A game is installed from what is committed, not from this folder. A page that an
  # ignore rule keeps out of the repository is here, so the comparison below passes, and
  # is missing from every installed game. That happened: a rule for package folders also
  # matched a folder of pictures inside the built site.
  hidden="$(git -C "$kept/.." ls-files --others --ignored --exclude-standard -- site 2>/dev/null | head -5 || true)"
  if [ -n "$hidden" ]; then
    echo "These files in site/ are kept out of the repository by an ignore rule, so an" >&2
    echo "installed game would not have them:" >&2
    echo "$hidden" >&2
    rm -rf "$(dirname "$out")"
    exit 1
  fi
  if diff -r "$out" "$kept" > /dev/null 2>&1; then
    echo "site/ is up to date with the app."
    rm -rf "$(dirname "$out")"
    exit 0
  fi
  echo "site/ is not what the app builds now. Run scripts/site.sh and commit site/." >&2
  diff -rq "$out" "$kept" 2>&1 | head -10 >&2 || true
  rm -rf "$(dirname "$out")"
  exit 1
fi
echo "built $(find "$out" -type f | wc -l | tr -d ' ') files into $out ($(du -sh "$out" | cut -f1))"
