"""bench/mpu_bench.py, the motion sensor's bench checks: that each can fail, on what the program itself prints
and logs, because a check that always passes would hide a fault, and the tilt takes a person to record.

The whole script in real time, web server and video too: try_mpu_bench.py. Here nothing waits."""
import importlib.util
import json
import logging
import math
import re
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from crab import __main__ as cli
from crab import camera, controller
from crab.controller import Controller
from crab.hardware import SimHardware
from crab.hardware.mpu import Mpu
from crab.hardware.sensors import Sensors
from helpers import DT, Clock
from test_mpu import (ALL_WAYS, MODEL, MPU6050, MPU6500, PWR_MGMT_1, SETTINGS, board, by_the_phone, clock,  # noqa: F401
                      is_a_turn, turned)        # board and clock are fixtures
from test_sensors import loop_lines, timed

SCRIPT = Path(__file__).resolve().parents[1] / "bench" / "mpu_bench.py"
spec = importlib.util.spec_from_file_location("mpu_bench", SCRIPT)
mpu_bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mpu_bench)

PIN = "271828"


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    """~/crab-sensors on a Pi whose robot program is stopped. Nothing is written elsewhere, nothing is started."""
    here = tmp_path / "crab-sensors"
    (here / "bench-mpu").mkdir(parents=True)
    (here / "local.toml").write_text(f'[server]\npin = "{PIN}"\n')
    for name, value in {"HERE": here, "LOCAL": here / "local.toml", "OUT": here / "bench-mpu",
                        "AXES": here / "bench-mpu" / "axes.json"}.items():
        monkeypatch.setattr(mpu_bench, name, value)
    monkeypatch.setattr(mpu_bench.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=3))
    monkeypatch.setattr(mpu_bench.subprocess, "Popen", lambda *a, **k: pytest.fail("it started something"))
    mpu_bench.results.clear()
    return here


def bench(capsys, *words):
    code = mpu_bench.main([*words, "--s2-is-off"])
    return code, capsys.readouterr().out


# ---------------------------------------------------------------- when it does nothing

@pytest.mark.parametrize("trouble, says", [("S2", "switch S2"), ("folder", "robot's own folder"),
                                           ("running", "is running")])
def test_it_does_nothing_until_everything_is_as_it_should_be(trouble, says, monkeypatch, folder):
    monkeypatch.setattr(mpu_bench, "check", lambda: pytest.fail("it went on"))
    if trouble == "folder":
        monkeypatch.setattr(mpu_bench, "HERE", folder.parent / "crab-robot")
    if trouble == "running":
        monkeypatch.setattr(mpu_bench.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    with pytest.raises(SystemExit, match=says):
        mpu_bench.main(["check"] + ["--s2-is-off"] * (trouble != "S2"))


# ---------------------------------------------------------------- its settings files

def test_its_settings_are_the_folders_own_with_the_sensor_switched_on(folder):
    mine = ('[server]\npin = "27\\"18\\\\é"\n[[legs]]\nname = "a b"\nzero = [1.5, -2]\n[[legs]]\nname = "c"\n'
            '[sensors.range]\nenabled = true\necho_pin = 22\n')
    (folder / "local.toml").write_text(mine)
    mpu_bench.AXES.write_text('["-y", "+x", "+z"]')
    path = mpu_bench.settings("a name", sensors__imu={"enabled": True}, control={"time_loop": True})
    wanted = tomllib.loads(mine)
    wanted["sensors"]["range"]["enabled"] = False       # part 3's own script switches that one on
    wanted["sensors"]["imu"] = {"axes": ["-y", "+x", "+z"], "enabled": True}
    wanted["control"] = {"time_loop": True}
    assert tomllib.loads(path.read_text()) == wanted and path.parent == mpu_bench.OUT
    assert (folder / "local.toml").read_text() == mine, "the folder's own file stays as it was"


def test_git_leaves_out_the_folder_whose_files_hold_the_pin():
    assert "bench-mpu/" in (SCRIPT.parents[1] / ".gitignore").read_text().splitlines()


# ---------------------------------------------------------------- check and traffic: on what the program prints

@pytest.fixture
def program(monkeypatch, capsys, board, clock):
    """The script's `run`, but inside this process, on the stand-in board."""
    there = Path.exists
    monkeypatch.setattr(cli.Path, "exists", lambda self: str(self).startswith("/dev/i2c-") or there(self))
    monkeypatch.setattr(mpu_bench.time, "sleep", lambda s: pytest.fail("it waited"))
    monkeypatch.setattr(Mpu.check, "__defaults__", (clock, clock.sleep))
    board.chips[0x48].counts, board.chips[0x48].selected = {0: 134, 4: 136}, 0

    def run(path, *argv, **more):
        said_before = capsys.readouterr()
        monkeypatch.setattr(cli, "LOCAL_CONFIG", path)
        code = cli.main(list(argv))
        out = capsys.readouterr()
        print(said_before.out, end="")
        return SimpleNamespace(returncode=code, stdout=out.out, stderr=out.err)
    monkeypatch.setattr(mpu_bench, "run", run)
    return board


@pytest.mark.parametrize("chip, answers", [("MPU-6500", True), ("MPU-6050", False), ("none", False)])
def test_the_chips_answer(program, capsys, chip, answers):
    if chip == "none":
        program.dead.add(0x68)
    program.chips[0x68].identity = {"MPU-6050": MPU6050}.get(chip, MPU6500)
    program.chips[0x68].power_on()
    code, out = bench(capsys, "check")
    assert code == (0 if answers else 1) and ("PASS" if answers else "FAIL") + "  The chips answer" in out


@pytest.mark.parametrize("seconds, lost, passes", [(121, None, True), (60, None, False), (121, 0x68, False),
                                                   (121, 0x40, False)])
def test_both_kinds_of_bus_traffic(program, capsys, seconds, lost, passes):
    """Too few updates is no pass either; and one lost read or message in 6,000 is a fail."""
    for name in ("write", "write_read"):
        def lossy(address, *more, plain=getattr(program, name), count=[0]):
            count[0] += address == lost
            if address == lost and count[0] == 3000:
                raise OSError(121, "Remote I/O error")
            return plain(address, *more)
        if name == ("write_read" if lost == 0x68 else "write"):
            setattr(program, name, lossy)
    code, out = bench(capsys, "traffic", "--traffic-seconds", str(seconds))
    assert code == (0 if passes else 1) and " updates: " in out
    assert ("fewer than the 6,000" in out) == (seconds == 60)


# ---------------------------------------------------------------- the loop's rows: on what the program logs

class Ran(mpu_bench.Program):
    """The program after its run: its log, and what its state message said about the tilt."""

    def __init__(self, lines, tilts=()):
        self.lines, self.tilts, self.p = list(lines), list(tilts), SimpleNamespace(poll=lambda: None)

    def end(self):
        pass


@pytest.fixture
def runs(monkeypatch):
    """The runs that the script will get, by the names it gives them. Its waits cost no time."""
    clock, them = Clock(0.0), {}
    monkeypatch.setattr(mpu_bench, "time", SimpleNamespace(monotonic=clock, sleep=clock.sleep, strftime=lambda _: "now"))
    monkeypatch.setattr(mpu_bench, "Program", lambda name, path: them[name])
    return them


def the_loops_own_lines(model, caplog, monkeypatch, sensors_ms, late=0, rests=0):
    """What the real loop logs in 80 s, a line every 20, with sensors that take this long."""
    monkeypatch.setattr(controller, "LOOP_LINE_S", 20.0)
    caplog.clear()
    work = ([0.003] * 60 + [0.030]) * late              # each long one makes the next update start late
    hw, loop = timed(model, work=work, felt=sensors_ms / 1000)
    monkeypatch.setattr(type(hw), "sensor_rests", property(lambda self: rests * (loop.now > first + 30)))
    first = loop.now
    with caplog.at_level(logging.INFO):
        loop.run(81.0)
    return list(enumerate(loop_lines(caplog), start=10))


SEEN = (5.0, "bench: a video viewer is here")


@pytest.mark.parametrize("on, passes", [
    ({"sensors_ms": 0.9}, True), ({"sensors_ms": 1.2}, False), ({"sensors_ms": 0.2, "late": 40}, False),
    ({"sensors_ms": 0.9, "rests": 1}, False)])
def test_the_loop_with_and_without(runs, model, caplog, monkeypatch, capsys, on, passes):
    """Each of its three limits fails the row by itself. The first line began before the video did: it is left out."""
    monkeypatch.setattr(mpu_bench, "resets", lambda p: None)
    runs["sensors-off"] = Ran([SEEN] + the_loops_own_lines(model, caplog, monkeypatch, 0.0))
    (_, before_the_video), *_ = the_loops_own_lines(model, caplog, monkeypatch, 9.0, late=40, rests=0)
    (t, _), *lines = the_loops_own_lines(model, caplog, monkeypatch, **on)
    runs["sensors-on"] = Ran([SEEN, (t, before_the_video), *lines])
    code, out = bench(capsys, "loop")
    assert code == (0 if passes else 1)
    more, late = (float(re.search(what, out)[1]) for what in (r"mean work time \+([\d.]+) ms", r"without, (\d+) with"))
    assert (more >= 1, late > 0, "1 rests" in out) == (on["sensors_ms"] > 1, "late" in on, "rests" in on)


@pytest.mark.parametrize("spoilt", ["nobody watched", "the viewer left", "no camera"])
def test_without_the_video_the_loop_has_no_result(runs, model, caplog, monkeypatch, capsys, spoilt):
    lines = the_loops_own_lines(model, caplog, monkeypatch, 0.0)
    bad = {"nobody watched": lines, "the viewer left": [SEEN, *lines, (12.0, "bench: a video viewer left")],
           "no camera": [SEEN, *lines, (6.0, "camera did not start: none found")]}[spoilt]
    runs["sensors-off"], runs["sensors-on"] = Ran([SEEN, *lines]), Ran(bad)
    code, out = bench(capsys, "loop")
    assert code == 1 and "no result" in out


def test_the_words_it_looks_for_are_the_cameras_own(monkeypatch, caplog):
    """The two methods that LAUNCH wraps to tell that somebody watches, and the line about a camera that fails."""
    kinds = [c for c in vars(camera).values() if isinstance(c, type) and "add_viewer" in vars(c)]
    assert kinds and all("remove_viewer" in vars(c) for c in kinds)
    assert 'log.warning("camera did not start: %s"' in Path(camera.__file__).read_text()
    compile(mpu_bench.LAUNCH, "LAUNCH", "exec")


def the_real_thing(clock, bus, caplog, seconds, happens={}, **imu):
    """The controller, the container and the driver for this long. -> its log and tilts, as `Ran` keeps them"""
    body = SimHardware(sensors=Sensors({"imu": dict(SETTINGS, **imu)}, bus, clock))
    c, start, lines, tilts = Controller(MODEL, body), clock.now, [], []
    caplog.clear()
    with caplog.at_level(logging.INFO):
        for n in range(round(seconds / DT)):
            for at, what in happens.items():
                if n == round(at / DT):
                    what()
            c.tick(clock.now)
            lines += [(clock.now - start, r.getMessage()) for r in caplog.records[len(lines):]]
            tilts.append((clock.now - start, c.telemetry()["sense"]))
            clock.sleep(DT)
    return lines, tilts


@pytest.mark.parametrize("fault", [None, "a tilt is shown", "the log is silent", "the loop is slower"])
def test_no_reading(runs, model, board, clock, caplog, monkeypatch, capsys, fault):
    """The sensor at an address where nothing is: no tilt, a rest in the log, and the loop as without it."""
    off = the_loops_own_lines(model, caplog, monkeypatch, 0.0)
    on = the_loops_own_lines(model, caplog, monkeypatch, 0.6 if fault == "the loop is slower" else 0.0)
    _, seen = the_real_thing(clock, board, caplog, 5.0)             # what a chip that answers would show
    board.dead.add(0x69)
    lines, tilts = the_real_thing(clock, board, caplog, 5.0, address=0x69)
    runs["no-reading"] = Ran((lines if fault != "the log is silent" else []) + on,
                             seen if fault == "a tilt is shown" else tilts)
    runs["no-reading-off"] = Ran(off)
    code, out = bench(capsys, "no-reading")
    assert code == (1 if fault else 0) and ("Resting it" in out) == (fault != "the log is silent")
    assert tomllib.loads((mpu_bench.OUT / "no-reading.toml").read_text())["sensors"]["imu"]["address"] == 0x69


@pytest.mark.parametrize("what", ["resets", "nothing", "stays away", "the screen keeps the old tilt"])
def test_a_chip_that_resets(runs, board, clock, caplog, monkeypatch, what):
    happens = {2.4: lambda: board.chips[0x68].write(bytes((PWR_MGMT_1, 0x80)))} if what != "nothing" else {}
    if what == "stays away":
        happens[3.2] = lambda: board.dead.add(0x68)             # after the reset was noticed
    lines, tilts = the_real_thing(clock, board, caplog, 14.0, happens)
    if what == "the screen keeps the old tilt":
        tilts = [(t, {"tilt": [0.0, 0.0]}) for t, _ in tilts]
    assert any("lost its settings" in line for _, line in lines) == (what != "nothing")
    told = []
    monkeypatch.setattr(mpu_bench, "os", SimpleNamespace(
        open=lambda *_: 7, O_RDWR=2, close=lambda fd: None, write=lambda fd, data: told.append(bytes(data))))
    monkeypatch.setattr(mpu_bench, "fcntl", SimpleNamespace(ioctl=lambda *asked: told.append(asked)))
    mpu_bench.time.sleep(2.4)                       # when the script tells the chip
    mpu_bench.a = mpu_bench.parser.parse_args(["loop"])
    mpu_bench.resets(Ran(lines, tilts))
    assert mpu_bench.results == [what == "resets"]
    assert told == [(7, 0x0703, 0x68), b"\x6b\x80"], "the reset that sensors.md names, to the motion sensor and no other"


# ---------------------------------------------------------------- with somebody's hands

def lying(pitch, roll):
    """What the body feels, in g, with its nose this far down and its right side this far down."""
    p, r = math.radians(pitch), math.radians(roll)
    return -math.sin(p), math.cos(p) * math.sin(r), math.cos(p) * math.cos(r)


@pytest.mark.parametrize("axes", [w for w in ALL_WAYS if is_a_turn(w)], ids="".join)
def test_three_poses_find_how_the_chip_sits(axes):
    level, front, right, raised = (turned(axes, lying(*pose)) for pose in ((2, -1), (22, -1), (2, 19), (-18, -1)))
    assert mpu_bench.which_axis(level, front, right) == axes
    for poses in ((level, raised, right), (level, right, front), (level, level, right), (front, level, right)):
        try:
            assert mpu_bench.which_axis(*poses) != axes
        except (ValueError, RuntimeError):
            pass
    with pytest.raises((ValueError, RuntimeError), match="mirror"):
        mpu_bench.which_axis(level, raised, right)          # the front edge raised instead of lowered


def test_axes_keeps_what_it_found_and_a_mistake_keeps_nothing(monkeypatch, capsys):
    way = ["-y", "+x", "+z"]
    poses = [(0, 0), (20, 0), (0, 20)]
    monkeypatch.setattr("builtins.input", lambda question: "")
    monkeypatch.setattr(mpu_bench, "pull", lambda: turned(way, lying(*poses.pop(0))))
    code, out = bench(capsys, "axes")
    assert code == 0 and 'axes = ["-y", "+x", "+z"]' in out and json.loads(mpu_bench.AXES.read_text()) == way
    poses = [(0, 0), (5, 0), (0, 20)]
    code, out = bench(capsys, "axes")
    assert code == 1 and "further" in out and not mpu_bench.AXES.exists()
    with pytest.raises(SystemExit, match="axes"):
        bench(capsys, "tilt")


FAR = [way * d for way in (1, -1) for d in (10, 20, 30)]
POSES = [(0, 0)] + [(d, 0) for d in FAR] + [(0, d) for d in FAR]


@pytest.mark.parametrize("fault, passes", [
    (None, True), ("scale", False), ("axes", False), ("a pose off", False), ("12 poses", False),
    ("all near level", False)])
def test_tilt_against_a_known_angle(program, clock, monkeypatch, capsys, fault, passes):
    """The real `sense --record` writes the recording; somebody types the phone's angles beside it."""
    way, chip, start = ["-y", "+x", "+z"], program.chips[0x68], clock.now
    mpu_bench.AXES.write_text(json.dumps(["+y", "-x", "+z"] if fault == "axes" else way))
    poses = {"12 poses": POSES[:-1], "all near level": [(p / 10, r / 10) for p, r in POSES]}.get(fault, POSES)
    ends = [25.0 + 3 * n for n in range(len(poses))]        # the first after 25 s of lying still

    def typed():
        at = round(clock.now - start, 2)
        n = next((n for n, end in enumerate(ends) if at < end), None)
        if n is None:
            raise KeyboardInterrupt                         # Ctrl+C, once all are typed
        pitch, roll = poses[n]
        wrong = 3 if fault == "a pose off" and n == 5 else 0
        chip.pull = turned(way, lying(pitch + 3.2 + wrong, roll - 2.6))     # the board isn't level itself
        if fault == "scale":
            chip.pull = tuple(v * (0.8 if name != "z" else 1) for v, name in zip(chip.pull, "xyz"))
        return f"{pitch:g}, {roll:g}" if at == pytest.approx(ends[n] - DT) else None
    monkeypatch.setattr(cli, "_typed", typed)
    code, out = bench(capsys, "tilt")
    assert code == (0 if passes else 1) and ("PASS" if passes else "FAIL") + "  Tilt against a known angle" in out
    assert ("30 degrees each way" in out) == (fault == "all near level" or fault == "12 poses")

    text = (mpu_bench.OUT / "mpu_on_a_pi.json").read_text()
    assert PIN not in text and len(text) < 500_000
    kept, notes = [r["t"] for r in json.loads(text)["readings"]["imu"]], [t for t, _ in json.loads(text)["notes"]]
    for t, still_s in [(notes[0], 20.0)] + [(t, 2.5) for t in notes[1:]]:
        assert sum(t - still_s <= at <= t for at in kept) == pytest.approx(still_s / DT, abs=2), "not one is missing"
    if passes:                                              # and it goes through the driver again, as the test will
        (_, level), *rest = by_the_phone(json.loads(text))
        assert len(rest) == 12
        for phone, ours in rest:
            assert [o - z for o, z in zip(ours, level)] == pytest.approx(phone, abs=0.5)
