#!/bin/sh
# paracosm: the game's own commands, with this machine's settings and keys already in place.
#
# Setup writes this file with the paths filled in and puts it where a short command is
# found. Nothing here needs a flag, a path or a key typed by hand.
APP="@APP@"
PY="@PYTHON@"
CONFIG="@CONFIG@"
KEYS="@KEYS@"
RUN_AS="@USER@"      # the service's own user; empty when the game is simply yours
SERVICE="@SERVICE@"  # the systemd unit; empty when the game runs in a terminal

usage() {
  cat <<'WORDS'
paracosm status     is it running?
paracosm logs       what it has been doing, and why a turn failed (-f follows, -p warning
                    shows only trouble; `logs tunnel` for the site's)
paracosm stop       stop it
paracosm start      start it again
paracosm restart    stop and start
paracosm update     fetch the newest version and restart
paracosm changes    what changed in the game, newest first (an update says what is new to this machine)
paracosm takeover   move the game to another bot: the one your players already know
paracosm site <address>   put the game's site at an address of your own (one tunnel)
paracosm report     a short report to paste back to Claude: no keys, ids or anyone's words
paracosm story pack    the newest story you have played, packed for Claude to look at: the bot sends you one file
paracosm story         your stories, to pack an older one (paracosm story pack 2)
paracosm doctor     check everything that should be true
paracosm budget     what has been spent
paracosm desk       what players have told you
paracosm invite     links that let friends in
paracosm gates      the launch, step by step: what must be true before each switch
paracosm set        every setting, and what it is here
paracosm set <name> <value>    change one setting (the game restarts with it)
paracosm doors open     let anyone play; paracosm doors closed takes it back
paracosm look       the bot's own picture and the words a newcomer reads: shows them, asks once
paracosm try roll   send yourself three sample rolls, drawn in the chat, to see on your phone
paracosm try scene  send yourself a sample scene as one message under its picture, and hear
                    what your Telegram made of it
paracosm media on      pictures, clips and voice: asks for a fal.ai key, once
paracosm media off     pause them (starter pictures still show)
paracosm purchases on  plans bought in the iPhone app: asks for the provider's two keys
paracosm purchases     where that stands, and whether the provider's notices arrive
paracosm walks on      scenes to step into: asks for the video vendor's key, once
paracosm walks try     see a scene yourself: checks the game's half, then sends you one link to tap
paracosm walks pilot 2 offer everyone you have let in two scenes a month (0 for none)
paracosm walks         how scenes stand, beside the vendor's own count
paracosm playas resident   play as one plan exactly for a week (visitor, any plan, off)
paracosm paytest on    every price 1 Star, for you alone; then /paytest in Telegram
paracosm paytest off   the real prices back
paracosm help       every other command
WORDS
}

as_admin() {
  if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi
}

# The settings file, and nothing else. It may be the administrator's file, so this may ask
# for your password. It never touches the game's data.
settings() {
  if [ -w "$CONFIG" ] && [ -w "$(dirname "$CONFIG")" ]; then
    PYTHONPATH="$APP/engine/src" "$PY" -B -m paracosm.admin.settings "$CONFIG" "$@"
  else
    as_admin env PYTHONPATH="$APP/engine/src" "$PY" -B -m paracosm.admin.settings "$CONFIG" "$@"
  fi
}

need_service() {
  if [ -z "$SERVICE" ]; then
    echo "This copy runs in a terminal, not as a service. Start it with: bash $APP/start.sh"
    exit 1
  fi
}

case "${1:-}" in
  ""|-h|--help)
    usage
    exit 0
    ;;
  start|stop|restart)
    need_service
    as_admin systemctl "$1" "$SERVICE" && echo "ok: $1"
    exit $?
    ;;
  status)
    need_service
    systemctl status "$SERVICE" --no-pager --lines 0
    exit $?
    ;;
  logs)
    need_service
    shift
    unit="$SERVICE"
    if [ "${1:-}" = "tunnel" ]; then unit="paracosm-tunnel"; shift; fi
    as_admin journalctl -u "$unit" -n 80 --no-pager "$@"
    exit $?
    ;;
  update)
    shift
    exec bash "$APP/start.sh" --update "$@"
    ;;
  takeover)
    shift
    exec bash "$APP/start.sh" --takeover "$@"
    ;;
  site)
    shift
    if [ -z "${1:-}" ]; then
      echo "Say the address: paracosm site play.example.com" >&2
      echo "(a name on a domain you have added to Cloudflare)" >&2
      exit 2
    fi
    exec bash "$APP/start.sh" --site "$@"
    ;;
  set)
    shift
    case "${1:-}" in
      "") settings list; exit $? ;;
      --undo) settings undo || exit $? ;;
      *)
        if [ $# -lt 2 ]; then settings get "$1"; exit $?; fi
        changed="$(settings set "$@")" || exit $?
        ;;
    esac
    # The game starts only with settings its own checker accepts. If it does not accept
    # these, the old ones go back and the game is left running as it was.
    if checked="$("$0" doctor 2>&1)"; then
      [ -n "${changed:-}" ] && echo "$changed"
      if [ -n "$SERVICE" ]; then
        as_admin systemctl restart "$SERVICE" && echo "The game has been restarted with it."
      else
        echo "Stop the game (Ctrl+C in its window) and start it again to use it."
      fi
      exit 0
    fi
    echo "The game's own checker will not start with that:" >&2
    printf '%s\n' "$checked" | grep '^FAIL' >&2
    settings undo >&2
    echo "Nothing was changed, and the game is running as it was." >&2
    exit 1
    ;;
  doors)
    case "${2:-}" in
      open)
        if [ "${3:-}" != "--anyway" ]; then
          if ! "$0" gates opening; then
            echo
            echo "Not opened. When every line above holds, run this again."
            echo "To open regardless:  paracosm doors open --anyway"
            exit 1
          fi
        fi
        exec "$0" set access.mode open
        ;;
      closed|close|shut)
        exec "$0" set access.mode allowlist
        ;;
      *)
        mode="$(settings get access.mode 2>/dev/null | tr -d '"')"
        if [ "$mode" = open ]; then
          echo "The doors are open: anyone on Telegram can play.  (paracosm doors closed)"
        else
          echo "The doors are closed: you, and whoever you invite.  (paracosm doors open)"
        fi
        exit 0
        ;;
    esac
    ;;
  purchases)
    # The keys are read when the game starts, so setting them restarts it. Stopping the
    # selling, or asking how things stand, does not.
    shift
    "$0" _purchases "$@" || exit $?
    if [ "${1:-}" = on ]; then
      echo
      if [ -n "$SERVICE" ]; then
        as_admin systemctl restart "$SERVICE" && echo "The game has been restarted with its keys."
      else
        echo "Stop the game (Ctrl+C in its window) and start it again to use them."
      fi
    fi
    exit 0
    ;;
  walks)
    # The key is read when the game starts, so setting it restarts it. Closing scenes,
    # trying one, or asking how they stand does not.
    shift
    if [ "${1:-}" = pilot ] && [ -n "${2:-}" ]; then
      # How many scenes a month the pilot's plan gives is a setting like any other: it is
      # checked, the game restarts with it, and a number it will not take is put back.
      exec "$0" set access.pilot_walks "$2"
    fi
    "$0" _walks "$@" || exit $?
    if [ "${1:-}" = on ]; then
      echo
      if [ -n "$SERVICE" ]; then
        as_admin systemctl restart "$SERVICE" && echo "The game has been restarted with its key."
      else
        echo "Stop the game (Ctrl+C in its window) and start it again to use it."
      fi
    fi
    exit 0
    ;;
  paytest|media)
    # These take effect when the game starts, so switching them restarts it.
    "$0" "_$1" "${2:-status}" || exit $?
    case "$1:${2:-}" in
      paytest:on|paytest:off|media:on)
        if [ -n "$SERVICE" ]; then
          as_admin systemctl restart "$SERVICE" && echo "The game has been restarted."
        else
          echo "Stop the game (Ctrl+C in its window) and start it again."
        fi
        ;;
    esac
    exit 0
    ;;
esac

# Everything else is one of the engine's own commands. It runs as the service's user, so
# that whatever it writes belongs to the service.
if [ -n "$RUN_AS" ] && [ "$(id -un)" != "$RUN_AS" ]; then
  if [ "$(id -u)" = 0 ]; then
    exec runuser -u "$RUN_AS" -- "$0" "$@"
  fi
  exec sudo -u "$RUN_AS" -- "$0" "$@"
fi

if [ -r "$KEYS" ]; then
  set -a
  . "$KEYS"
  set +a
fi
if [ "$1" = help ]; then  # every one of the engine's own commands
  shift
  set -- --help "$@"
fi
case "$1" in
  _paytest) shift; set -- paytest "$@" ;;
  _media)   shift; set -- media "$@" ;;
  _purchases) shift; set -- purchases "$@" ;;
  _walks)   shift; set -- walks "$@" ;;
esac
export PYTHONPATH="$APP/engine/src" PARACOSM_ROOT="$APP/engine" PARACOSM_CONFIG="$CONFIG"
export PARACOSM_KEYS_FILE="$KEYS"
cd "$APP/engine" || exit 1
exec "$PY" -m paracosm "$@"
