#!/bin/bash
# Run all the tests the way the robot's Pi has them: in a folder that deploy.sh filled (so without the
# repository's documents), next to that robot's own local.toml and calibration.json. The tests must pass
# whatever those two files say, and must leave them as they are.
#     bash tests/as_on_the_robot.sh                   with python3
#     bash tests/as_on_the_robot.sh python -X dev     ... or with another Python
# CI runs this. Nothing here needs a robot.
set -euo pipefail
cd "$(dirname "$0")/.."
[ $# -gt 0 ] || set -- python3

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
bash deploy.sh --to "$work/crab-robot"
cd "$work/crab-robot"

cat > local.toml <<'TOML'
[server]
pin = "271828"

[head.pan]
sign = -1

[stance]
height_mm = 60
rest_height_mm = 28
TOML
cat > calibration.json <<'JSON'
{"source": "a robot of its own", "offsets_deg": {"RF.coxa": 2.5, "RF.femur": -3.0, "LM.tibia": 4.0}}
JSON
mkdir ../before
cp local.toml calibration.json ../before/

"$@" -m pytest -q -rs
for file in local.toml calibration.json; do
  cmp "$file" "../before/$file" || { echo "as_on_the_robot.sh: a test changed the robot's own $file" >&2; exit 1; }
done
