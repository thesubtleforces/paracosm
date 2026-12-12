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
paracosm logs       what it has been doing (add -f to follow)
paracosm stop       stop it
paracosm start      start it again
paracosm restart    stop and start
paracosm update     fetch the newest version and restart
paracosm report     a short report to paste back to Claude: no keys, ids or anyone's words
paracosm doctor     check everything that should be true
paracosm budget     what has been spent
paracosm desk       what players have told you
paracosm invite     links that let friends in
paracosm media on      pictures, clips and voice: asks for a fal.ai key, once
paracosm media off     pause them (starter pictures still show)
paracosm paytest on    every price 1 Star, for you alone; then /paytest in Telegram
paracosm paytest off   the real prices back
paracosm help       every other command
WORDS
}

as_admin() {
  if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi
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
    as_admin journalctl -u "$SERVICE" -n 80 --no-pager "$@"
    exit $?
    ;;
  update)
    shift
    exec bash "$APP/start.sh" --update "$@"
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
esac
export PYTHONPATH="$APP/engine/src" PARACOSM_ROOT="$APP/engine" PARACOSM_CONFIG="$CONFIG"
export PARACOSM_KEYS_FILE="$KEYS"
cd "$APP/engine" || exit 1
exec "$PY" -m paracosm "$@"
