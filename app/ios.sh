#!/usr/bin/env bash
# Paracosm on an iPhone: one command that builds the app and sends it to TestFlight.
#
#   curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/app/ios.sh | bash -s -- https://play.example.com
#
# with the address of your own game in place of play.example.com. From a copy of the
# code it is `bash app/ios.sh https://play.example.com`. Other ways to run it:
#
#   ... --check          everything that needs no account, and nothing built
#   ... (no address)     build again, for the same game as last time
#   ... --no-age-signal  build without asking the phone its holder's age (see below)
#
# What it asks of you, the first time: the app's own id at Apple (one line), and then two
# sign-ins, each put to you by the service it belongs to and never by this script: Expo's
# (which builds the app on its own machines, so no Mac is needed) and Apple's.
#
# What it brings itself: the app's code, if it was not started from a copy of it, and
# Node, if this machine has none or an old one. Both go in a folder of its own under
# your home (~/.cache/paracosm) and nothing is installed on the system. What it remembers
# between runs is three lines in ~/.config/paracosm/ios.json: the app's id, the game's
# address and the project at Expo. No key or password is ever written anywhere by it.
#
# What leaves this machine: the app's own folder, as it is in the repository (about two
# megabytes: its code, its pictures and its settings), goes to Expo to be built. Nothing
# beside that folder is sent, and nothing of the game's: no story, no player, no key.
#
# What you need: an Apple Developer account in the seller's name, an Expo account (free),
# and the game already answering at its address (`paracosm site`). Linux, a Raspberry Pi,
# macOS, or Windows with WSL.
#
# Not yet run to its end anywhere: the machine it was written on can reach neither Expo's
# build service nor Apple. `--check` is the part that has been run, with the fetching of
# the code and of Node. If the build stops, what it printed last is what to paste back.
#
# One thing in particular may stop the first build. The app asks the phone its holder's
# age where the law has apps ask, and Apple lets an app do that only if its id at Apple
# has "Declared Age Range" ticked. The build tool ticks Sign in with Apple and
# notifications by itself; its own list of what it can tick (read on 13 Dec 2026) does not
# hold this one. If the build's log says the provisioning profile "doesn't include the
# com.apple.developer.declared-age-range entitlement", that is this, and there are two
# ways on: tick it yourself at developer.apple.com (Identifiers, your app, Declared Age
# Range, Save) and run this again; or run this with --no-age-signal, which builds an app
# that asks nobody's age, and is remembered until you run it with --age-signal.
set -u

REPO="${PARACOSM_REPO:-thesubtleforces/paracosm}"
BRANCH="${PARACOSM_BRANCH:-claude/practical-euler-fhbdi8}"
ARCHIVE="${PARACOSM_ARCHIVE:-https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz}"
NODE_FROM="${PARACOSM_NODE_FROM:-https://nodejs.org/dist/latest-v22.x}"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/paracosm"
KEPT="${XDG_CONFIG_HOME:-$HOME/.config}/paracosm/ios.json"
EAS="${PARACOSM_EAS:-npx --yes eas-cli@latest}"
PLACEHOLDER="app.paracosm.game"
here=""

say()  { printf '%s\n' "$*"; }
fail() { say ""; say "Stopped: $*"; exit 1; }

usage() {
  cat <<'WORDS'
Paracosm on an iPhone: one command that builds the app and sends it to TestFlight.

  bash ios.sh https://play.example.com   build the app for the game at that address,
                                         and send it to TestFlight
  bash ios.sh                            build again, for the same game as last time
  bash ios.sh --check                    check everything that needs no account
  bash ios.sh --id com.yourname.paracosm https://play.example.com
                                         say the app's own id at Apple, the first time
  bash ios.sh --no-submit ...            build, and do not send it to TestFlight
  bash ios.sh --no-age-signal ...        build an app that does not ask the phone its
                                         holder's age (--age-signal turns it back on)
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

# -- Node: the machine's own if it will do, or a copy of this script's own ---------------------

node_will_do() {
  command -v node > /dev/null 2>&1 \
    && [ "$(node -p 'Number(process.versions.node.split(".")[0]) >= 20 ? 1 : 0' 2>/dev/null)" = 1 ]
}

sum_of() {
  if command -v sha256sum > /dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

find_node() {
  if node_will_do; then return; fi
  local kind sums line file want folder
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64)               kind="linux-x64" ;;
    Linux-aarch64|Linux-arm64)  kind="linux-arm64" ;;
    Linux-armv7l)               kind="linux-armv7l" ;;
    Darwin-arm64)               kind="darwin-arm64" ;;
    Darwin-x86_64)              kind="darwin-x64" ;;
    *) fail "this machine ($(uname -s) $(uname -m)) needs Node 20 or newer, and I do not know which copy of it to fetch. Get it from nodejs.org, then run this again." ;;
  esac
  command -v curl > /dev/null 2>&1 || fail "curl is not on this machine, and it is needed to fetch Node."
  sums="$(curl -fsSL "$NODE_FROM/SHASUMS256.txt")" || fail "nodejs.org could not be reached to fetch Node."
  line="$(printf '%s\n' "$sums" | grep -E " node-v[0-9.]+-$kind\.tar\.gz\$" | head -1)"
  file="${line##* }"; want="${line%% *}"
  [ -n "$file" ] && [ -n "$want" ] || fail "nodejs.org has no copy of Node for this machine ($kind)."
  folder="$CACHE/node/${file%.tar.gz}"
  if [ ! -x "$folder/bin/node" ]; then
    say "This machine has no Node, or an old one. Fetching ${file%.tar.gz} from nodejs.org for"
    say "this script's own use. Nothing is installed on the system."
    mkdir -p "$CACHE/node" || fail "$CACHE could not be made."
    curl -fsSL "$NODE_FROM/$file" -o "$CACHE/node/$file" || fail "Node could not be fetched."
    [ "$(sum_of "$CACHE/node/$file")" = "$want" ] \
      || { rm -f "$CACHE/node/$file"; fail "what was fetched is not what nodejs.org says it should be. Nothing was unpacked."; }
    tar -xzf "$CACHE/node/$file" -C "$CACHE/node" || fail "Node could not be unpacked."
    rm -f "$CACHE/node/$file"
  fi
  PATH="$folder/bin:$PATH"; export PATH
  node_will_do || fail "the copy of Node that was fetched does not run on this machine."
}

# -- the app's code: beside this script, or fetched ---------------------------------------------

find_app() {
  local beside="" top
  case "${BASH_SOURCE[0]:-}" in
    */*|ios.sh) [ -f "${BASH_SOURCE[0]}" ] && beside="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)" ;;
  esac
  if [ -n "$beside" ] && [ -f "$beside/package.json" ] && [ -f "$beside/app.json" ]; then
    here="$beside"
    return
  fi
  command -v curl > /dev/null 2>&1 || fail "curl is not on this machine, and it is needed to fetch the app's code."
  say "Fetching the app's code."
  mkdir -p "$CACHE" || fail "$CACHE could not be made."
  rm -rf "$CACHE/fetch" && mkdir "$CACHE/fetch" || fail "$CACHE could not be written to."
  curl -fsSL "$ARCHIVE" | tar -xz -C "$CACHE/fetch" || fail "the code could not be fetched from $ARCHIVE"
  top="$(ls "$CACHE/fetch" | head -1)"
  [ -f "$CACHE/fetch/$top/app/package.json" ] || fail "what was fetched is not the game's code."
  # The app's packages take minutes to fetch. Those already here are kept if they still fit.
  if [ -d "$CACHE/tree/app/node_modules" ] \
     && cmp -s "$CACHE/tree/app/package-lock.json" "$CACHE/fetch/$top/app/package-lock.json"; then
    mv "$CACHE/tree/app/node_modules" "$CACHE/fetch/$top/app/node_modules"
  fi
  rm -rf "$CACHE/tree" && mv "$CACHE/fetch/$top" "$CACHE/tree" && rm -rf "$CACHE/fetch" \
    || fail "the fetched code could not be put in place."
  here="$CACHE/tree/app"
}

# -- one value out of, or into, a settings file ---------------------------------------------------

setting() {  # setting <file> <dotted.path>
  [ -f "$1" ] || return 0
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
    const whole = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, "utf8")) : {};
    const keys = path.split(".");
    let at = whole;
    for (const key of keys.slice(0, -1)) at = at[key] = at[key] ?? {};
    at[keys[keys.length - 1]] = value;
    fs.mkdirSync(require("path").dirname(file), { recursive: true });
    fs.writeFileSync(file, JSON.stringify(whole, null, 2) + "\n");
  ' "$1" "$2" "$3"
}

# Whether the build may ask the phone its holder's age. The file is written only if this
# changes it, so that checking a copy of the code leaves the copy as it was.
age_signal() {  # age_signal on|off
  node -e '
    const fs = require("fs");
    const [file, want] = process.argv.slice(1);
    const whole = JSON.parse(fs.readFileSync(file, "utf8"));
    const ios = (whole.expo.ios = whole.expo.ios ?? {});
    const rights = (ios.entitlements = ios.entitlements ?? {});
    const key = "com.apple.developer.declared-age-range";
    const had = rights[key] === true;
    if (want === "on") rights[key] = true;
    else delete rights[key];
    if (had !== (want === "on")) fs.writeFileSync(file, JSON.stringify(whole, null, 2) + "\n");
  ' "$here/app.json" "$1"
}

check() {
  say "Node $(node -v)."
  cd "$here" || fail "the app's folder could not be opened"
  if [ ! -d node_modules ]; then
    say "Fetching the app's packages (once, a few minutes)."
    npm ci > /dev/null 2>&1 || npm install > /dev/null 2>&1 || fail "the app's packages could not be fetched."
  fi
  say "Checking the app's code."
  npx tsc --noEmit || fail "the app's code does not compile. Nothing was built."
  local out="${TMPDIR:-/tmp}/paracosm-ios-tests.$$"
  if ! npx jest > "$out" 2>&1; then
    tail -30 "$out"; rm -f "$out"
    fail "the app's own tests do not pass. Nothing was built."
  fi
  grep -E '^Tests:' "$out" || true
  rm -f "$out"
  say ""
  if [ "$age" = off ]; then
    PARACOSM_NO_AGE_SIGNAL=1 node scripts/ios-check.mjs || exit 1
  else
    node scripts/ios-check.mjs || exit 1
  fi
}

age=""  # on, off, or not said: whether the build may ask the phone its holder's age

main() {
  local only_check=0 submit=1 address="" id="" project="" owner="" said_age=""
  local given=("$@")
  while [ $# -gt 0 ]; do
    case "$1" in
      --check)      only_check=1 ;;
      --no-submit)  submit=0 ;;
      --no-age-signal) said_age=off ;;
      --age-signal)    said_age=on ;;
      --id)         shift; id="${1:-}" ;;
      -h|--help)    usage; exit 0 ;;
      https://*)    address="${1%/}" ;;
      http://*)     fail "the game's address must begin https://. A phone will not talk to anything else." ;;
      *)            say "I do not know what to do with: $1"; say ""; usage; exit 2 ;;
    esac
    shift
  done

  find_node
  find_app
  here="$(cd "$here" && pwd -P)" || fail "the app's folder could not be opened"
  # Piped in from the network, this script arrived on standard input, and the sign-ins
  # that follow read from there. Run from the copy that was fetched, they get the terminal.
  if [ "$only_check" -eq 0 ] && [ ! -t 0 ] && [ -z "${PARACOSM_IOS_AGAIN:-}" ]; then
    ( : < /dev/tty ) 2> /dev/null || fail "the sign-ins need a terminal to ask in. Run this from one."
    PARACOSM_IOS_AGAIN=1 exec bash "$here/ios.sh" ${given[@]+"${given[@]}"} < /dev/tty
  fi

  # What was said this time, or what was said the last time, or yes.
  age="${said_age:-$(setting "$KEPT" age_signal)}"
  [ "$age" = off ] || age=on
  age_signal "$age"

  check
  if [ "$only_check" -eq 1 ]; then
    say ""
    say "That is everything that can be checked without an account. To build, give it the"
    say "address of your game:  ... ios.sh https://the.address.of.your.game"
    exit 0
  fi

  # -- where the game is ------------------------------------------------------------------------
  [ -n "$address" ] || address="$(setting "$KEPT" address)"
  [ -n "$address" ] || address="$(setting eas.json build.production.env.EXPO_PUBLIC_API_URL)"
  [ -n "$address" ] || fail "say where the game is:  ... ios.sh https://the.address.of.your.game"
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
  set_setting "$KEPT" address "$address"
  [ -z "$said_age" ] || set_setting "$KEPT" age_signal "$said_age"

  # -- the app's own id at Apple ------------------------------------------------------------------
  [ -n "$id" ] || id="$(setting "$KEPT" id)"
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
  set_setting "$KEPT" id "$id"

  # -- Expo: its own sign-in, and a project there for the app ------------------------------------------
  # What is sent to be built is the app's own folder and nothing beside it, less what its
  # .gitignore leaves out (the packages, anything built, any key). The folder is named
  # outright: left to find it, the build tool takes the whole of whatever git repository
  # it is inside, which for a copy fetched under a home folder kept in git is the home folder.
  export EAS_NO_VCS=1 EAS_PROJECT_ROOT="$here"
  say ""
  say "(The build tool will say it is being used \"without version control\". That is meant:"
  say "it is sent the app's folder as it is, and nothing else on this machine.)"
  if ! $EAS whoami > /dev/null 2>&1; then
    say "Expo builds the app on its own machines. Its sign-in comes next (an account is free)."
    $EAS login || fail "Expo's sign-in did not finish. Run this again when you have an account at expo.dev."
  fi
  say "Signed in to Expo as $($EAS whoami 2>/dev/null | head -1)."
  # The project made at Expo the first time is the one every later build belongs to.
  project="$(setting app.json expo.extra.eas.projectId)"
  if [ -z "$project" ] && [ -n "$(setting "$KEPT" project)" ]; then
    project="$(setting "$KEPT" project)"; owner="$(setting "$KEPT" owner)"
    set_setting app.json expo.extra.eas.projectId "$project"
    [ -z "$owner" ] || set_setting app.json expo.owner "$owner"
  fi
  if [ -z "$project" ]; then
    say "Making the app's project at Expo."
    $EAS init || fail "the project could not be made at Expo."
    project="$(setting app.json expo.extra.eas.projectId)"
  fi
  if [ -n "$project" ]; then
    set_setting "$KEPT" project "$project"
    owner="$(setting app.json expo.owner)"
    [ -z "$owner" ] || set_setting "$KEPT" owner "$owner"
  fi

  # -- build, and send to TestFlight -----------------------------------------------------------------
  say ""
  say "Building. Expo will ask for your Apple sign-in itself, make the app's signing keys and"
  say "its notifications key (say yes when it offers), and build on its own machines. That takes"
  say "a quarter of an hour or so. You can close this window once it says the build is queued."
  local stopped="the build did not start, or did not finish. What it printed above is what to paste back."
  if [ "$age" = on ]; then
    stopped="$stopped If its log says the provisioning profile \"doesn't include the com.apple.developer.declared-age-range entitlement\": at developer.apple.com, under Identifiers, open this app, tick Declared Age Range, save, and run this again. Or run it with --no-age-signal to build without that for now."
  fi
  if [ "$submit" -eq 1 ]; then
    $EAS build --platform ios --profile production --auto-submit \
      --what-to-test "Play a story to its ending, then the checklist in docs/launch/iphone/CHECKLIST.md." \
      || fail "$stopped"
  else
    $EAS build --platform ios --profile production || fail "$stopped"
  fi

  say ""
  say "Done here. Two things on the server where the game runs, once each:"
  say "  paracosm set apple.bundle_id $id      (so that Sign in with Apple knows the app)"
  say "  paracosm purchases on                 (so that plans can be bought in it)"
  if [ "$age" = off ]; then
    say "This build asks nobody's age. Before the App Store, where some states' laws have"
    say "apps ask: tick Declared Age Range for the app at Apple, and build with --age-signal."
  fi
  if [ "$submit" -eq 1 ]; then
    say "Apple emails you when the build is ready in TestFlight, usually within the hour."
    say "Then: docs/launch/IPHONE.md, from \"On your phone\"."
  fi
}

main "$@"
