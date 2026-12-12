#!/bin/sh
# What the container runs. With no words, or `run`, it is the game: checked first, as the
# service is, and not started while its own checker fails. Any other words are one of the
# game's own commands: `docker run ... paracosm worlds build`, `... doctor`, `... budget`.
set -e
if [ $# -eq 0 ] || [ "$1" = "run" ]; then
  python -m paracosm doctor --live
  exec python -m paracosm run
fi
exec python -m paracosm "$@"
