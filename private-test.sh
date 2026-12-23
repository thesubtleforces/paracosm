#!/usr/bin/env bash
# Paracosm: a private test on a Linux machine of your own, one step at a time.
#
# Look first. This changes nothing:
#
#   curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/private-test.sh | bash
#
# Then do what is left:
#
#   curl -fsSL https://raw.githubusercontent.com/thesubtleforces/paracosm/claude/practical-euler-fhbdi8/private-test.sh | bash -s -- --apply
#
# Without --apply this only looks. It writes no file, installs nothing, starts and stops
# nothing, and asks for no password and no key. All it fetches is the first few kilobytes
# of the game's download, to read which version is the newest, and one answer each from
# Telegram and OpenRouter, to see that this machine can reach them.
#
# With --apply it does each step the look found undone, and none that is done: run it
# twice, and the second run finds nothing to do and changes nothing.
#
# The doing itself is start.sh's (and `paracosm setup`'s, which start.sh hands over to).
# This script is the list of steps around them: what is done, what is not, and what
# --apply would do about it.
#
# Portable: bash 3.2+. Written for Linux with systemd (Arch and Omarchy, Debian, Ubuntu,
# Raspberry Pi OS, Fedora); on a machine without systemd or an administrator the game goes
# in your own folder and runs in the terminal.
set -u

REPO="${PARACOSM_REPO:-thesubtleforces/paracosm}"
BRANCH="${PARACOSM_BRANCH:-claude/practical-euler-fhbdi8}"
ARCHIVE="${PARACOSM_ARCHIVE:-https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz}"
RAW="${PARACOSM_RAW:-https://raw.githubusercontent.com/$REPO/$BRANCH}"
NEEDED_MODULES="sqlite3, ssl, tomllib, json, hashlib, getpass"
# What this version of the game asks of a starter story's plan: the same number as
# PLAN_VERSION in engine/src/paracosm/game/worlds.py. A plan with a lower one is rewritten.
PLAN_VERSION=4
SERVICE_USER="paracosm"
SERVICE="paracosm"
BACKUP_TIMER="paracosm-backup.timer"
UNIT_FILES="paracosm.service paracosm-backup.service paracosm-backup.timer"
BOT_TOKEN="PARACOSM_BOT_TOKEN"
MODEL_KEY="OPENROUTER_API_KEY"
TELEGRAM="https://api.telegram.org"
OPENROUTER="${PARACOSM_MODELS_URL:-https://openrouter.ai/api/v1/models}"
# Where a Python is looked for, in order. The system's own comes first: a service cannot
# use one that lives in somebody's home folder. The same order as start.sh.
PYTHONS="${PARACOSM_PYTHON_CANDIDATES:-/usr/bin/python3 /usr/bin/python3.13 /usr/bin/python3.12 /usr/bin/python3.11 /usr/local/bin/python3 python3 python3.13 python3.12 python3.11}"

say()  { printf '%s\n' "$*"; }
fail() { say ""; say "Stopped: $*"; exit 1; }

usage() {
  cat <<'WORDS'
Paracosm: a private test on a Linux machine of your own, one step at a time.

  bash private-test.sh            look at every step and say where it stands.
                                  Nothing is changed: no file, no install, no password
  bash private-test.sh --apply    do the steps that are not done yet, and only those

With --apply you may also say:
  --cheap        write the starter stories with the everyday model
                 (about a cent instead of about a dollar)
  --foreground   run the game in this terminal instead of as a service
  --python /path/to/python3     use this Python, not the system's

--apply asks for two things, the first time: a bot token from @BotFather (send it
/newbot, and use a new bot) and your OpenRouter key. Both are hidden as you paste them.
WORDS
}

main() {
  APPLY=0; FOREGROUND=0; OFFLINE=0; CHEAP=0; ROOT=""; BASE=""; LAYOUT="auto"; SHOWN=""
  RAN_HERE=0
  PARACOSM_PYTHON="${PARACOSM_PYTHON:-}"
  PASS=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --apply)       APPLY=1 ;;
      --check)       APPLY=0 ;;
      --cheap)       CHEAP=1; PASS+=("--cheap"); SHOWN="$SHOWN --cheap" ;;
      --foreground)  FOREGROUND=1; PASS+=("--foreground"); SHOWN="$SHOWN --foreground" ;;
      --python)      shift; PARACOSM_PYTHON="${1:-}" ;;
      # For trying the whole of this against a stand-in: never needed on a real machine.
      --root)        shift; ROOT="${1:-}"; PASS+=("--root" "$ROOT") ;;
      --base)        shift; BASE="${1:-}"; PASS+=("--base" "$BASE") ;;
      --layout)      shift; LAYOUT="${1:-auto}"; PASS+=("--layout" "$LAYOUT") ;;
      --telegram-api) shift; TELEGRAM="${1:-}"; PASS+=("--telegram-api" "$TELEGRAM") ;;
      --fake-llm)    PASS+=("--fake-llm") ;;
      --offline)     OFFLINE=1 ;;
      -h|--help)     usage; exit 0 ;;
      *)             say "I do not know the option $1."; say ""; usage; exit 2 ;;
    esac
    shift
  done
  if [ -n "$PARACOSM_PYTHON" ]; then PASS+=("--python" "$PARACOSM_PYTHON"); fi

  # Run from a working copy of the code, this looks at (and would install) that copy.
  # Piped in from the network, or run from anywhere else, it is the newest pushed version.
  HERE=""
  case "${BASH_SOURCE[0]:-}" in
    */*|private-test.sh)
      if [ -f "${BASH_SOURCE[0]}" ]; then
        there=$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)
        if [ -n "$there" ] && [ -e "$there/.git" ] && [ -f "$there/start.sh" ] \
           && [ -d "$there/engine/src/paracosm" ]; then
          HERE="$there"
        fi
      fi
      ;;
  esac
  if [ -n "$HERE" ]; then
    AGAIN="bash $HERE/private-test.sh"
  else
    AGAIN="curl -fsSL $RAW/private-test.sh | bash -s --"
  fi

  where_it_goes
  if [ "$APPLY" -eq 1 ]; then
    say "Paracosm, a private test on this machine. First a look at where each step stands."
  else
    say "Paracosm, a private test on this machine. Looking only: nothing is changed."
  fi
  look
  if [ "$APPLY" -eq 0 ]; then
    after_looking
    exit $?
  fi

  if [ "$N_STOP" -gt 0 ]; then
    say ""
    say "Nothing was changed. Put right what says STOP above, then run the same command again."
    exit 1
  fi
  if [ "$N_TODO" -eq 0 ]; then
    say ""
    say "$(tally): there is nothing left to do. Nothing was changed."
    how_to_use
    exit 0
  fi
  say ""
  say "Doing what is left ($N_TODO of $N_ALL steps). What is already done is left as it is."
  say ""
  do_the_rest
  code=$?
  if [ "$code" -ne 0 ]; then
    say ""
    say "It stopped before the end (the lines above say where). Nothing is half-done that"
    say "running the same command again will not finish:"
    say "  $AGAIN --apply$SHOWN"
    exit "$code"
  fi
  say ""
  if [ "$AS_SERVICE" -eq 0 ]; then
    # In a terminal the game runs inside this very command, until Ctrl+C or until its
    # window closes. Being back here means it ran and has stopped. That is how a game in
    # a terminal ends, and not a step left undone.
    RAN_HERE=1
    say "The game has stopped. Looking again at what is set up:"
  else
    say "Looking again, now that it is done:"
  fi
  look
  say ""
  if [ "$N_TODO" -eq 0 ] && [ "$N_STOP" -eq 0 ]; then
    if [ "$RAN_HERE" -eq 1 ]; then
      say "$(tally). It is set up, and it is not running now: in a terminal the"
      say "game runs only while its window is open. To start it again:"
      say "  $AGAIN --apply$SHOWN"
    else
      say "$(tally): nothing is left."
    fi
    how_to_use
    exit 0
  fi
  say "Not every step shows as done yet. Run the same command again, and if it says the"
  say "same, paste what is above back to Claude."
  exit 1
}

# -- where everything goes on this machine -------------------------------------------------------
# The same choice start.sh and `paracosm setup` make: a service with a user of its own where
# there is systemd and an administrator, a folder of your own where there is not.

where_it_goes() {
  IS_ADMIN=0; [ "$(id -u)" -eq 0 ] && IS_ADMIN=1
  HAS_SUDO=0; command -v sudo >/dev/null 2>&1 && HAS_SUDO=1
  SYSTEMD=0; [ -d "$ROOT/run/systemd/system" ] && SYSTEMD=1
  KIND="home"
  case "$LAYOUT" in
    server) KIND="server" ;;
    home)   KIND="home" ;;
    *)
      if [ "$IS_ADMIN" -eq 1 ]; then
        KIND="server"
      elif [ "$FOREGROUND" -eq 0 ] && [ "$SYSTEMD" -eq 1 ] && [ "$HAS_SUDO" -eq 1 ]; then
        KIND="server"  # start.sh asks for the password; a look never does
      elif [ -n "$ROOT" ]; then
        KIND="server"
      fi
      ;;
  esac
  AS_SERVICE=0
  if [ "$KIND" = "server" ] && [ "$FOREGROUND" -eq 0 ] && [ "$SYSTEMD" -eq 1 ]; then AS_SERVICE=1; fi
  if [ "$KIND" = "server" ]; then
    APP="$ROOT/opt/paracosm"; DATA="$ROOT/srv/paracosm"; BACKUPS="$ROOT/srv/paracosm-backups"
    CONFIG="$ROOT/etc/paracosm/paracosm.toml"; KEYS="$ROOT/etc/paracosm/env"
    COMMAND="$ROOT/usr/local/bin/paracosm"; UNITS="$ROOT/etc/systemd/system"
  else
    [ -n "$BASE" ] || BASE="${HOME:-.}/paracosm"
    APP="$BASE/app"; DATA="$BASE/data"; BACKUPS="$BASE/backups"
    CONFIG="$BASE/paracosm.toml"; KEYS="$BASE/keys.env"; COMMAND="$BASE/paracosm"; UNITS=""
  fi
}

# -- small tools ---------------------------------------------------------------------------------

# One step: where it stands, and what --apply would do about it.
row() {
  N_ALL=$((N_ALL + 1))
  case "$1" in
    ok)     N_OK=$((N_OK + 1));     mark="ok   " ;;
    todo)   N_TODO=$((N_TODO + 1)); mark="to do" ;;
    stop)   N_STOP=$((N_STOP + 1)); mark="STOP " ;;
    *)      mark="  ?  " ;;
  esac
  printf '%4s  %s  %s\n' "$N_ALL" "$mark" "$2"
  shift 2
  for line in "$@"; do
    [ -n "$line" ] && printf '             %s\n' "$line"
  done
}

note() { printf '  %-15s %s\n' "$1" "$2"; }

# Whether a tool is on this machine. An administrator's tools are kept where an ordinary
# user's PATH does not look on some systems (Debian and Raspberry Pi OS keep useradd in
# /usr/sbin). --apply runs them as the administrator, who is shown those folders, so a
# look by an ordinary user looks there too.
SBIN="${PARACOSM_SBIN:-/usr/local/sbin /usr/sbin /sbin}"
has_tool() {
  command -v "$1" >/dev/null 2>&1 && return 0
  for folder in $SBIN; do
    [ -x "$folder/$1" ] && return 0
  done
  return 1
}

# Whether a Python is new enough and whole. Some systems ship one with parts left out.
good_python() {
  command -v "$1" >/dev/null 2>&1 || return 1
  "$1" -c "import sys
sys.exit(0 if sys.version_info >= (3, 11) else 1)" 2>/dev/null || return 1
  "$1" -c "import $NEEDED_MODULES" 2>/dev/null
}

pick_python() {
  PY=""
  if [ -n "${PARACOSM_PYTHON:-}" ]; then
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

# How this system installs Python, in its own package manager's words. Empty if unknown.
python_install() {
  if command -v pacman >/dev/null 2>&1; then echo "sudo pacman -S --needed python"
  elif command -v apt-get >/dev/null 2>&1; then echo "sudo apt-get install -y python3"
  elif command -v dnf >/dev/null 2>&1; then echo "sudo dnf install -y python3"
  elif command -v zypper >/dev/null 2>&1; then echo "sudo zypper install -y python3"
  fi
}

# A file from the network, to standard output.
fetch() {
  if command -v curl >/dev/null 2>&1; then
    curl -fsL -m 60 "$1" 2>/dev/null
  elif command -v wget >/dev/null 2>&1; then
    wget -qO- -T 60 "$1" 2>/dev/null
  else
    return 1
  fi
}

# Whether an address answers at all. Any answer counts, a refusal included: the question
# is whether this machine can get there.
reaches() {
  if command -v curl >/dev/null 2>&1; then
    code=$(curl -s -o /dev/null -m 12 -w '%{http_code}' "$1" 2>/dev/null)
    [ -n "$code" ] && [ "$code" != "000" ]
  elif command -v wget >/dev/null 2>&1; then
    wget -q --spider -T 12 "$1" 2>/dev/null
    code=$?
    [ "$code" -eq 0 ] || [ "$code" -eq 8 ]
  else
    return 1
  fi
}

# A download made by GitHub says which version it holds, in its first lines.
version_in() { gzip -dc 2>/dev/null | head -c 1024 | tr -d '\000' \
  | sed -n 's/.*comment=\([0-9a-f]\{40\}\).*/\1/p' | head -1; }

short() { printf '%s' "$1" | cut -c1-7; }

# Whether a file gives a name a value. The value is never read out or shown.
names() { grep -q "^$2=..*" "$1" 2>/dev/null; }

# -- the look ------------------------------------------------------------------------------------

look() {
  N_ALL=0; N_OK=0; N_TODO=0; N_STOP=0
  system="$(uname -s 2>/dev/null) $(uname -m 2>/dev/null)"
  if [ -r "$ROOT/etc/os-release" ]; then
    named=$( . "$ROOT/etc/os-release" 2>/dev/null; printf '%s' "${PRETTY_NAME:-${NAME:-}}" )
    [ -n "$named" ] && system="$named, $(uname -m 2>/dev/null)"
  fi
  if [ "$IS_ADMIN" -eq 1 ]; then admin="you are the administrator"
  elif [ "$HAS_SUDO" -eq 1 ]; then admin="an administrator through sudo"
  else admin="no administrator"; fi
  if [ "$SYSTEMD" -eq 1 ]; then services="systemd"; else services="no systemd"; fi

  # Which version is newest, and whether the place it comes from can be reached.
  NEWEST=""; GITHUB=0; FROM="branch $BRANCH"
  if [ -n "$HERE" ]; then
    GITHUB=1; FROM="the working copy in $HERE"
    if command -v git >/dev/null 2>&1; then
      NEWEST=$(git -C "$HERE" rev-parse HEAD 2>/dev/null || true)
    fi
  elif [ "$OFFLINE" -eq 0 ] || [ "${ARCHIVE#file://}" != "$ARCHIVE" ]; then
    NEWEST=$(fetch "$ARCHIVE" | head -c 8192 | version_in)
    if [ -n "$NEWEST" ]; then
      GITHUB=1
    elif [ "$(fetch "$ARCHIVE" | head -c 64 | wc -c | tr -d ' ')" -gt 0 ]; then
      GITHUB=1
    fi
  fi

  say ""
  note "This machine" "$system, $services, $admin"
  if [ -n "$NEWEST" ] && [ -z "$HERE" ]; then
    note "The game" "$REPO, $FROM"
    note "" "newest pushed version: $(short "$NEWEST")"
  elif [ -n "$HERE" ]; then
    note "The game" "$FROM${NEWEST:+, at $(short "$NEWEST")}"
  else
    note "The game" "$REPO, $FROM"
  fi
  if [ "$AS_SERVICE" -eq 1 ]; then
    note "Where it goes" "$APP, as a service with a user of its own ('$SERVICE_USER')"
  elif [ "$KIND" = "server" ]; then
    note "Where it goes" "$APP, with a user of its own, run in this terminal"
  else
    note "Where it goes" "$(dirname "$APP"), a folder of your own, run in this terminal"
  fi
  note "" "stories in $DATA"
  note "" "backups in $BACKUPS"
  note "" "keys in $KEYS"
  if [ "$KIND" = "server" ] && [ -z "$ROOT" ] && [ -d "${HOME:-/nonexistent}/paracosm/app/engine" ]; then
    note "" "(There is also a copy in ${HOME}/paracosm, set up without an administrator."
    note "" " This looks at the service's. That one is started with bash ${HOME}/paracosm/app/start.sh)"
  fi
  say ""

  look_python
  look_tools
  look_network
  look_files
  [ "$KIND" = "server" ] && look_user
  look_keys
  look_settings
  look_stories
  look_running
  look_command
}

look_python() {
  title="Python 3.11 or newer"
  if pick_python; then
    version=$("$PY" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null)
    real=$("$PY" -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$PY" 2>/dev/null)
    if [ "$KIND" = "server" ]; then
      case "$real" in
        /home/*|/root/*|/run/user/*)
          hint=$(python_install)
          [ -n "$hint" ] || hint="python3, with your system's package manager"
          row stop "$title" \
            "The one found is $real, inside one person's own folder." \
            "A service has a user of its own and cannot use it. Install the system's own:" \
            "  $hint"
          return ;;
      esac
    fi
    row ok "$title" "$PY ($version)"
    return
  fi
  if [ -n "${PARACOSM_PYTHON:-}" ]; then
    row stop "$title" "$PARACOSM_PYTHON is not a Python 3.11 or newer with everything the game needs."
    return
  fi
  hint=$(python_install)
  if [ -n "$hint" ]; then
    row todo "$title" "Not on this machine. --apply offers to install it:" "  $hint"
  else
    row stop "$title" "Not on this machine, and I do not know its package manager." \
      "Install Python 3.11 or newer, then run this again."
  fi
}

look_tools() {
  title="What fetching and installing need"
  missing=""; have=""
  if command -v curl >/dev/null 2>&1; then have="curl"
  elif command -v wget >/dev/null 2>&1; then have="wget"
  else missing="curl"; fi
  for tool in tar gzip; do
    if command -v "$tool" >/dev/null 2>&1; then have="$have, $tool"; else missing="$missing $tool"; fi
  done
  if [ "$AS_SERVICE" -eq 1 ]; then
    for tool in systemctl useradd runuser; do
      if has_tool "$tool"; then have="$have, $tool"; else missing="$missing $tool"; fi
    done
  fi
  if [ -n "$missing" ]; then
    row stop "$title" "Missing:$missing. Install with your package manager, then run this again."
  else
    row ok "$title" "$have"
  fi
}

look_network() {
  title="The network: the code, Telegram, the model service"
  if [ "$OFFLINE" -eq 1 ]; then
    row unseen "$title" "Not looked at."
    return
  fi
  silent=""
  [ "$GITHUB" -eq 1 ] || silent="GitHub (github.com)"
  reaches "$TELEGRAM" || silent="${silent:+$silent, }Telegram (${TELEGRAM#*://})"
  reaches "$OPENROUTER" || silent="${silent:+$silent, }OpenRouter (openrouter.ai)"
  if [ -n "$silent" ]; then
    row stop "$title" "This machine cannot reach: $silent." \
      "Check its connection, and anything that filters it, then run this again."
  else
    row ok "$title" "All three answer. The game calls out to them; nothing has to be opened to the outside."
  fi
}

look_files() {
  title="The game's files"
  HAVE=""
  if [ -r "$APP/VERSION" ]; then
    HAVE=$(head -c 64 "$APP/VERSION" 2>/dev/null | tr -cd '0-9a-f' | cut -c1-40)
  fi
  if [ ! -d "$APP/engine/src/paracosm" ]; then
    row todo "$title" "Not here yet. --apply puts ${NEWEST:+version $(short "$NEWEST") }in $APP"
  elif [ -n "$HERE" ]; then
    row ok "$title" "In $APP. (Installed from a working copy, it is brought up to date with start.sh.)"
  elif [ -z "$NEWEST" ]; then
    row ok "$title" "In $APP${HAVE:+, version $(short "$HAVE")}. The newest version could not be looked up."
  elif [ "$HAVE" = "$NEWEST" ]; then
    row ok "$title" "In $APP, version $(short "$HAVE"): the newest pushed."
  elif [ -n "$HAVE" ]; then
    row todo "$title" "In $APP is version $(short "$HAVE"); the newest pushed is $(short "$NEWEST")." \
      "--apply updates it. Stories, keys and settings are not touched."
  else
    row todo "$title" "In $APP, but which version is not written down (an older installer put it there)." \
      "--apply brings it to $(short "$NEWEST"). Stories, keys and settings are not touched."
  fi
}

look_user() {
  title="A user of its own for the game"
  if id -u "$SERVICE_USER" >/dev/null 2>&1; then
    row ok "$title" "'$SERVICE_USER' exists."
  else
    row todo "$title" "--apply creates '$SERVICE_USER': it can sign in nowhere and owns only the game's data."
  fi
}

look_keys() {
  title="The two keys: a bot token and an OpenRouter key"
  asks="--apply asks for"
  hidden="hidden as you paste, checked with its own service, and kept in $KEYS"
  if [ ! -e "$KEYS" ]; then
    row todo "$title" "$asks both: each is $hidden"
  elif [ ! -r "$KEYS" ]; then
    row ok "$title" "Saved in $KEYS, which only the game can read." \
      "They are checked with their services each time the game starts."
  else
    lacking=""
    names "$KEYS" "$BOT_TOKEN" || lacking="the bot token"
    names "$KEYS" "$MODEL_KEY" || lacking="${lacking:+$lacking and }the OpenRouter key"
    if [ -n "$lacking" ]; then
      row todo "$title" "$KEYS is there, without $lacking." "$asks what is missing: $hidden"
    else
      row ok "$title" "Both are saved in $KEYS. They are checked each time the game starts."
    fi
  fi
}

look_settings() {
  title="The settings, with you as the owner"
  if [ ! -e "$CONFIG" ]; then
    row todo "$title" \
      "--apply waits for you to press Start on your bot: whoever does is the owner." \
      "Then it writes $CONFIG, with the doors closed to everyone else."
  elif [ -r "$CONFIG" ] && ! grep -q '^owner_telegram_id *= *[0-9]' "$CONFIG" 2>/dev/null; then
    row stop "$title" "$CONFIG is there but names no owner (owner_telegram_id)." \
      "It is yours to edit, and setup does not write to it again: add the line, or move the" \
      "file away and run this again."
  else
    row ok "$title" "$CONFIG is written. It is yours to edit: setup does not touch it again."
  fi
}

# What the top writer costs for that many stories' plans, in words: about 16 cents each
# (measured on 21 December 2026: 96 cents for six).
plans_cost() {
  if [ "$CHEAP" -eq 1 ]; then
    echo "about a cent, with --cheap"
    return
  fi
  cents=$(( $1 * 16 ))
  if [ "$cents" -lt 95 ]; then
    echo "about $(( (cents + 2) / 5 * 5 )) cents on your OpenRouter key"
  else
    tenths=$(( (cents + 5) / 10 ))
    if [ $(( tenths % 10 )) -eq 0 ]; then
      echo "about \$$(( tenths / 10 )) on your OpenRouter key"
    else
      echo "about \$$(( tenths / 10 )).$(( tenths % 10 ))0 on your OpenRouter key"
    fi
  fi
}

look_stories() {
  title="The starter stories' hidden plans"
  worlds=8
  if [ -d "$APP/engine/worlds" ]; then
    counted=$(find "$APP/engine/worlds" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')
    [ "$counted" -gt 0 ] && worlds="$counted"
  fi
  if [ ! -e "$DATA" ]; then
    first="$(plans_cost "$worlds")"
    [ "$CHEAP" -eq 1 ] || first="$first, once"
    row todo "$title" "--apply writes all $worlds ($first; about a minute)."
  elif [ ! -r "$DATA" ] || [ ! -x "$DATA" ]; then
    row unseen "$title" "They are in $DATA, which only the game can read." \
      "The game checks them each time it starts; --apply writes any that are missing."
  else
    written=$(find "$DATA/worlds" -mindepth 2 -maxdepth 2 -name spine.json 2>/dev/null | wc -l | tr -d ' ')
    # A plan written for an older version of the game still plays. An update writes it
    # again, because what was fixed in how stories are planned comes only with a new plan.
    older=0
    for plan in "$DATA"/worlds/*/spine.json; do
      [ -f "$plan" ] || continue
      made=$(sed -n 's/.*"version"[^0-9]*\([0-9][0-9]*\).*/\1/p' "$(dirname "$plan")/plan-meta.json" 2>/dev/null | head -1)
      [ "${made:-1}" -lt "$PLAN_VERSION" ] && older=$((older + 1))
    done
    again="$(plans_cost "$older")"
    if [ "$written" -lt "$worlds" ]; then
      row todo "$title" "$written of $worlds are written. --apply writes the rest ($(plans_cost $((worlds - written))))."
    elif [ "$older" -gt 0 ]; then
      row todo "$title" "All $worlds are written, $older of them for an older version of the game." \
        "They play as they are. --apply writes them again, as this version plans a story" \
        "($again; about a minute). A story already begun keeps the plan it began with."
    else
      row ok "$title" "All $worlds are written, in $DATA/worlds."
    fi
  fi
}

look_running() {
  if [ "$AS_SERVICE" -eq 1 ]; then
    title="The service: started with the machine, restarted if it stops, backed up nightly"
    lacking=""
    for unit in $UNIT_FILES; do
      [ -f "$UNITS/$unit" ] || lacking="$lacking $unit"
    done
    if [ -n "$lacking" ]; then
      row todo "$title" "--apply installs it ($UNIT_FILES) and starts the game."
      return
    fi
    enabled=$(systemctl is-enabled "$SERVICE" 2>/dev/null | head -1)
    active=$(systemctl is-active "$SERVICE" 2>/dev/null | head -1)
    timer=$(systemctl is-active "$BACKUP_TIMER" 2>/dev/null | head -1)
    if [ "$active" = "active" ] && [ "$enabled" = "enabled" ] && [ "$timer" = "active" ]; then
      since=$(systemctl show -p ActiveEnterTimestamp --value "$SERVICE" 2>/dev/null | head -1)
      row ok "$title" "Running${since:+ since $since}. It passed its own check when it started."
    elif [ "$active" = "active" ]; then
      row todo "$title" "The game is running, but it is not set to start with the machine, or its" \
        "nightly backup is not. --apply sets both."
    else
      row todo "$title" "Installed, and not running (systemd says: ${active:-nothing})." \
        "--apply starts it. If it does not stay up, \`paracosm logs\` says why."
    fi
    return
  fi
  title="The game, running in a terminal"
  running=""
  if command -v pgrep >/dev/null 2>&1; then
    running=$(pgrep -f -- "$APP/python -m paracosm --config $CONFIG run" 2>/dev/null | head -1)
  fi
  if [ -n "$running" ]; then
    row ok "$title" "It is running now (process $running)."
  elif [ "$RAN_HERE" -eq 1 ]; then
    row ok "$title" "It ran in this window until it was stopped. The same command starts it again."
  else
    row todo "$title" "--apply starts it in this window. It runs until you press Ctrl+C or close it."
  fi
}

look_command() {
  title="The short command"
  if [ -x "$COMMAND" ]; then
    row ok "$title" "$COMMAND: \`paracosm status\`, \`paracosm logs\`, \`paracosm report\`."
  else
    row todo "$title" "--apply leaves \`paracosm\` at $COMMAND: status, logs, stop, report."
  fi
}

# -- after the look ------------------------------------------------------------------------------

# How the steps stand, in a sentence.
tally() {
  unseen=$((N_ALL - N_OK - N_TODO - N_STOP))
  words="$N_OK of $N_ALL steps are done"
  if [ "$N_TODO" -eq 1 ]; then words="$words, 1 is left"
  elif [ "$N_TODO" -gt 1 ]; then words="$words, $N_TODO are left"; fi
  if [ "$N_STOP" -eq 1 ]; then words="$words, 1 has to be put right first"
  elif [ "$N_STOP" -gt 1 ]; then words="$words, $N_STOP have to be put right first"; fi
  if [ "$unseen" -gt 0 ]; then words="$words, $unseen could not be seen from here"; fi
  printf '%s' "$words"
}

after_looking() {
  say ""
  if [ "$N_STOP" -gt 0 ]; then
    say "$(tally). Nothing was changed."
    say "Put right what says STOP above first: --apply cannot do that part."
    return 1
  fi
  if [ "$N_TODO" -eq 0 ]; then
    say "$(tally). Nothing was changed, and there is nothing for --apply to do."
    how_to_use
    return 0
  fi
  say "$(tally). Nothing was changed."
  if [ ! -e "$KEYS" ]; then
    say ""
    say "Have two things ready first:"
    say "  a bot token. In Telegram, message @BotFather and send /newbot. Use a new bot,"
    say "    not one that is in use: only one program can run a bot."
    say "  your OpenRouter key."
  fi
  say ""
  say "To do what is left:"
  say "  $AGAIN --apply$SHOWN"
  return 0
}

how_to_use() {
  command="paracosm"
  [ "$KIND" = "home" ] && command="$COMMAND"
  say ""
  if [ "$AS_SERVICE" -eq 1 ]; then
    say "  $command status    is it running?"
    say "  $command logs      what it has been doing"
  fi
  say "  $command report    a short report to paste back to Claude: no keys, ids or anyone's words"
  say "  /invite            in Telegram, sent to your bot: a link that lets a friend in"
}

# -- the doing: start.sh, as it is ---------------------------------------------------------------

do_the_rest() {
  if [ -n "$HERE" ]; then
    bash "$HERE/start.sh" ${PASS[@]+"${PASS[@]}"}
    return $?
  fi
  # The whole of start.sh is read before any of it runs: half a script is never run.
  script=$(fetch "${PARACOSM_START:-$RAW/start.sh}")
  case "$script" in
    '#!'*'main "$@"') ;;
    *) fail "start.sh could not be fetched whole from $RAW. Check this machine's connection and run the same command again." ;;
  esac
  printf '%s\n' "$script" | bash -s -- ${PASS[@]+"${PASS[@]}"}
}

main "$@"
