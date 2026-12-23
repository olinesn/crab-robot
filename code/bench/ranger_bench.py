"""The ultrasonic sensor's bench checks (sensors.md, "Checked on the real board this week").

  python3 bench/ranger_bench.py meter 1000 1800    first: the two multimeter readings, in ohms, R1 then R2
  python3 bench/ranger_bench.py hands-off          the chips, the loop with the sensor off and on, no reading
  python3 bench/ranger_bench.py distance 50        100 pings at a thing 50 cm away by the tape
  python3 bench/ranger_bench.py poorly 118         100 pings at a thing it hears poorly
  python3 bench/ranger_bench.py open               100 pings into open space: how long the echo lasts

On the Pi, from ~/crab-sensors (never ~/crab-robot), with switch S2 (LOAD) off and the robot program
stopped. It powers no servo and sends none a signal.

R1 is from the board's ECHO pin to pin 15 of the Pi's header, R2 from pin 15 to ground, everything off and
the sensor unplugged. Until `meter` has found them safe, no other command runs.

distance, poorly and open add to ranger_on_a_pi.json, which becomes tests/data/ranger_on_a_pi.json:
  {"settings": the driver's, "runs": [{"kind": "distance", "true_cm": 50.0, "pings": 100, "readings": [...]}]}
Each reading is whole, as the driver gave it, with its `raw` times. More pings than readings: the rest had no
answer at all.
"""
import contextlib
import json
import os
import re
import signal
import statistics
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

LOCAL = HERE / "local.toml"
METER = Path.home() / "ranger-meter.json"       # not in this folder, which deploy.sh copies: it is about one board
RECORDING = HERE / "ranger_on_a_pi.json"
UNUSED_PIN = 26             # a header pin that nothing on this robot uses, as far as is known
R1_OHM = 100, 100_000       # less is a plain wire. More is no plain resistor: a chip may be there, which can put out 5 V
MOST_R2_OVER_R1 = 1.9       # 5 V x R2 / (R1 + R2) is then about 3.3 V or less
LOOP_LINE = re.compile(r"loop: \d+ updates")


def toml_value(value):
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k} = {toml_value(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(map(toml_value, value)) + "]"
    return json.dumps(value)


def toml(table, name=""):
    """A dict as TOML text: enough for a local.toml."""
    plain = {k: v for k, v in table.items() if not isinstance(v, dict)}
    out = ([f"[{name}]"] if name and plain else []) + [f"{k} = {toml_value(v)}" for k, v in plain.items()]
    for key, value in table.items():
        if isinstance(value, dict):
            out += ["", toml(value, f"{name}.{key}" if name else key)]
    return "\n".join(out)


@contextlib.contextmanager
def settings(**ranger):
    """This folder's local.toml with these [sensors.range] settings, the motion sensor off and the loop
    timing itself. Put back as it was at the end."""
    before = LOCAL.read_text() if LOCAL.exists() else None
    mine = tomllib.loads(before or "")
    mine.setdefault("control", {})["time_loop"] = True
    mine.setdefault("sensors", {}).setdefault("range", {}).update(ranger)
    mine["sensors"].setdefault("imu", {})["enabled"] = False
    LOCAL.write_text(toml(mine) + "\n")
    try:
        yield
    finally:
        if before is None:
            LOCAL.unlink()
        else:
            LOCAL.write_text(before)


def crab(*words):
    return [sys.executable, "-m", "crab", *words]


def loop_line(title):
    """Run the pretend body with the real sensors and camera until its loop has timed a minute with the phone on.
    -> the line. Its first minute doesn't count: it began before anyone could have opened the page."""
    print(f"\n== {title}")
    print("Within a minute: open http://<the Pi's name>.local:8081 on a phone and see the video play.")
    run = subprocess.Popen(crab("--sim", "--real-sensors", "--real-camera", "--port", "8081", "--no-pad"),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True, cwd=HERE)
    lines, seen, counted = [], 0, None
    late = threading.Timer(260, lambda: os.killpg(run.pid, signal.SIGINT))      # never wait for ever
    late.start()
    try:
        for line in run.stdout:
            lines.append(line.rstrip())
            if LOOP_LINE.search(line):
                seen += 1
                if seen == 2:
                    counted = line.strip()
                    break
                print("    the minute that counts starts now: the video has to be playing until the next question")
                continue
            if "sensor" in line or "rror" in line:
                print("   ", line.rstrip())
    finally:
        late.cancel()
        with contextlib.suppress(OSError):         # it has ended by itself
            os.killpg(run.pid, signal.SIGINT)
        try:
            run.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            run.kill()
    print("  ", counted or "NO LOOP LINE THAT COUNTS. Its last lines:\n    " + "\n    ".join(lines[-8:]))
    said = input("Was the video playing on the phone for the whole minute that counts, and what did the 'ahead' line read? ")
    return {"line": counted, "seen": said}


def ranger_settings():
    from crab.model import RobotModel
    return {**RobotModel.load(local=None, calibration=None).sensors["range"], "enabled": True}


def pings(wanted, busy=False, clock=time.monotonic, sleep=time.sleep, pins=None):
    """Read the driver as the loop does until it has sent this many pings, at least one a second. -> what came
    back. The clock and the pins are the driver's, for the tests."""
    from crab.hardware.ranger import Ranger
    stop = threading.Event()

    def spin():
        x = 0
        while not stop.is_set():
            x += 1
    mine, ranger = ranger_settings(), None
    seen, took = {}, []
    try:
        ranger = Ranger(mine, None, clock, pins)
        if busy:
            threading.Thread(target=spin, daemon=True).start()
        due, more = clock(), 0
        while more < 4:                         # some updates more, for the last ping's echo (no new ping yet)
            t0 = time.perf_counter()
            reading = ranger.read()
            took.append(1000 * (time.perf_counter() - t0))
            if reading is not None:
                seen[reading["t"]] = reading
            if ranger.pings >= wanted:
                more += 1
            due = max(due + 0.02, clock())
            sleep(max(0.0, due - clock()))
        sent, why = ranger.pings, ranger.why
    finally:
        stop.set()
        if ranger is not None:
            ranger.close()
    return {"settings": mine, "pings": sent, "readings": list(seen.values()), "why": why, "took_ms": sorted(took)}


def report(kind, true_cm, wanted=100, **stand_ins):
    got = pings(wanted, **stand_ins)
    heard = [r["cm"] for r in got["readings"] if r["state"] == "ok"]
    silent = [(r["raw"][2] - r["raw"][1]) / 1e6 for r in got["readings"] if r["state"] == "no_echo"]
    print(f"{got['pings']} pings: {len(heard)} heard, {len(silent)} no echo, "
          f"{got['pings'] - len(got['readings'])} with no answer at all (one may be the last ping, still under way)"
          + (f". At the end: {got['why']}" if got["why"] else ""))
    if heard:
        middle = statistics.median(heard)
        print(f"  heard: {min(heard):.1f} to {max(heard):.1f} cm, {middle:.1f} in the middle")
        if true_cm:
            limit = max(1.0, 0.03 * true_cm)
            print(f"  by the tape {true_cm:g} cm: off by {middle - true_cm:+.1f} cm (limit {limit:.1f}) "
                  f"{'PASS' if abs(middle - true_cm) <= limit else 'FAIL'}; "
                  f"{sum(abs(cm - true_cm) > 2 for cm in heard)} of {len(heard)} off by more than 2 cm, "
                  f"{sum(cm < true_cm - 2 for cm in heard)} of them too short")
    if silent:
        print(f"  with no echo, the echo line stayed high {min(silent):.1f} to {max(silent):.1f} ms, "
              f"{statistics.median(silent):.1f} in the middle")
    data = json.loads(RECORDING.read_text()) if RECORDING.exists() else {"runs": []}
    data["settings"] = got["settings"]
    data["runs"].append({"kind": kind, "true_cm": true_cm, "pings": got["pings"], "readings": got["readings"]})
    RECORDING.write_text(json.dumps(data) + "\n")
    print(f"  added to {RECORDING}")


def calls(busy, wanted=100):
    took = pings(wanted, busy)["took_ms"]
    print(f"  {'beside a busy thread' if busy else 'alone':<22} {statistics.median(took):.3f} ms in the middle, "
          f"99th {took[int(0.99 * len(took))]:.3f}, longest {took[-1]:.3f}, "
          f"over 4 ms: {sum(t > 4 for t in took)} of {len(took)} updates")


def hands_off():
    print("== the chips answer")
    with settings(enabled=True):
        subprocess.run(crab("check"), cwd=HERE)
    print("\n== what one read() of the driver costs the loop, 100 pings each")
    calls(False)
    calls(True)
    out = {}
    with settings(enabled=False):
        out["off"] = loop_line("the loop, sensor off")
    with settings(enabled=True):
        out["on"] = loop_line("the loop, sensor on")
    with settings(enabled=True, echo_pin=UNUSED_PIN):
        out["no reading"] = loop_line(f"no reading: echo pin set to {UNUSED_PIN}, where nothing is. Expect 'ahead –'")
    print("\n== to paste into the pull request")
    for name, row in out.items():
        print(f"{name}: {row['line']}\n    phone: {row['seen']}")


def is_safe(r1, r2):
    return R1_OHM[0] <= r1 <= R1_OHM[1] and 0 < r2 <= MOST_R2_OVER_R1 * r1


def meter(r1, r2):
    """Keep the readings, and say whether the echo pin is safe by them. The verdict isn't kept: ready() works
    it out again, by the limits of that day."""
    volts = 5.0 * r2 / (r1 + r2) if r1 > 0 and r2 > 0 else 5.0
    safe = is_safe(r1, r2)
    METER.write_text(json.dumps({"r1_ohm": r1, "r2_ohm": r2}) + "\n")
    print(f"R1 {r1:g} ohm, R2 {r2:g} ohm: by these the Pi's pin gets {volts:.2f} V. "
          + ("Safe: plug the sensor in, with the Pi off and unplugged." if safe else
             "NOT shown to be safe. Leave the sensor unplugged; it needs a divider, or the owner's decision."))
    return 0 if safe else 1


def ready():
    if HERE.name == "crab-robot":
        return "this is the robot's own folder. Run it from the second one, ~/crab-sensors"
    readings = json.loads(METER.read_text()) if METER.exists() else None
    if readings is None or not is_safe(readings["r1_ohm"], readings["r2_ohm"]):
        return "first the two multimeter readings: python3 bench/ranger_bench.py meter <R1> <R2>"
    if subprocess.run(["systemctl", "is-active", "--quiet", "crab-robot"]).returncode == 0:
        return "the robot program is running. Stopping it may need the owner's go (CLAUDE.md)"
    if input("Is servo switch S2 OFF? (yes) ").strip().lower() != "yes":
        return "switch S2 off first"
    return None


def main(words):
    if len(words) == 3 and words[0] == "meter":
        return meter(float(words[1]), float(words[2]))
    if not words or words[0] not in ("hands-off", "distance", "poorly", "open") or \
            len(words) != (2 if words[0] in ("distance", "poorly") else 1):
        print(__doc__)
        return 2
    wrong = ready()
    if wrong:
        print(f"Nothing was done: {wrong}.")
        return 1
    if words[0] == "hands-off":
        hands_off()
    else:
        report(words[0], float(words[1]) if len(words) == 2 else None)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
