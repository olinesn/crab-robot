"""The sensors' container (crab/hardware/sensors.py) and what the control loop makes of their readings:
the rests, the `sense` entry of the state message, the loop's timing of itself, and above all that the
walk comes first. No real sensor: the drivers here are stand-ins that do what they are told.

Time is a number the test moves forward."""
import errno
import json
import logging
import math
import re
import shutil
import subprocess
import sys

import pytest

from crab.controller import Controller, LoopTimes
from crab.hardware import SimHardware, sensors
from crab.hardware.sensors import CannotStart, Sensors
from crab.intent import Intent
from crab.model import CODE_DIR, RobotModel
from helpers import DT, Bench, Clock, Loop, changed

FORWARD = Intent(forward=1.0)
G = 9.81
ON = {"imu": {"enabled": True}, "range": {"enabled": True}}


class Driver:
    """A stand-in for a sensor's driver. `script` says what it does next: a reading to give, an error to
    raise, or something to call. The last entry goes on for ever. Every try is noted, with its time."""

    def __init__(self, clock, *script):
        self.clock, self.script = clock, list(script)
        self.tries, self.made, self.closed = [], 0, 0

    def __call__(self, settings, bus, clock):       # the container makes a driver by calling its class
        self.settings, self.bus = settings, bus
        self.made += 1
        return self

    def read(self):
        self.tries.append(self.clock())
        now = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if callable(now):
            now = now()
        if isinstance(now, Exception):
            raise now
        return dict(now, t=self.clock()) if isinstance(now, dict) else now

    def close(self):
        self.closed += 1

    def check(self, settings, bus):
        return ["found", f"at {settings.get('address')}"]

    def sense(self, reading):
        return "a reading"


def pull(pitch=0.0, roll=0.0, g=1.0):
    """A motion sensor's reading when the body leans this far."""
    p, r = math.radians(pitch), math.radians(roll)
    return {"accel": (-G * g * math.sin(p), G * g * math.cos(p) * math.sin(r), G * g * math.cos(p) * math.cos(r)),
            "gyro": (0.0, 0.0, 0.0), "temp_c": 21.0, "raw": (0,) * 7}


def echo(cm):
    return {"state": "no_echo", "cm": None} if cm is None else {"state": "ok", "cm": cm}


def no_answer():
    return OSError(errno.EREMOTEIO if hasattr(errno, "EREMOTEIO") else 121, "Remote I/O error")


def time_out():
    return OSError(errno.ETIMEDOUT, "Connection timed out")


def sensing(model, imu=None, ranger=None, **settings):
    """A bench whose pretend body has these drivers as its sensors. imu, ranger: a driver's script."""
    bench = Bench(model)
    clock = lambda: bench.t                                 # noqa: E731
    drivers = {name: Driver(clock, *script) for name, script in (("imu", imu), ("range", ranger)) if script}
    bench.hw.sensors = Sensors({name: {"enabled": True} for name in drivers}, clock=clock, slots=drivers)
    bench.drivers = drivers
    return bench


def shown(bench):
    return bench.c.telemetry()["sense"]


# ---------------------------------------------------------------- the rests

def tries_in(driver, box, clock, seconds):
    """Ask the container 50 times a second for this long. -> when the driver was tried, from the start."""
    start, before = clock.now, len(driver.tries)
    for i in range(round(seconds / DT)):
        clock.now = start + i * DT
        box.read()
    clock.now = start + seconds
    return [round(t - start, 2) for t in driver.tries[before:]]


def test_a_sensor_that_does_not_answer_is_tried_once_per_rest_and_the_rests_double_up_to_30_s():
    clock = Clock()
    driver = Driver(clock, no_answer())
    box = Sensors({"imu": {"enabled": True}}, clock=clock, slots={"imu": driver})
    tries = tries_in(driver, box, clock, 130)
    gaps = [b - a for a, b in zip(tries, tries[1:])]
    assert tries[0] == 0
    assert gaps == pytest.approx([1, 2, 4, 8, 16, 30, 30, 30], abs=0.03), "one failed read is enough for a rest"
    assert box.rests == len(tries) == driver.made == driver.closed, "set up afresh at every try"
    assert box.read() == {"imu": None}


def test_one_good_reading_ends_the_rests_and_the_next_trouble_starts_at_1_s_again():
    clock = Clock()
    driver = Driver(clock, no_answer(), no_answer(), no_answer(), pull(), no_answer(), no_answer(), pull())
    box = Sensors({"imu": {"enabled": True}}, clock=clock, slots={"imu": driver})
    tries = tries_in(driver, box, clock, 12)
    assert tries[:6] == pytest.approx([0, 1, 3, 7, 7.02, 8.02], abs=0.05)
    assert box.read()["imu"]["accel"] == pytest.approx((0, 0, G))


def test_nothing_to_report_yet_is_no_failure_and_no_recovery():
    clock = Clock()
    driver = Driver(clock, None, None, no_answer(), None, no_answer(), None)
    box = Sensors({"imu": {"enabled": True}}, clock=clock, slots={"imu": driver})
    tries = tries_in(driver, box, clock, 6)
    assert tries[:4] == pytest.approx([0, 0.02, 0.04, 1.04], abs=0.03)
    assert tries[4:7] == pytest.approx([1.06, 3.06, 3.08], abs=0.05), "a chip that only just started has proved nothing"


def test_a_time_out_rests_a_sensor_for_30_s_and_the_third_leaves_it_off():
    clock = Clock()

    def hang():
        clock.now += 1.0
        return time_out()
    driver = Driver(clock, hang)
    box = Sensors({"imu": {"enabled": True}}, clock=clock, slots={"imu": driver})
    seen = []
    for _ in range(round(200 / DT)):
        before = len(driver.tries)
        assert box.read() == {"imu": None}
        if len(driver.tries) > before:
            seen.append(clock.now)                              # when that read came back
        clock.now += DT
    assert len(driver.tries) == 3 == box.rests
    starts = driver.tries
    assert [b - a for a, b in zip(seen, starts[1:])] == pytest.approx([30, 30], abs=0.05), "counted from its end"


def test_time_outs_are_counted_over_the_whole_run_not_in_a_row():
    clock = Clock()
    driver = Driver(clock, time_out(), pull(), time_out(), pull(), time_out(), pull())
    box = Sensors({"imu": {"enabled": True}}, clock=clock, slots={"imu": driver})
    tries_in(driver, box, clock, 100)
    assert len(driver.tries) == 5 and box.read() == {"imu": None}


def test_a_slow_call_rests_nothing():
    clock = Clock()

    def slow():
        clock.now += 0.008
        return pull()
    driver = Driver(clock, slow)
    box = Sensors({"imu": {"enabled": True}}, clock=clock, slots={"imu": driver})
    for _ in range(500):
        assert box.read()["imu"] is not None
        clock.now += DT
    assert box.rests == 0 and driver.made == 1


def test_a_sensor_that_cannot_start_is_tried_every_30_s_for_as_long_as_it_takes():
    clock = Clock()

    class Held(Driver):
        def __call__(self, settings, bus, its_clock):
            self.tries.append(clock())
            if clock() < 1200:
                raise CannotStart("its pins are in use")
            return super().__call__(settings, bus, its_clock)
    driver = Held(clock, echo(50.0))
    box = Sensors({"range": {"enabled": True}}, clock=clock, slots={"range": driver})
    tries = tries_in(driver, box, clock, 199)
    assert tries == pytest.approx([0, 30, 60, 90, 120, 150, 180], abs=0.2)
    clock.now = 1215
    assert box.read()["range"]["cm"] == 50.0


def test_one_sensor_in_trouble_does_not_disturb_the_other():
    clock = Clock()
    bad, good = Driver(clock, ZeroDivisionError("a mistake")), Driver(clock, echo(50.0))
    box = Sensors(ON, clock=clock, slots={"imu": bad, "range": good})
    for _ in range(100):
        reading = box.read()
        assert reading["imu"] is None and reading["range"]["cm"] == 50.0
        clock.now += DT
    assert len(bad.tries) == 2 and len(good.tries) == 100


def test_trouble_is_logged_once_not_at_every_try(caplog):
    clock = Clock()
    driver = Driver(clock, *[no_answer()] * 5, pull(), no_answer())
    box = Sensors({"imu": {"enabled": True}}, clock=clock, slots={"imu": driver})
    with caplog.at_level(logging.INFO):
        tries_in(driver, box, clock, 31.5)
    said = [r.getMessage() for r in caplog.records]
    assert len(said) == 3
    assert "motion sensor" in said[0] and "Remote I/O error" in said[0] and "Resting" in said[0]
    assert "reading again" in said[1] and "Resting" in said[2]


def test_only_a_sensor_that_is_switched_on_is_ever_touched():
    clock = Clock()
    driver = Driver(clock, pull())
    for settings in ({}, {"imu": {}}, {"imu": {"enabled": False}}, {"imu": {"enabled": "yes"}}, {"imu": True}, None, 3):
        box = Sensors(settings, clock=clock, slots={"imu": driver})
        assert box.read() is None and box.on == []
        box.close()
    assert driver.made == 0 and driver.tries == []


def test_a_slot_with_no_driver_yet_gives_no_reading_when_switched_on(caplog):
    assert set(sensors.SLOTS) == set(sensors.TITLES) == {"imu", "range"}
    box = Sensors(ON, slots={"imu": None, "range": None})
    assert box.read() == {"imu": None, "range": None}
    assert box.rests == 0 and len(caplog.records) == 2
    assert "can't read it yet" in box.trouble("imu")


def test_a_drivers_own_file_can_be_imported_first(tmp_path):
    """A driver needs CannotStart, and sensors.py needs the driver for its slot. The driver's own tests import
    the driver before anything else."""
    package = tmp_path / "crab"
    shutil.copytree(CODE_DIR / "crab", package, ignore=shutil.ignore_patterns("__pycache__"))
    (package / "hardware" / "new.py").write_text("from . import CannotStart\n\nclass New:\n    trouble = CannotStart\n")
    slots = package / "hardware" / "sensors.py"
    text = slots.read_text()
    text, slot = re.subn(r'"imu": \w+', '"imu": New', text, count=1)       # whatever has that slot now
    text, table = re.subn("\nSLOTS = ", "\nfrom .new import New\n\nSLOTS = ", text)
    assert slot == table == 1
    slots.write_text(text)
    for first in ("crab.hardware.new", "crab.hardware.sensors", "crab.hardware.pi", "crab.controller"):
        done = subprocess.run([sys.executable, "-c", f"import {first}, crab.hardware.sensors as s; from crab.hardware import CannotStart\n"
                                                     "assert s.SLOTS['imu'].trouble is s.CannotStart is CannotStart"],
                              cwd=tmp_path, capture_output=True, text=True, timeout=30)
        assert done.returncode == 0, f"{first} first: {done.stderr}"


def test_a_driver_gets_its_settings_and_the_bus_and_is_closed_with_the_body():
    clock = Clock()
    driver = Driver(clock, pull())
    bus = object()
    hw = SimHardware(sensors=Sensors({"imu": {"enabled": True, "address": 0x68}}, bus, clock, {"imu": driver}))
    hw.read_feedback()
    assert driver.settings["address"] == 0x68 and driver.bus is bus and driver.made == 1
    hw.close()
    assert driver.closed == 1


# ---------------------------------------------------------------- the walk comes first

DRIVE = [("stand", 3.0, None), (None, 2.0, FORWARD), (None, 1.0, Intent(turn=1.0, pan=0.5)), ("height", 1.0, FORWARD),
         (None, 1.0, None), ("sit", 5.0, None)]


def drive(bench):
    """Stand, walk, turn, sit. -> what the servos were sent and the mode, update by update."""
    out = []
    for command, seconds, intent in DRIVE:
        if command:
            bench.c.command(command, "up" if command == "height" else None)
        for _ in range(round(seconds / DT)):
            bench.run(DT, intent)
            out.append((dict(bench.hw.angles), bench.hw.power, bench.c.mode))
    return out


@pytest.mark.parametrize("trouble", [no_answer(), ZeroDivisionError("a mistake"), None, {"accel": "nonsense"},
                                     {"accel": (math.nan, 0, 0)}, {}, "text", 7, pull(g=9.0)],
                         ids=lambda t: type(t).__name__)
def test_whatever_a_sensor_does_the_servos_are_sent_the_same(model, trouble):
    without = Bench(model)
    bench = sensing(model, imu=[trouble], ranger=[trouble])
    assert drive(bench) == drive(without)
    assert bench.c.fault is None and bench.events() == without.events()
    assert shown(bench) == {"tilt": None, "range": None}
    assert len(bench.drivers["imu"].tries) > 2


@pytest.mark.parametrize("nonsense", [
    {"t": 1.0}, {"t": 1.0, "accel": (0, 0)}, dict(pull(), t=None), dict(pull(), t=1.0, accel=(0, math.inf, 0)),
    dict(pull(), t=1.0, gyro=(0, 0, math.nan)), dict(pull(), t=1.0, accel=("0", 0, 0)), [1], "text", 7])
def test_a_driver_that_gives_nonsense_is_rested_like_one_that_fails(nonsense):
    clock = Clock()
    driver = Driver(clock, None)
    driver.read = lambda: driver.tries.append(clock()) or nonsense
    box = Sensors({"imu": {"enabled": True}}, clock=clock, slots={"imu": driver})
    assert tries_in(driver, box, clock, 5) == pytest.approx([0, 1, 3], abs=0.03)
    assert box.read() == {"imu": None} and box.trouble("imu")


@pytest.mark.parametrize("nonsense", [{"state": "ok", "cm": None}, {"state": "ok", "cm": math.nan}, {"state": "far", "cm": 3.0}, {"cm": 3.0}])
def test_so_is_a_distance_that_is_none(nonsense):
    clock = Clock()
    box = Sensors({"range": {"enabled": True}}, clock=clock, slots={"range": Driver(clock, nonsense)})
    assert box.read() == {"range": None} and box.rests == 1


@pytest.mark.parametrize("felt", [{"imu": {"t": 1.0, "accel": (math.nan, 0, 0)}}, {"imu": {"accel": (0, 0, G)}}, {"imu": 7},
                                  {"range": {"t": 1.0, "state": "ok", "cm": math.inf}}, {"range": {"t": 1.0}}])
def test_nonsense_from_the_body_itself_reaches_neither_the_walk_nor_the_app(model, felt):
    """The loop trusts no body: a pretend one, or a later one, has no container to check its readings."""
    bench = Bench(model)
    bench.hw.read_feedback = lambda: dict(felt)
    assert drive(bench) == drive(Bench(model)) and bench.c.fault is None
    assert shown(bench) == {"tilt" if "imu" in felt else "range": None}
    json.dumps(bench.c.telemetry(), allow_nan=False)


def test_a_body_whose_sensor_part_is_broken_altogether_still_walks(model, caplog):
    class Broken(SimHardware):
        def read_feedback(self):
            raise RuntimeError(f"a mistake at {self.writes}")
    bench = Bench(model, Broken())
    assert drive(bench) == drive(Bench(model))
    assert bench.c.fault is None
    assert len([r for r in caplog.records if "a mistake in the sensor code" in r.getMessage()]) == 1, "logged once"


def test_after_a_read_that_blocks_a_waiting_stop_is_the_next_thing_done(model):
    bench = sensing(model, imu=[pull()])
    bench.stand()
    bench.run(1.0, FORWARD)

    def hang():
        bench.t += 1.0
        bench.c.command("stop")                 # pressed while the loop was held up
        return time_out()
    bench.drivers["imu"].script = [hang, pull()]
    bench.run(DT, FORWARD)
    assert bench.c.mode == "active" and bench.hw.power
    bench.run(DT, FORWARD)
    assert bench.c.mode == "off" and not bench.hw.power and bench.events()[-1] == "stopped"


def test_the_walk_goes_on_after_reads_that_block_and_the_sensor_is_left_off_after_the_third(model):
    bench = sensing(model, imu=[pull()])
    bench.stand()
    driver = bench.drivers["imu"]
    ends = []

    def hang():
        bench.t += 1.0
        ends.append(bench.t)
        return time_out()
    driver.script = [hang]
    driver.tries.clear()
    before = bench.events()
    bench.run(120, FORWARD)
    assert len(driver.tries) == 3
    assert [b - a for a, b in zip(ends, driver.tries[1:])] == pytest.approx([30, 30], abs=0.1)
    assert bench.c.mode == "active" and bench.c.fault is None and bench.events() == before
    assert bench.c.telemetry()["walk"][0] == pytest.approx(bench.c.telemetry()["top"][0], abs=1)


def test_the_sensors_are_read_after_the_servos_have_their_angles(model):
    order = []

    class Noting(SimHardware):
        def write_servos(self, angles):
            order.append("servos")

        def read_feedback(self):
            order.append("sensors")
    bench = Bench(model, Noting())
    bench.run(2 * DT)
    assert order == ["sensors"] * 2, "at rest too"
    bench.c.command("stand")
    bench.run(3 * DT)
    assert order[2:] == ["servos", "sensors"] * 3


def test_no_sensor_is_read_in_an_update_whose_servo_message_failed(model):
    class Glitching(SimHardware):
        bad_writes = 0
        glitch = False

        def write_servos(self, angles):
            if self.glitch:
                self.bad_writes += 1            # as the real board driver does: it rides out a lost message
            else:
                super().write_servos(angles)
    bench = Bench(model, Glitching())
    driver = Driver(lambda: bench.t, pull(3, -2))
    bench.hw.sensors = Sensors({"imu": {"enabled": True}}, clock=lambda: bench.t, slots={"imu": driver})
    bench.stand()
    tries = len(driver.tries)
    bench.hw.glitch = True
    bench.run(0.3)
    assert len(driver.tries) == tries
    assert shown(bench) == {"tilt": [3.0, -2.0]}, "the last reading is good for half a second"
    bench.run(0.5)
    assert shown(bench) == {"tilt": None}
    bench.hw.glitch = False
    bench.run(DT)
    assert len(driver.tries) == tries + 1, "and at once when the servos answer again"


def test_the_readings_are_for_the_screen_only(model):
    good, awful = sensing(model, imu=[pull()], ranger=[echo(150.0)]), sensing(model, imu=[pull(80, 0)], ranger=[echo(2.0)])
    assert drive(good) == drive(awful)
    assert shown(awful) == {"tilt": [80.0, 0.0], "range": ["ok", 2.0]}
    assert {k: v for k, v in good.c.telemetry().items() if k != "sense"} == \
        {k: v for k, v in awful.c.telemetry().items() if k != "sense"}
    assert awful.c.fault is None


# ---------------------------------------------------------------- what the state message says

def test_with_the_sensors_off_the_state_says_so_and_nothing_else_in_it_changes(bench, model):
    assert bench.c.telemetry()["sense"] is None, "before the first update too"
    bench.run(1.0)
    without = bench.c.telemetry()
    assert without["sense"] is None and bench.c.feedback is None
    other = sensing(model, imu=[pull(2.1, -0.8)], ranger=[echo(43.21)])
    other.run(1.0)
    with_them = json.loads(json.dumps(other.c.telemetry()))
    assert with_them.pop("sense") == {"tilt": [2.1, -0.8], "range": ["ok", 43.2]}
    assert with_them == {k: v for k, v in json.loads(json.dumps(without)).items() if k != "sense"}


def test_each_sensor_has_its_own_entry(model):
    only_tilt, only_range = sensing(model, imu=[pull()]), sensing(model, ranger=[None])
    only_tilt.run(0.2)
    only_range.run(0.2)
    assert shown(only_tilt) == {"tilt": [0.0, 0.0]} and shown(only_range) == {"range": None}


def test_the_newest_reading_is_kept_whole_for_a_later_policy(model):
    bench = sensing(model, imu=[pull(2, 1)], ranger=[None])
    bench.run(DT)
    assert bench.c.feedback["imu"]["raw"] == (0,) * 7 and bench.c.feedback["imu"]["t"] == bench.t - DT
    assert bench.c.feedback["range"] is None


@pytest.mark.parametrize("pitch, roll", [(0, 0), (30, 0), (-30, 0), (0, 40), (0, -40), (10, 135), (-10, -135), (-60, 60)])
def test_known_pulls_give_known_angles_in_every_quarter(model, pitch, roll):
    bench = sensing(model, imu=[pull(pitch, roll)])
    bench.run(0.2)
    assert shown(bench)["tilt"] == pytest.approx([pitch, roll], abs=0.05)


def test_the_signs_in_words(model):
    """Nose down: the front points at the floor, so the pull that holds the body up comes from behind the nose."""
    for accel, tilt in (((-G * 0.5, 0, G * 0.866), [30.0, 0.0]), ((0, G * 0.5, G * 0.866), [0.0, 30.0])):
        bench = sensing(model, imu=[dict(pull(), accel=accel)])
        bench.run(0.2)
        assert shown(bench)["tilt"] == pytest.approx(tilt, abs=0.1)


def test_the_tilt_is_an_average_over_half_a_second(model):
    bench = sensing(model, imu=[pull()])
    bench.run(2.0)
    bench.drivers["imu"].script = [pull(10, 0)]
    seen = []
    for _ in range(8):
        bench.run(0.1)
        seen.append(shown(bench)["tilt"][0])
    assert seen == sorted(seen) and 0 < seen[0] < 5
    assert seen[1] < 6 and seen[-1] == pytest.approx(10, abs=0.05)


def test_one_wild_reading_is_only_a_short_wobble(model):
    bench = sensing(model, imu=[pull()])
    bench.run(2.0)
    bench.drivers["imu"].script = [pull(90, 0), pull()]
    bench.run(0.1)
    assert abs(shown(bench)["tilt"][0]) < 6
    bench.run(0.7)
    assert shown(bench)["tilt"] == [0.0, 0.0]


@pytest.mark.parametrize("g", [0.0, 0.5, 0.7, 1.3, 2.0])
def test_a_pull_far_from_1_g_is_kept_but_gives_no_angle(model, g):
    bench = sensing(model, imu=[pull(5, 5, g=g)])
    bench.run(1.0)
    assert shown(bench) == {"tilt": None}
    assert bench.c.feedback["imu"] is not None


def test_a_reading_lost_shows_for_half_a_second_more_and_the_first_one_back_counts_at_once(model):
    bench = sensing(model, imu=[pull(4, 0)])
    bench.run(1.0)
    bench.drivers["imu"].script = [None]
    bench.run(0.4)
    assert shown(bench) == {"tilt": [4.0, 0.0]}
    bench.run(0.2)
    assert shown(bench) == {"tilt": None}
    bench.drivers["imu"].script = [pull(-7, 0)]
    bench.run(0.1)
    assert shown(bench) == {"tilt": [-7.0, 0.0]}, "and nothing from before the gap is mixed in"


def test_the_level_offset_moves_the_screens_angles_and_nothing_else(model):
    level = changed(model, sensors={"imu": {**model.sensors["imu"], "level_deg": [1.5, -2.0]}})
    bench, plain = sensing(level, imu=[pull(1.5, -2.0)]), sensing(model, imu=[pull(1.5, -2.0)])
    bench.run(0.2)
    plain.run(0.2)
    assert shown(bench) == {"tilt": [0.0, 0.0]} and shown(plain) == {"tilt": [1.5, -2.0]}
    assert bench.c.feedback == plain.c.feedback


@pytest.mark.parametrize("wrong", [{"level_deg": 3}, {"level_deg": [math.nan, 0]}, {"show_smooth_s": "long"}])
def test_a_setting_that_makes_no_sense_costs_the_reading_not_the_robot(model, wrong):
    odd = changed(model, sensors={"imu": {**model.sensors["imu"], **wrong}})
    bench = sensing(odd, imu=[pull()])
    bench.stand()
    assert bench.c.fault is None and shown(bench) == {"tilt": None}
    json.dumps(bench.c.telemetry(), allow_nan=False)


def test_the_distance_shown_is_the_nearest_of_the_last_second(model):
    bench = sensing(model, ranger=[echo(None)])
    bench.run(1.5)
    assert shown(bench) == {"range": ["no_echo", 300]}
    bench.drivers["range"].script = [echo(118.24), echo(140.0), echo(None)]     # heard now and then
    bench.run(0.1)
    assert shown(bench) == {"range": ["ok", 118.2]}
    bench.run(0.8)
    assert shown(bench) == {"range": ["ok", 118.2]}, "it stays instead of flickering"
    bench.run(0.3)
    assert shown(bench) == {"range": ["no_echo", 300]}
    bench.drivers["range"].script = [None]                                      # the echo line never rises
    bench.run(0.8)
    assert shown(bench) == {"range": ["no_echo", 300]}
    bench.run(0.4)
    assert shown(bench) == {"range": None}


def test_the_same_reading_given_again_does_not_count_as_a_new_one(model):
    """A sensor slower than the loop gives its last reading until it has another. If it never has, that one
    must not stay on the screen."""
    bench = sensing(model, imu=[pull()], ranger=[echo(50.0)])
    old = {"imu": dict(pull(5, 5), t=1.0), "range": dict(echo(50.0), t=1.0)}
    bench.hw.read_feedback = lambda: old
    bench.run(0.3)
    assert shown(bench) == {"tilt": [5.0, 5.0], "range": ["ok", 50.0]}
    bench.run(0.5)
    assert shown(bench) == {"tilt": None, "range": ["ok", 50.0]}
    bench.run(0.5)
    assert shown(bench) == {"tilt": None, "range": None}


def test_pretend_readings_come_out_as_they_were_asked_for(model):
    bench = Bench(model, SimHardware(tilt=(3.0, -2.0), range_cm=43.0))
    bench.run(1.0)
    assert shown(bench) == {"tilt": [3.0, -2.0], "range": ["ok", 43.0]}
    assert set(bench.c.feedback["imu"]) == {"t", "accel", "gyro", "temp_c", "raw"} and len(bench.c.feedback["imu"]["raw"]) == 7
    bench.hw.range_cm = 301.0
    bench.run(1.2)
    assert shown(bench)["range"] == ["no_echo", 300]


def test_the_robot_file_ships_with_both_sensors_off_and_the_timing_too(model):
    assert model.sensors["imu"]["enabled"] is False and model.sensors["range"]["enabled"] is False
    assert model.cfg["control"]["time_loop"] is False
    cfg = {k: v for k, v in model.cfg.items() if k != "sensors"}
    older = RobotModel(cfg)                                 # a robot file from before the sensors
    bench = Bench(older)
    bench.run(0.2)
    assert Sensors(older.sensors).read() is None and shown(bench) is None


# ---------------------------------------------------------------- the loop times itself

class Busy(SimHardware):
    """A body whose servo messages and sensors take time on a pretend clock."""

    def __init__(self, work, felt):
        super().__init__()
        self.work, self.felt, self.loop, self.bad_writes = list(work), felt, None, 0
        self.sensor_rests_made = 0

    @property
    def sensor_rests(self):
        return self.sensor_rests_made

    def read_battery(self):             # the first thing an update does, twice a second
        return 7.9, 8.0

    def write_servos(self, angles):
        self.loop.now += self.work.pop(0) if self.work else 0.003

    def read_feedback(self):
        self.loop.now += self.felt
        return {"imu": None}


def timed(model, time_loop=True, work=(), felt=0.001):
    hw = Busy(work, felt)
    controller = Controller(changed(model, control={"time_loop": time_loop}), hw)
    hw.loop = Loop(controller)
    controller.command("stand")
    return hw, hw.loop


def loop_lines(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("loop: ")]


def test_the_loop_logs_how_long_it_worked_and_how_often_it_was_late(model, caplog):
    hw, loop = timed(model, work=[0.003] * 10 + [0.049] + [0.003] * 10)
    with caplog.at_level(logging.INFO):
        loop.run(2.0)
    [line] = loop_lines(caplog)                     # shorter than a minute: only the line as it ends
    updates = int(line.split()[1])
    # 50 ms of work: the next update starts 30 ms late, the one after it 14 ms, then it has caught up
    average = ((updates - 1) * 4 + 50) / updates
    assert f"work {average:.2f} ms on average and 50.00 ms at most" in line
    assert "2 started over 5 ms late" in line
    assert "sensors 1.00 ms on average and 1.00 ms at most" in line
    assert "0 sensor rests, 0 failed servo messages" in line


def test_the_loops_line_comes_once_a_minute_and_counts_only_that_minute(model, caplog):
    hw, loop = timed(model)

    def each(t):
        hw.sensor_rests_made = 2 if t > 10 else 0
        hw.bad_writes = 3 if t > 70 else 0
    with caplog.at_level(logging.INFO):
        loop.run(125.0, each)
    first, second, rest = loop_lines(caplog)
    assert "in 60 s" in first and "2 sensor rests, 0 failed" in first
    assert "in 60 s" in second and "0 sensor rests, 3 failed" in second
    assert "in 5 s" in rest


def test_an_update_far_too_late_counts_as_late_although_the_loop_then_starts_its_count_afresh(model, caplog):
    hw, loop = timed(model, work=[0.003] * 10 + [1.0])
    with caplog.at_level(logging.INFO):
        loop.run(2.0)
    assert " 1 started over 5 ms late" in loop_lines(caplog)[0]


def test_a_mistake_in_the_timing_cannot_end_the_loop_with_the_servos_powered(model, monkeypatch):
    hw, loop = timed(model)
    loop.run(0.5)
    assert hw.power is True
    monkeypatch.setattr(LoopTimes, "update", lambda *_: 1 / 0)
    loop.run(0.5)
    assert hw.power is False and "ZeroDivisionError" in loop.c.fault


def test_nothing_is_timed_unless_it_is_asked_for(model, caplog):
    looks = {}
    for on in (False, True):
        hw, loop = timed(model, time_loop=on)
        count = [0]
        stop = type("Stop", (), {"is_set": lambda self: count[1] >= 100})()
        count.append(0)

        def clock():
            count[0] += 1
            return loop.now

        def sleep(s):
            count[1] += 1
            loop.now += s
        with caplog.at_level(logging.INFO):
            loop.c.run(stop, clock=clock, sleep=sleep)
        looks[on] = count[0]
    assert looks[False] == 1 + 2 * 100, "as before: once to start, then two looks at the clock per update"
    assert looks[True] > looks[False]
    assert len(loop_lines(caplog)) == 1
