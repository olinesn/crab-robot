#!/bin/bash
# Copy this folder to the robot's Pi. Run it on your computer:
#     bash deploy.sh pi@crab.local             to the folder ~/crab-robot on the Pi
#     bash deploy.sh pi@crab.local robot       ... or to another folder there
#     bash deploy.sh --restart pi@crab.local   ... and then restart the robot program, if it is running
#     bash deploy.sh --to /some/folder         to a folder on this computer instead
# Without --restart a running robot program is left alone and keeps the old code, because restarting it
# makes a standing robot sit down and go limp. So look first: restart only when the robot is resting.
# The robot's own settings, local.toml and calibration.json, are never copied and never touched on the
# Pi. Nothing is ever removed on the Pi either: a file deleted here stays there.
set -euo pipefail
cd "$(dirname "$0")"

usage() {
  echo "deploy.sh: give the Pi's address, for example:  bash deploy.sh pi@crab.local" >&2
  exit 2
}

restart=no
words=()
for word in "$@"; do
  if [ "$word" = "--restart" ]; then restart=yes; else words+=("$word"); fi
done
set -- ${words[@]+"${words[@]}"}

if [ "${1:-}" = "--to" ]; then
  [ $# -eq 2 ] && [ -n "$2" ] && [ "$restart" = no ] || usage
  pi=""
  mkdir -p "$2"
  target="$2/"
else
  [ $# -ge 1 ] && [ $# -le 2 ] || usage
  for word in "$@"; do
    case "$word" in ""|-*) usage;; esac
  done
  pi="$1"
  target="$pi:${2:-crab-robot}/"
fi

# -c: compare files by what is in them, not by size and time, so that a changed file is never skipped.
rsync -ac --exclude local.toml --exclude calibration.json --exclude __pycache__ --exclude .pytest_cache \
      --exclude node_modules ./ "$target"
echo "Copied to $target"
[ -n "$pi" ] || exit 0

# "Running", not "switched on": while it is switched on but stopped, a bench command may be holding a
# pose, and starting the program would let go of it.
not_running="The robot program is not running, so nothing was restarted. It uses the new code when it next starts."
if [ "$restart" = yes ]; then
  # -t gives sudo on the Pi a terminal to ask for the password in. (Raspberry Pi OS asks for one.)
  # shellcheck disable=SC2029
  ssh -t "$pi" "if systemctl is-active --quiet crab-robot; then
      sudo systemctl restart crab-robot && sleep 3 && { journalctl -u crab-robot -n 12 --no-pager || true; }
    else
      echo '$not_running'
    fi" && exit
  failed=$?
  echo "deploy.sh: the code was copied, but the restart failed or could not be confirmed. The lines above say why." >&2
  echo "If sudo could not ask for your password, run this in your own terminal." >&2
  exit "$failed"
fi
state=$(ssh "$pi" 'systemctl is-active crab-robot || true')     # a lost connection ends this script here
if [ "$state" = active ]; then
  echo "The robot program was not restarted: it still runs the old code (the phone's page is already the new one)."
  echo "Restarting makes a standing robot sit down and go limp. When the app says \"resting\", restart it with:"
  printf '    bash %q --restart' "$0"
  printf ' %q' "$@"
  echo
else
  echo "$not_running"
fi
