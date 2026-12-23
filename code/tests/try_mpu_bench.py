"""Try bench/mpu_bench.py without a Pi: every step of it, in real time, against test_mpu.py's stand-in chip.

    uv run --no-project --python 3.11 --with pytest --with aiohttp --with pillow python tests/try_mpu_bench.py

Under a minute, so it is not one of the tests: run it before the bench if the script or the program has changed.
It works in copies in a temporary folder. The times it prints say nothing about the Pi: here the bus answers at
once, and the loop's timing is looked at every 2 s instead of every 20.
(The script also runs this same file inside the program, as its --prelude: that puts the stand-ins in place.)
"""
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ME = Path(__file__).resolve()
MOUNTING = ["-y", "+x", "+z"]           # how this pretend chip sits: `axes` has to find it
OFF = (1.5, -0.7)                       # and how far from level the pretend board lies, in degrees


def stand_ins():
    sys.path.insert(0, str(Path.cwd() / "tests"))
    import crab.__main__ as cli
    import crab.controller as controller
    from crab.hardware import pi
    from test_hardware_pi import FakeBus
    from test_mpu import FakeMpu, turned
    controller.LOOP_LINE_S = 2.0
    pose, reset = Path("bench-mpu/pose.json"), Path("bench-mpu/reset-now")

    class Chip(FakeMpu):
        def _sample(self):
            try:
                pitch, roll = json.loads(pose.read_text())
            except (OSError, ValueError):
                pitch = roll = 0.0
            p, r = math.radians(pitch + OFF[0]), math.radians(roll + OFF[1])
            self.pull = turned(MOUNTING, (-math.sin(p), math.cos(p) * math.sin(r), math.cos(p) * math.cos(r)))
            super()._sample()
    bus = FakeBus()
    chip = bus.chips[0x68] = Chip(time.monotonic)
    bus.dead.add(0x69)
    bus.chips[0x48].counts, bus.chips[0x48].selected = {0: 134, 4: 136}, 0
    plain = bus.write_read

    def write_read(address, data, n):
        if address == 0x68 and reset.exists():
            reset.unlink()
            chip.power_on()
        return plain(address, data, n)
    bus.write_read = write_read
    pi.LinuxI2C = lambda number: bus
    there = Path.exists
    cli.Path.exists = lambda self: str(self).startswith("/dev/i2c-") or there(self)


def folder(where):
    subprocess.run(["bash", str(ME.parents[1] / "deploy.sh"), "--to", str(where)], check=True, capture_output=True)
    (where / "local.toml").write_text('[server]\npin = ""\n')
    (where / "bench-mpu").mkdir()


def bench(where, *what, **more):
    return subprocess.Popen([sys.executable, "bench/mpu_bench.py", *what, "--s2-is-off", "--test-card",
                             "--prelude", str(ME)], cwd=where, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True, **more)


def watch_the_video(stop):
    while not stop.is_set():
        try:
            with urllib.request.urlopen("http://127.0.0.1:8081/video.mjpg", timeout=5) as video:
                while not stop.is_set() and video.read(4096):
                    pass
        except OSError:
            time.sleep(0.3)


def by_hand(where, out):
    """The owner's part: poses set in a file, and what the owner would type."""
    def hold(pitch, roll):
        (where / "bench-mpu" / "pose.tmp").write_text(json.dumps([pitch, roll]))
        os.replace(where / "bench-mpu" / "pose.tmp", where / "bench-mpu" / "pose.json")
    p = bench(where, "axes", stdin=subprocess.PIPE)
    for pose in ((0, 0), (20, 0), (0, 20)):
        hold(*pose)
        p.stdin.write("\n")
        p.stdin.flush()
        time.sleep(2.5)                 # it reads for a good second after Enter
    out.append(p.communicate(timeout=20)[0])
    hold(0, 0)
    p = bench(where, "tilt", stdin=subprocess.PIPE)
    time.sleep(1.5)
    far = [way * d for way in (1, -1) for d in (10, 20, 30)]
    for pose in [(0, 0)] + [(d, 0) for d in far] + [(0, d) for d in far]:
        hold(*pose)
        time.sleep(2.2)                 # longer than the 2 s that count before each note
        p.stdin.write("{} {}\n".format(*pose))
        p.stdin.flush()
        time.sleep(0.1)
    os.killpg(p.pid, signal.SIGINT)     # Ctrl+C
    out.append(p.communicate(timeout=20)[0])
    sys.path[:0] = [str(where), str(where / "tests")]
    from test_mpu import by_the_phone
    short = json.loads((where / "bench-mpu" / "mpu_on_a_pi.json").read_text())
    (_, level), *rest = by_the_phone(short)
    worst = max(abs(o - z - ph) for phone, ours in rest for ph, o, z in zip(phone, ours, level))
    out.append(f"{'PASS' if worst <= 2 else 'FAIL'}  mpu_on_a_pi.json through the tests' own replay: "
               f"at most {worst:.1f} degrees off\n")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp) / "crab-sensors", Path(tmp) / "by-hand"
        for where in (a, b):
            folder(where)
        said, stop = [], threading.Event()
        threading.Thread(target=watch_the_video, args=(stop,), daemon=True).start()
        hands = threading.Thread(target=by_hand, args=(b, said))
        hands.start()
        first = bench(a, "hands-off", "--traffic-seconds", "5").communicate(timeout=120)[0]
        hands.join()
        stop.set()
    text = first + "".join(said)
    print("\n".join(line for line in text.splitlines() if " s   motion sensor" not in line))
    rows = [line for line in text.splitlines() if line.startswith(("PASS", "FAIL"))]
    good = len(rows) == 8 and all(row.startswith("PASS") for row in rows)
    print(f"\n{'The script works here' if good else 'NOT all right'}: {sum(r.startswith('PASS') for r in rows)} of "
          f"{len(rows)} rows passed, 8 expected")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
else:
    stand_ins()
