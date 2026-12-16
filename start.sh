#!/usr/bin/env bash
# Paracosm: one command that puts the game on this machine and starts it.
#
#   curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/start.sh | bash
#
# The first time, it asks for a bot token and a model key and nothing else. Run again, it
# updates the game and restarts it, and asks nothing. For another way to run it, put the
# option after `bash -s --`, like this:  ... | bash -s -- --demo
#
# All this script does itself is find Python, fetch the code and ask for the
# administrator when a service needs one. Everything else is `paracosm setup`, in
# engine/src/paracosm/admin/setup.py.
#
# Portable: bash 3.2+, Linux (servers, Raspberry Pi OS), macOS, WSL.
set -u

REPO="${PARACOSM_REPO:-thesubtleforces/paracosm}"
BRANCH="${PARACOSM_BRANCH:-claude/practical-euler-fhbdi8}"
ARCHIVE="${PARACOSM_ARCHIVE:-https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz}"
NEEDED_MODULES="sqlite3, ssl, tomllib, json, hashlib, getpass"
# Where a Python is looked for, in order. The system's own comes first: a service cannot
# use one that lives in somebody's home folder.
PYTHONS="${PARACOSM_PYTHON_CANDIDATES:-/usr/bin/python3 /usr/bin/python3.13 /usr/bin/python3.12 /usr/bin/python3.11 /usr/local/bin/python3 python3 python3.13 python3.12 python3.11}"

say()  { printf '%s\n' "$*"; }
fail() { say ""; say "Stopped: $*"; tidy; exit 1; }

usage() {
  cat <<'WORDS'
Paracosm: one command that puts the game on this machine and starts it.

  bash start.sh               set up, or update, and start the game
  bash start.sh --demo        play a story in this terminal on stand-in models:
                              no keys, nothing spent, nothing installed
  bash start.sh --dry-run     say what would be done, and change nothing
  bash start.sh --foreground  run in this terminal instead of as a service
  bash start.sh --cheap       write the starter stories with the everyday model
                              (about a cent instead of about a dollar)
  bash start.sh --update      fetch the newest version first
  bash start.sh --takeover    move the game to another bot (the one your players
                              already know): stories, players and plans stay
  bash start.sh --site play.example.com
                              put the game's site at an address of your own, on a
                              domain you have added to Cloudflare, through one tunnel
  bash start.sh --test-payments
                              put every price at 1 Star, for you alone, so that buying
                              and refunding can be tried for real: then send /paytest
                              to your bot
  bash start.sh --python /path/to/python3     use this Python, not the system's

The first run asks for two things: a bot token from @BotFather and an OpenRouter key.

To look at every step first, with nothing changed, there is private-test.sh beside this
script: it says what is done and what is not, and does the rest only with --apply.
WORDS
}

main() {
  DEMO=0; DRY=0; FOREGROUND=0; UPDATE=0; SOURCE=""; FETCHED=""
  PARACOSM_PYTHON="${PARACOSM_PYTHON:-}"
  # Whatever way this ends, the copy fetched for it is cleared away.
  trap tidy EXIT
  trap 'exit 143' TERM
  trap 'exit 129' HUP
  PASS=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --demo)        DEMO=1 ;;
      --dry-run)     DRY=1; PASS+=("--dry-run") ;;
      --foreground)  FOREGROUND=1; PASS+=("--foreground") ;;
      --cheap)       PASS+=("--cheap") ;;
      --test-payments) PASS+=("--test-payments") ;;
      --takeover)    PASS+=("--takeover") ;;
      --site)        PASS+=("--site" "${2:-}"); shift ;;
      --update)      UPDATE=1 ;;
      --source)      shift; SOURCE="${1:-}" ;;
      --python)      shift; PARACOSM_PYTHON="${1:-}" ;;
      # For trying the whole of this against a stand-in: never needed on a real machine.
      --fake-llm)    PASS+=("--fake-llm") ;;
      --root|--base|--layout|--telegram-api) PASS+=("$1" "${2:-}"); shift ;;
      -h|--help)     usage; exit 0 ;;
      *)             say "I do not know the option $1."; say ""; usage; exit 2 ;;
    esac
    shift
  done

  # Piped in from the network, this script arrived on standard input, and so nothing it
  # runs may read from there: questions are put to the terminal itself.
  PIPED=1
  case "${BASH_SOURCE[0]:-}" in
    */*|start.sh) [ -f "${BASH_SOURCE[0]}" ] && PIPED=0 ;;
  esac

  # The administrator's own tools (useradd, runuser) are kept where an ordinary user's
  # PATH does not look on some systems. Run as the administrator, this looks there too.
  if [ "$(id -u)" -eq 0 ]; then
    PATH="$PATH:/usr/local/sbin:/usr/sbin:/sbin"
    export PATH
  fi

  find_python
  find_source

  if [ "$DEMO" -eq 1 ]; then
    demo
  fi

  # A service outlives this terminal and comes back after a restart. Installing one needs
  # the administrator; without one, the game is set up in your own folder and runs here.
  if [ "$(id -u)" -ne 0 ] && [ "$FOREGROUND" -eq 0 ] && [ "$DRY" -eq 0 ] \
     && [ -d /run/systemd/system ] && command -v sudo >/dev/null 2>&1; then
    say "Installing the game as a service needs the administrator."
    say "You may be asked for this machine's password."
    if sudo -v; then
      sudo -- bash "$SOURCE/start.sh" --source "$SOURCE" --python "$PY" ${PASS[@]+"${PASS[@]}"}
      code=$?
      tidy
      exit "$code"
    fi
    say ""
    say "No administrator here, so the game goes in your own folder and runs in this window."
  fi

  # A dry run describes what the real one would do here, administrator included.
  if [ "$DRY" -eq 1 ] && [ "$(id -u)" -ne 0 ] && [ "$FOREGROUND" -eq 0 ] \
     && [ -d /run/systemd/system ] && command -v sudo >/dev/null 2>&1; then
    PASS+=("--layout" "server")
  fi

  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SOURCE/engine/src" PARACOSM_ROOT="$SOURCE/engine" \
    "$PY" -m paracosm setup --source "$SOURCE" --python "$PY" ${PASS[@]+"${PASS[@]}"}
  code=$?
  tidy
  exit "$code"
}

# The copy fetched for this run has been put in place by now, and can go.
tidy() {
  if [ -n "${FETCHED:-}" ] && [ -d "$FETCHED" ]; then
    case "$FETCHED" in */paracosm-setup.*) rm -rf "$FETCHED" ;; esac
  fi
}

# Whether a Python is new enough and whole. Some systems ship one with parts left out.
good_python() {
  command -v "$1" >/dev/null 2>&1 || return 1
  "$1" -c "import sys
sys.exit(0 if sys.version_info >= (3, 11) else 1)" 2>/dev/null || return 1
  "$1" -c "import $NEEDED_MODULES" 2>/dev/null
}

# Python 3.11 or newer; the game needs nothing else.
pick_python() {
  PY=""
  if [ -n "${PARACOSM_PYTHON:-}" ]; then  # somebody who knows which Python they want
    good_python "$PARACOSM_PYTHON" || return 1
    PY=$(command -v "$PARACOSM_PYTHON")
    return 0
  fi
  for candidate in $PYTHONS; do
    if good_python "$candidate"; then
      PY=$(command -v "$candidate")
      return 0
    fi
  done
  return 1
}

# How this system installs Python, in its own package manager's words. Nothing, if the
# package manager is not one of these.
python_install() {
  if command -v pacman >/dev/null 2>&1; then echo "pacman -S --needed --noconfirm python"
  elif command -v apt-get >/dev/null 2>&1; then echo "apt-get install -y python3"
  elif command -v dnf >/dev/null 2>&1; then echo "dnf install -y python3"
  elif command -v zypper >/dev/null 2>&1; then echo "zypper --non-interactive install python3"
  fi
}

find_python() {
  pick_python && return 0
  if [ -n "${PARACOSM_PYTHON:-}" ]; then
    fail "$PARACOSM_PYTHON is not a Python 3.11 or newer with everything the game needs."
  fi
  say "Paracosm needs Python 3.11 or newer, and this machine does not have it."
  install=$(python_install)
  if [ -n "$install" ]; then
    printf 'Install it now with the system package manager (%s)? [Y/n] ' "${install%% *}"
    answer=""
    read -r answer </dev/tty 2>/dev/null || answer="n"
    case "$answer" in
      n|N|no|NO|No) ;;
      *)
        if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi
        case "$install" in apt-get*) $SUDO apt-get update -qq ;; esac
        # shellcheck disable=SC2086  # the command and its options are separate words
        $SUDO $install \
          || fail "The package manager did not install Python: its own words are above. Put that right, or install Python 3.11 or newer yourself, then run the same command again."
        pick_python && return 0
        case "$install" in
          apt-get*)
            $SUDO apt-get install -y -qq python3.11
            pick_python && return 0
            fail "This system is too old to have Python 3.11. Raspberry Pi OS 12, Debian 12 and Ubuntu 22.04 or newer all have it."
            ;;
        esac
        fail "Python was installed, and is still not a Python 3.11 or newer with everything the game needs. Paste this line back to Claude."
        ;;
    esac
    fail "Install Python with: sudo $install   Then run the same command again."
  fi
  fail "Install Python 3.11 or newer (python.org, or your system's package manager), then run the same command again."
}

# The code: the checkout this script sits in, or a fresh copy from GitHub.
find_source() {
  if [ -n "$SOURCE" ]; then
    [ -d "$SOURCE/engine/src/paracosm" ] || fail "$SOURCE does not hold the game."
    return 0
  fi
  if [ "$UPDATE" -eq 0 ] && [ "$PIPED" -eq 0 ]; then
    here=$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)
    if [ -n "$here" ] && [ -d "$here/engine/src/paracosm" ]; then
      SOURCE="$here"
      return 0
    fi
  fi
  command -v tar >/dev/null 2>&1 || fail "This needs the tar command, and it is missing."
  FETCHED=$(mktemp -d "${TMPDIR:-/tmp}/paracosm-setup.XXXXXX") || fail "No temporary folder could be made."
  chmod 755 "$FETCHED"
  say "Fetching Paracosm..."
  packed="$FETCHED/.fetched.tar.gz"
  whole=1
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$ARCHIVE" -o "$packed" || whole=0
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$packed" "$ARCHIVE" || whole=0
  else
    fail "This needs curl or wget to fetch the game, and neither is here."
  fi
  # The whole of it or none of it. A download cut short still unpacks as far as it goes,
  # which can be far enough to look like the game: put in place of a game that works,
  # that would be worse than no update.
  [ -s "$packed" ] || whole=0
  if [ "$whole" -eq 1 ] && command -v gzip >/dev/null 2>&1; then
    gzip -t "$packed" 2>/dev/null || whole=0
  fi
  if [ "$whole" -eq 1 ]; then
    tar -xzf "$packed" -C "$FETCHED" --strip-components=1 2>/dev/null || whole=0
  fi
  # A download made by GitHub says which version it holds, in its first lines. That is
  # written down beside the game, so that what is on this machine can be told from what
  # is newest (private-test.sh reads it, and so does `paracosm report`).
  version=$(gzip -dc "$packed" 2>/dev/null | head -c 1024 | tr -d '\000' \
    | sed -n 's/.*comment=\([0-9a-f]\{40\}\).*/\1/p' | head -1)
  rm -f "$packed"
  if [ "$whole" -eq 0 ] || [ ! -d "$FETCHED/engine/src/paracosm" ]; then
    fail "The game could not be fetched whole. Nothing on this machine was changed. Check its connection and run the same command again."
  fi
  if [ -n "$version" ]; then printf '%s\n' "$version" > "$FETCHED/VERSION"; fi
  SOURCE="$FETCHED"
}

# A story in this terminal, on stand-in models. Nothing is installed and nothing is spent.
demo() {
  scratch=$(mktemp -d "${TMPDIR:-/tmp}/paracosm-demo.XXXXXX") || fail "No temporary folder could be made."
  say "A rehearsal: one story, on stand-in models. It shows that the game runs on this"
  say "machine. The stand-ins write filler, not the real game's prose, and it costs nothing."
  say "Type a number to choose, or /quit to stop."
  say ""
  if [ "$PIPED" -eq 1 ]; then
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SOURCE/engine/src" PARACOSM_ROOT="$SOURCE/engine" \
      "$PY" -m paracosm --home "$scratch" play --fake-llm </dev/tty
  else
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$SOURCE/engine/src" PARACOSM_ROOT="$SOURCE/engine" \
      "$PY" -m paracosm --home "$scratch" play --fake-llm
  fi
  code=$?
  rm -rf "$scratch"
  tidy
  exit "$code"
}

main "$@"
