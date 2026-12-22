#!/bin/bash
# Copy this folder to the robot's Pi, then restart the robot program there if it is switched on.
# Run it on your computer:
#     bash deploy.sh pi@crab.local             to the folder ~/crab-robot on the Pi
#     bash deploy.sh pi@crab.local robot       ... or to another folder there
#     bash deploy.sh --to /some/folder         to a folder on this computer instead; restarts nothing
# The robot's own settings, local.toml and calibration.json, are never copied and never touched on the
# Pi. Nothing is ever removed on the Pi either: a file deleted here stays there.
set -euo pipefail
cd "$(dirname "$0")"

if [ "${1:-}" = "--to" ] && [ -n "${2:-}" ]; then
  pi=""
  mkdir -p "$2"
  target="$2/"
elif [ -n "${1:-}" ] && [ "${1#-}" = "$1" ]; then
  pi="$1"
  target="$pi:${2:-crab-robot}/"
else
  echo "deploy.sh: give the Pi's address, for example:  bash deploy.sh pi@crab.local" >&2
  exit 2
fi

# -c: compare files by what is in them, not by size and time, so that a changed file is never skipped.
rsync -ac --exclude local.toml --exclude calibration.json --exclude __pycache__ --exclude .pytest_cache \
      --exclude node_modules ./ "$target"
echo "Copied to $target"
[ -n "$pi" ] || exit 0

# shellcheck disable=SC2029
ssh "$pi" '
  if systemctl is-enabled --quiet crab-robot 2>/dev/null; then
    sudo systemctl restart crab-robot && sleep 3 && journalctl -u crab-robot -n 12 --no-pager
  else
    echo "The robot program is not switched on yet (bench-test.md step 9), so nothing was restarted."
  fi'
