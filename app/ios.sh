#!/usr/bin/env bash
# Paracosm on an iPhone: one command that builds the app and sends it to TestFlight.
#
#   bash ios.sh --check                      everything that needs no account, on any machine
#   bash ios.sh https://play.example.com     build the app for the game at that address
#   bash ios.sh                              build it again, for the same address as before
#
# What it asks of you, the first time: the app's own id at Apple (one line), and then two
# sign-ins, each put to you by the service it belongs to and never by this script: Expo's
# (which builds the app on its own machines, so no Mac is needed) and Apple's.
#
# What it needs on this machine: Node 20 or newer, and this folder. It runs on Linux,
# macOS and Windows (WSL). It needs an Apple Developer account in the seller's name, an
# Expo account (free), and the game already answering at its address (`paracosm site`).
#
# Not yet run to its end anywhere: the machine it was written on can reach neither Expo's
# build service nor Apple. `--check` is the part that has been run. If the build stops,
# what it printed last is what to paste back.
set -u

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EAS="${PARACOSM_EAS:-npx --yes eas-cli@latest}"
PLACEHOLDER="app.paracosm.game"

say()  { printf '%s\n' "$*"; }
fail() { say ""; say "Stopped: $*"; exit 1; }

usage() {
  cat <<'WORDS'
Paracosm on an iPhone: one command that builds the app and sends it to TestFlight.

  bash ios.sh --check                    check everything that needs no account
  bash ios.sh https://play.example.com   build the app for the game at that address,
                                         and send it to TestFlight
  bash ios.sh                            build again, for the same address as before
  bash ios.sh --id com.yourname.paracosm https://play.example.com
                                         say the app's own id at Apple, the first time
  bash ios.sh --no-submit ...            build, and do not send it to TestFlight
WORDS
}

# A question is put to the terminal itself, so that it works however this was started.
ask() {
  local answer=""
  if [ -r /dev/tty ]; then
    printf '%s' "$1" > /dev/tty
    IFS= read -r answer < /dev/tty || answer=""
  else
    printf '%s' "$1"
    IFS= read -r answer || answer=""
  fi
  printf '%s' "$answer"
}

# One value out of, or into, one of the app's two settings files.
setting() {  # setting <file> <dotted.path>
  node -e '
    const [file, path] = process.argv.slice(1);
    let at = JSON.parse(require("fs").readFileSync(file, "utf8"));
    for (const key of path.split(".")) at = at == null ? undefined : at[key];
    process.stdout.write(at == null ? "" : String(at));
  ' "$1" "$2"
}
set_setting() {  # set_setting <file> <dotted.path> <value>
  node -e '
    const fs = require("fs");
    const [file, path, value] = process.argv.slice(1);
    const whole = JSON.parse(fs.readFileSync(file, "utf8"));
    const keys = path.split(".");
    let at = whole;
    for (const key of keys.slice(0, -1)) at = at[key] = at[key] ?? {};
    at[keys[keys.length - 1]] = value;
    fs.writeFileSync(file, JSON.stringify(whole, null, 2) + "\n");
  ' "$1" "$2" "$3"
}

check() {
  command -v node > /dev/null 2>&1 || fail "Node is not on this machine. Get version 20 or newer from nodejs.org (or your system's own packages), then run this again."
  local major
  major="$(node -p 'process.versions.node.split(".")[0]')"
  [ "$major" -ge 20 ] 2>/dev/null || fail "This machine has Node $(node -v). The build needs version 20 or newer."
  say "Node $(node -v)."
  cd "$here" || fail "the app's folder could not be opened"
  if [ ! -d node_modules ]; then
    say "Fetching the app's packages (once, a few minutes)."
    npm ci > /dev/null 2>&1 || npm install > /dev/null 2>&1 || fail "the app's packages could not be fetched. Run: npm install"
  fi
  say "Checking the app's code."
  npx tsc --noEmit || fail "the app's code does not compile. Nothing was built."
  if ! npx jest > "${TMPDIR:-/tmp}/paracosm-ios-tests.txt" 2>&1; then
    tail -30 "${TMPDIR:-/tmp}/paracosm-ios-tests.txt"
    fail "the app's own tests do not pass. Nothing was built."
  fi
  grep -E '^Tests:' "${TMPDIR:-/tmp}/paracosm-ios-tests.txt" || true
  rm -f "${TMPDIR:-/tmp}/paracosm-ios-tests.txt"
  say ""
  node scripts/ios-check.mjs || exit 1
}

main() {
  local only_check=0 submit=1 address="" id=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --check)      only_check=1 ;;
      --no-submit)  submit=0 ;;
      --id)         shift; id="${1:-}" ;;
      -h|--help)    usage; exit 0 ;;
      https://*)    address="${1%/}" ;;
      http://*)     fail "the game's address must begin https://. A phone will not talk to anything else." ;;
      *)            say "I do not know what to do with: $1"; say ""; usage; exit 2 ;;
    esac
    shift
  done

  check
  if [ "$only_check" -eq 1 ]; then
    say ""
    say "That is everything that can be checked without an account. To build:"
    say "  bash ios.sh https://the.address.of.your.game"
    exit 0
  fi

  # -- where the game is ------------------------------------------------------------------------
  [ -n "$address" ] || address="$(setting eas.json build.production.env.EXPO_PUBLIC_API_URL)"
  [ -n "$address" ] || fail "say where the game is:  bash ios.sh https://the.address.of.your.game"
  say ""
  say "Asking the game at $address whether it is there."
  # PARACOSM_IOS_UNCHECKED is for trying this script against a stand-in, never for a real build.
  if [ -z "${PARACOSM_IOS_UNCHECKED:-}" ] && ! node -e '
      fetch(process.argv[1] + "/v1/health", { signal: AbortSignal.timeout(20000) })
        .then((answer) => answer.json())
        .then((said) => process.exit(said && said.ok === true ? 0 : 1))
        .catch(() => process.exit(1));
    ' "$address"; then
    fail "nothing answered as the game at $address/v1/health. An app built for an address with no game behind it opens to an error. Put the game there first:  paracosm site ${address#https://}"
  fi
  set_setting eas.json build.production.env.EXPO_PUBLIC_API_URL "$address"

  # -- the app's own id at Apple ------------------------------------------------------------------
  [ -n "$id" ] || id="$(setting app.json expo.ios.bundleIdentifier)"
  if [ "$id" = "$PLACEHOLDER" ] || [ -z "$id" ]; then
    say ""
    say "The app needs an id of its own at Apple. It is yours for good, nobody sees it, and it"
    say "looks like a web address backwards: com.yourname.paracosm"
    id="$(ask "The app's id: ")"
  fi
  printf '%s' "$id" | grep -Eq '^[A-Za-z][A-Za-z0-9-]*(\.[A-Za-z0-9-]+)+$' \
    || fail "\"$id\" is not an id Apple takes. Letters, digits and hyphens, with at least one dot: com.yourname.paracosm"
  [ "$id" != "$PLACEHOLDER" ] || fail "$PLACEHOLDER is the placeholder the code ships with. Choose one that is yours."
  set_setting app.json expo.ios.bundleIdentifier "$id"

  # -- Expo: its own sign-in, and a project there for the app ------------------------------------------
  # A copy of the code that is not a git checkout is sent as the folder it is.
  git -C "$here" rev-parse --is-inside-work-tree > /dev/null 2>&1 || export EAS_NO_VCS=1
  say ""
  if ! $EAS whoami > /dev/null 2>&1; then
    say "Expo builds the app on its own machines. Its sign-in comes next (an account is free)."
    $EAS login || fail "Expo's sign-in did not finish. Run this again when you have an account at expo.dev."
  fi
  say "Signed in to Expo as $($EAS whoami 2>/dev/null | head -1)."
  if [ -z "$(setting app.json expo.extra.eas.projectId)" ]; then
    say "Making the app's project at Expo."
    $EAS init || fail "the project could not be made at Expo."
  fi

  # -- build, and send to TestFlight -----------------------------------------------------------------
  say ""
  say "Building. Expo will ask for your Apple sign-in itself, make the app's signing keys and"
  say "its notifications key (say yes when it offers), and build on its own machines. That takes"
  say "a quarter of an hour or so. You can close this window once it says the build is queued."
  if [ "$submit" -eq 1 ]; then
    $EAS build --platform ios --profile production --auto-submit \
      --what-to-test "Play a story to its ending, then the checklist in docs/launch/iphone/CHECKLIST.md." \
      || fail "the build did not start, or did not finish. What it printed above is what to paste back."
  else
    $EAS build --platform ios --profile production \
      || fail "the build did not start, or did not finish. What it printed above is what to paste back."
  fi

  say ""
  say "Done here. Two things on the server where the game runs, once each:"
  say "  paracosm set apple.bundle_id $id      (so that Sign in with Apple knows the app)"
  say "  paracosm purchases on                 (so that plans can be bought in it)"
  if [ "$submit" -eq 1 ]; then
    say "Apple emails you when the build is ready in TestFlight, usually within the hour."
    say "Then: docs/launch/IPHONE.md, from \"On your phone\"."
  fi
}

main "$@"
