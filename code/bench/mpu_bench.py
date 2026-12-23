"""The motion sensor's bench checks (sensors.md, "Checked on the real board this week"): one line per row of
its tables, PASS or FAIL with the numbers.

  python3 bench/mpu_bench.py hands-off --s2-is-off    about 7 minutes; a phone has to show the video
  python3 bench/mpu_bench.py axes --s2-is-off         somebody tilts the board 3 times, 1 minute
  python3 bench/mpu_bench.py tilt --s2-is-off         13 poses beside a phone's level, 10 minutes

On the Pi, from ~/crab-sensors (never ~/crab-robot), with switch S2 (LOAD) off, nothing standing on its legs and
the robot program stopped. ~/crab-sensors/local.toml needs the [server] lines with the PIN from ~/crab-robot.
It powers no servo and claims no pin. All it tells a servo board is "no signal" (`traffic`).

hands-off is check, no-reading, loop and traffic, in that order; each can also be run by itself. `loop` waits up
to 5 minutes for a phone to show the video at http://<the Pi's name>.local:8081, once with the sensors off and
once with them on (the page comes back by itself). No phone, no result: without the video the timing would flatter.

`tilt` records with `sense --record` and cuts mpu_on_a_pi.json from it, which becomes tests/data/mpu_on_a_pi.json:
the 20 s lying still before the first note, and 2.5 s before each note. Everything it writes is in
~/crab-sensors/bench-mpu/. The .toml files there hold the PIN: they stay on the Pi.

To try it without a Pi: tests/try_mpu_bench.py.
"""
import argparse
import asyncio
import fcntl
import json
import math
import os
import re
import signal
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

LOCAL = HERE / "local.toml"
OUT = HERE / "bench-mpu"
PORT = 8081
AXES = OUT / "axes.json"

# Starts the program's own command line with settings from a file of ours instead of local.toml, prints the
# loop's timing three times a minute instead of once, and says when somebody watches the video.
LAUNCH = """
import sys, runpy
from pathlib import Path
prelude, settings = sys.argv[1:3]
import crab.__main__ as cli, crab.controller as controller, crab.camera as camera
cli.LOCAL_CONFIG = Path(settings)
controller.LOOP_LINE_S = 20.0
def telling(kind):
    was = kind.add_viewer
    def add_viewer(self, *a, **k):
        print("bench: a video viewer is here", file=sys.stderr, flush=True)
        return was(self, *a, **k)
    kind.add_viewer = add_viewer
    left = kind.remove_viewer
    def remove_viewer(self, *a, **k):
        print("bench: a video viewer left", file=sys.stderr, flush=True)
        return left(self, *a, **k)
    kind.remove_viewer = remove_viewer
for kind in [c for c in vars(camera).values() if isinstance(c, type) and "add_viewer" in vars(c)]:
    telling(kind)
if prelude: runpy.run_path(prelude)
sys.exit(cli.main(sys.argv[3:]))
"""

results = []


def say(row, ok, text):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {row}: {text}", flush=True)
    return ok


# ---------------------------------------------------------------- the program, with settings of our own

def toml_value(value):
    if isinstance(value, dict):
        return "{" + ", ".join(f"{json.dumps(k)} = {toml_value(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(map(toml_value, value)) + "]"
    return json.dumps(value, ensure_ascii=False)


def settings(name, **tables):
    """This folder's local.toml with these tables changed, written to a file of ours. -> its path"""
    cfg = tomllib.loads(LOCAL.read_text()) if LOCAL.exists() else {}
    sensors = cfg.setdefault("sensors", {})
    sensors.setdefault("range", {})["enabled"] = False      # part 3's own checks switch that one on
    if AXES.exists():
        sensors.setdefault("imu", {})["axes"] = json.loads(AXES.read_text())
    for path, values in tables.items():
        table = cfg
        for key in path.split("__"):
            table = table.setdefault(key, {})
        table.update(values)
    path = OUT / f"{name}.toml"
    path.write_text("".join(f"{json.dumps(k)} = {toml_value(v)}\n" for k, v in cfg.items()))
    return path


def command(path, *argv):
    return [sys.executable, "-c", LAUNCH, a.prelude or "", str(path), *argv]


def run(path, *argv, **more):
    """One of the program's commands, from start to end."""
    return subprocess.run(command(path, *argv), cwd=HERE, text=True, **more)


class Program:
    """The robot program with a pretend body and the board's real motion sensor, its log, and its state."""

    def __init__(self, name, path):
        self.lines, self.tilts, self.stop = [], [], False
        camera = [] if a.test_card else ["--real-camera"]
        self.log = open(OUT / f"{name}.log", "w", buffering=1)
        self.p = subprocess.Popen(command(path, "--sim", "--real-sensors", *camera, "--no-pad", "--port", str(PORT)),
                                  stderr=subprocess.STDOUT, stdout=subprocess.PIPE, text=True, cwd=HERE)
        threading.Thread(target=self._listen, daemon=True).start()
        self.pin = str(tomllib.loads(Path(path).read_text()).get("server", {}).get("pin", ""))
        threading.Thread(target=lambda: asyncio.run(self._state()), daemon=True).start()

    def _listen(self):
        for line in self.p.stdout:
            self.lines.append((time.monotonic(), line.rstrip()))
            self.log.write(f"{time.strftime('%H:%M:%S')} {line}")

    async def _state(self):
        import aiohttp
        base = f"http://127.0.0.1:{PORT}"
        while not self.stop:
            try:
                async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as s:
                    if self.pin:
                        async with s.post(base + "/api/login", json={"pin": self.pin}):
                            pass
                    async with s.ws_connect(base + "/ws") as ws:
                        async for m in ws:
                            state = json.loads(m.data)
                            if state.get("t") == "state":
                                self.tilts.append((time.monotonic(), state.get("sense")))
            except Exception:
                await asyncio.sleep(0.5)

    def said(self, text, since=0.0):
        return [(t, line) for t, line in list(self.lines) if text in line and t >= since]

    def wait(self, what, seconds, note=None):
        """Until what() is true. -> what it gave, or None after this many seconds."""
        end = time.monotonic() + seconds
        if note:
            print(note, flush=True)
        while time.monotonic() < end and self.p.poll() is None:
            got = what()
            if got:
                return got
            time.sleep(0.05)
        return None

    def end(self):
        self.stop = True
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(20)
            except subprocess.TimeoutExpired:
                self.p.kill()
        self.log.close()


LOOP = re.compile(r"loop: (\d+) updates in (\d+) s, work ([\d.]+) ms on average and ([\d.]+) ms at most, "
                  r"(\d+) started over (\d+) ms late, "
                  r"sensors (?:none|([\d.]+) ms on average and ([\d.]+) ms at most), (\d+) sensor rests, "
                  r"(\d+) failed servo")


def minute(lines):
    """Three lines of 20 s as one: (updates, mean work, longest work, late, mean in the sensors, longest, rests)."""
    rows = [[float(v or 0) for v in LOOP.search(line).groups()] for _, line in lines]
    n = sum(r[0] for r in rows)
    return (int(n), sum(r[0] * r[2] for r in rows) / n, max(r[3] for r in rows), int(sum(r[4] for r in rows)),
            sum(r[0] * r[6] for r in rows) / n, max(r[7] for r in rows), int(sum(r[8] for r in rows)))


def told(m):
    return (f"{m[0]} updates, work {m[1]:.2f} ms on average and {m[2]:.2f} at most, {m[3]} late, "
            f"sensors {m[4]:.2f} and {m[5]:.2f} ms, {m[6]} rests")


# ---------------------------------------------------------------- hands off

def check():
    done = run(settings("check", sensors__imu={"enabled": True}), "check", capture_output=True)
    (OUT / "check.log").write_text(done.stdout + done.stderr)
    found = done.stdout.split("motion sensor: ")
    print("\n".join("      " + line.strip() for line in found[-1].splitlines()[:4]))
    say("The chips answer", len(found) == 2 and found[1].startswith("MPU-6500 at 0x68"),
        "see the lines above; all of it is in check.log")


def quiet_line(name, **imu):
    """One line of the loop's timing with nobody watching the video. -> (the program, ended; the line)"""
    p = Program(name, settings(name, sensors__imu=imu, control={"time_loop": True}))
    try:
        return p, p.wait(lambda: p.said("loop: "), 40)
    finally:
        p.end()


def no_reading():
    p, line = quiet_line("no-reading", enabled=True, address=0x69)
    without, plain = quiet_line("no-reading-off", enabled=False)
    shown = [s for _, s in p.tilts[5:]]
    rests = p.said("Resting it")
    ok = bool(line and rests and shown and all(s == {"tilt": None} for s in shown))
    if line and plain:
        on, off = minute(line[:1]), minute(plain[:1])
        print("      sensors off:    " + told(off) + "\n      sensor missing: " + told(on))
        same = on[1] - off[1] < 0.5 and on[3] - off[3] <= 2 * math.sqrt(on[3] + off[3])
    else:
        same = False
    say("No reading", ok and same, f"{len(shown)} states, none with a tilt: {ok}; the loop as with the sensors off "
        f"(mean within 0.5 ms, no more late updates): {same}; the log: {rests[0][1] if rests else 'no rest'}")


def a_minute(name, enabled, then=None):
    p = Program(name, settings(name, sensors__imu={"enabled": enabled}, control={"time_loop": True}))
    try:
        seen = p.wait(lambda: p.said("a video viewer is here"), 300,
                      f"  {name}: open http://<the Pi's name>.local:{PORT} on the phone and let the video play...")
        if not seen:
            return None
        # the first line after the viewer came began before it did, so it doesn't count
        got = p.wait(lambda: (lambda lines: len(lines) >= 4 and lines)(p.said("loop: ", seen[0][0])), 100)
        if p.said("camera did not start") or p.said("a video viewer left", seen[0][0]):
            print(f"      {name}: the video did not play all the time, so this doesn't count")
            return None
        if then:
            then(p)
        return got and minute(got[1:4])
    finally:
        p.end()


def loop():
    off = a_minute("sensors-off", False)
    on = a_minute("sensors-on", True, then=resets) if off else None
    if not (off and on):
        say("The loop, with and without", False,
            "no result: the video did not play on a phone all the time, or the program ended (see the logs)")
        return
    print("      off: " + told(off) + "\n      on:  " + told(on))
    more = on[1] - off[1]
    # "No more late updates than without", with room for chance: two counts of the same thing differ by about
    # the root of their sum, so up to twice that says nothing.
    chance = 2 * math.sqrt(on[3] + off[3])
    say("The loop, with and without", more < 1.0 and on[3] - off[3] <= chance and on[6] == 0,
        f"mean work time {more:+.2f} ms (limit 1); late updates {off[3]} without, {on[3]} with "
        f"(chance alone: up to {chance:.0f} more)")


def resets(p):
    """While it runs: tell the chip to reset itself, as `i2cset -y 1 0x68 0x6B 0x80` does."""
    if not a.prelude:
        fd = os.open("/dev/i2c-1", os.O_RDWR)
        fcntl.ioctl(fd, 0x0703, 0x68)
        os.write(fd, bytes((0x6B, 0x80)))
        os.close(fd)
    else:
        Path(OUT / "reset-now").touch()
    at = time.monotonic()
    gone = p.wait(lambda: [t for t, s in p.tilts if t > at and s == {"tilt": None}], 5)
    back = gone and p.wait(lambda: [t for t, s in p.tilts if t > gone[0] and s and s["tilt"]], 10)
    why = p.said("Resting it", at)
    # The screen keeps the last good tilt for 0.5 s, so it can say "no reading" up to 1.5 s after the reset
    say("A chip that resets", bool(gone and back and why and "lost its settings" in why[0][1]),
        f"noticed after {why[0][0] - at:.2f} s, no tilt on the screen after {gone[0] - at:.2f} s, numbers again after "
        f"{back[0] - at:.2f} s; the log: {why[0][1]}" if gone and back and why else
        "not noticed, or it did not come back (sensors-on.log)")


def traffic():
    print(f"  traffic: {a.traffic_seconds} s...", flush=True)
    done = run(settings("traffic", sensors__imu={"enabled": True}), "sense", "--seconds", str(a.traffic_seconds),
               "--board-traffic", capture_output=True)
    (OUT / "traffic.log").write_text(done.stdout + done.stderr)
    last = (done.stdout + done.stderr).strip().splitlines()[-1:] or ["it said nothing"]
    counted = re.search(r"^(\d+) updates: ", last[0])
    enough = bool(counted) and int(counted.group(1)) >= 50 * 120
    say("Both kinds of bus traffic", done.returncode == 0 and (enough or bool(a.prelude)),
        last[0] + ("" if enough else "  (fewer than the 6,000 updates this check needs)"))


# ---------------------------------------------------------------- with the owner's hands

def pull():
    """The mean pull over a second, in g, along the chip's own axes."""
    code = ("import json,sys,time,tomllib\n"
            "from crab.model import RobotModel\n"
            "import runpy\n"
            "from crab.hardware import pi\n"
            "if sys.argv[1]: runpy.run_path(sys.argv[1])\n"
            "from crab.hardware.mpu import Mpu\n"
            "s = dict(RobotModel.load(None, local=None, calibration=None).sensors['imu'], axes=['+x','+y','+z'])\n"
            "m = Mpu(s, pi.LinuxI2C(1), time.monotonic); rows = []\n"
            "while len(rows) < 50:\n"
            "    time.sleep(0.02); r = m.read(); rows += [r['raw'][:3]] if r else []\n"
            "print(json.dumps([sum(c) / 50 * s['accel_range_g'] / 32768 for c in zip(*rows)]))\n")
    done = subprocess.run([sys.executable, "-c", code, a.prelude or ""], cwd=HERE, capture_output=True, text=True)
    if done.returncode:
        sys.exit("could not read the motion sensor:\n" + done.stderr[-600:])
    return json.loads(done.stdout)


def which_axis(flat, front, right):
    """The `axes` entry from three poses: flat, front edge lowered, right edge lowered. Standing still, a body axis
    that points up feels +1 g. Lowering the front turns the body's +x down (its pull falls), lowering the right
    side turns +y up (its pull rises)."""
    up = max(range(3), key=lambda i: abs(flat[i]))
    if abs(flat[up]) < 0.9:
        raise ValueError(f"lying flat, no chip axis points straight up or down: {flat}")
    axes = {"z": (up, 1 if flat[up] > 0 else -1)}
    for body, pose, sense in (("x", front, -1), ("y", right, 1)):
        moved = {i: pose[i] - flat[i] for i in range(3) if i != up}
        i = max(moved, key=lambda i: abs(moved[i]))
        other = next(j for j in moved if j != i)
        if abs(moved[i]) < 0.15 or abs(moved[other]) > 0.5 * abs(moved[i]):
            raise ValueError(f"tilt it further, about 20 degrees, and only over that one edge (it moved by {moved})")
        axes[body] = (i, sense if moved[i] > 0 else -sense)
    entry = [("+" if axes[b][1] > 0 else "-") + "xyz"[axes[b][0]] for b in "xyz"]
    from crab.hardware.mpu import mounting
    mounting(entry)                                 # raises if it is a mirror image: a pose was mixed up
    return entry


def axes():
    AXES.unlink(missing_ok=True)
    print("Front = the side the head and camera are on. Right = the robot's own right, as it looks ahead.")
    poses = []
    for text in ("Lay the board flat and let go of it", "Lower its FRONT edge about 20 degrees and hold it still",
                 "Flat again, then lower its RIGHT edge about 20 degrees and hold it still"):
        input(f"{text}. Then press Enter: ")
        poses.append(pull())
        print("      pull along the chip's x, y, z: " + "  ".join(f"{v:+.2f} g" for v in poses[-1]))
    try:
        entry = which_axis(*poses)
    except (ValueError, RuntimeError) as e:
        say("Which chip axis is which", False, f"{e}. Do it again")
        return
    AXES.write_text(json.dumps(entry))
    say("Which chip axis is which", True,
        f"axes = {json.dumps(entry)}   <- for [sensors.imu] in the robot file (kept in bench-mpu/axes.json)")
    print("      Then look at the app: front lowered says ↓, right side lowered says →.")


def tilt():
    if not AXES.exists():
        sys.exit("first: python3 bench/mpu_bench.py axes --s2-is-off")
    full = OUT / time.strftime("tilt-%Y%m%d-%H%M%S.json")
    print("Tape the board and a phone to one stiff sheet. Open the phone's level.\n"
          "For each pose: hold it still for 3 seconds, then type the phone's two angles and press Enter, as\n"
          "    <nose> <side>        nose down is +, nose up is -;  right side down is +, left side down is -\n"
          "First level:  0 0   (or what the phone says). Leave it lying for 20 seconds before that one.\n"
          "Then the nose at about 10, 20, 30, -10, -20, -30 and the side the same, for example:  20 0\n"
          "Ctrl+C when all 13 are typed.")
    signal.signal(signal.SIGINT, lambda *_: None)       # Ctrl+C ends the recording, not this script
    run(settings("tilt", sensors__imu={"enabled": True}), "sense", "--record", str(full))
    if full.exists():
        compare(full)


def compare(full, still_s=2.0):
    """The table for the pull request, and the short file for code/tests/data/."""
    data = json.loads(Path(full).read_text())
    rows, notes = data["readings"]["imu"], []
    for t, note in data["notes"]:
        try:
            pitch, roll = (float(v) for v in note.replace(",", " ").split())
        except ValueError:
            print(f"      left out, not two angles: {note!r}")
            continue
        still = [r["accel"] for r in rows if t - still_s <= r["t"] <= t]
        if still:
            x, y, z = (sum(v) / len(still) for v in zip(*still))
            notes.append((t, pitch, roll, math.degrees(math.atan2(-x, math.hypot(y, z))),
                          math.degrees(math.atan2(y, z))))
    if not notes:
        say("Tilt against a known angle", False, "no pose was typed")
        return
    _, p0, r0, ours_p0, ours_r0 = notes[0]
    worst = 0.0
    print("      phone nose, side | sensor nose, side | off by   (after taking off the first, level pose)")
    for t, pitch, roll, ours_p, ours_r in notes:
        off = (ours_p - ours_p0) - (pitch - p0), (ours_r - ours_r0) - (roll - r0)
        worst = max(worst, *map(abs, off))
        print(f"      {pitch:+6.1f} {roll:+6.1f}    | {ours_p:+6.1f} {ours_r:+6.1f}    | {off[0]:+5.1f} {off[1]:+5.1f}")
    # Near level a wrong scale or a wrong sign is off by next to nothing, so the far poses have to be there
    far = all(max(way * pose[side] for pose in notes) >= 25 for side in (1, 2) for way in (1, -1))
    say("Tilt against a known angle", worst <= 2.0 and len(notes) >= 13 and far,
        f"{len(notes)} poses, at most {worst:.1f} degrees off (limit 2)"
        + ("" if far else "; it needs about 30 degrees each way, nose and side"))
    first = notes[0][0]
    kept = [{"t": r["t"], "raw": r["raw"]} for r in rows
            if first - 20 <= r["t"] <= first or any(t - 2.5 <= r["t"] <= t for t, *_ in notes)]
    short = OUT / "mpu_on_a_pi.json"
    short.write_text(json.dumps({
        "what": "this robot's MPU-6500, by `sense --record`: 20 s lying still, then 2.5 s before each note",
        "settings": data["settings"], "notes": [[t, f"{p:g} {r:g}"] for t, p, r, *_ in notes],
        "readings": {"imu": kept}}) + "\n")
    print(f"      for code/tests/data/: {short} ({len(kept)} readings, {short.stat().st_size // 1000} kB)")


# ---------------------------------------------------------------- which of them

def main(argv=None):
    global a
    a = parser.parse_args(argv)
    if not a.s2_is_off:
        sys.exit("Look at switch S2 (LOAD): it has to be off. Then add --s2-is-off.")
    if HERE.name == "crab-robot":
        sys.exit("Run this from ~/crab-sensors, not from the robot's own folder.")
    if not a.prelude and subprocess.run(["systemctl", "is-active", "--quiet", "crab-robot"]).returncode == 0:
        sys.exit("The robot program is running. Stop it first (from bench step 9 on: only with the owner's go).")
    OUT.mkdir(exist_ok=True)
    results.clear()
    began = time.monotonic()
    for step in {"hands-off": (check, no_reading, loop, traffic), "check": (check,), "no-reading": (no_reading,),
                 "loop": (loop,), "traffic": (traffic,), "axes": (axes,), "tilt": (tilt,)}[a.what]:
        step()
    print(f"{sum(results)} of {len(results)} passed, {(time.monotonic() - began) / 60:.1f} minutes. Logs: {OUT}")
    return 0 if results and all(results) else 1


parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("what", choices=["hands-off", "check", "no-reading", "loop", "traffic", "axes", "tilt"])
parser.add_argument("--s2-is-off", action="store_true", help="you have looked at the switch")
parser.add_argument("--traffic-seconds", type=int, default=120)
parser.add_argument("--test-card", action="store_true", help="for trying this script: not the real camera, so no timing")
parser.add_argument("--prelude", help="for trying this script without a Pi: a file that puts stand-ins in place")
if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)     # so that the prompts come in time over ssh too
    sys.exit(main())
