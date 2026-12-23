"""Whatever the sensors do, the robot walks as it would without them. Hypothesis makes up a drive and a
pattern of sensor trouble; the servo angles must be the same, update by update, as with the sensors off.
(Profiles: conftest.py. test_sensors.py has the ordinary cases, and the read that blocks.)"""
import json

import pytest

pytest.importorskip("hypothesis")
from hypothesis import given
from hypothesis import strategies as st

from crab.hardware import SimHardware
from crab.hardware.sensors import CannotStart, Sensors
from crab.intent import Intent
from crab.model import RobotModel
from helpers import DT, Bench
from test_sensors import Driver, echo, pull

MODEL = RobotModel.load(local=None, calibration=None)

stick = st.sampled_from([0.0, 0.0, 1.0, -1.0, 0.4])
leg = st.tuples(st.sampled_from([None, None, "stand", "stand", "sit", "stop", "gait", "height", "camera_mode"]),
                st.integers(1, 80), st.builds(Intent, forward=stick, left=stick, turn=stick, pan=stick))
drives = st.lists(leg, min_size=1, max_size=6).map(lambda legs: [("stand", 130, Intent()), *legs])

wild = st.floats() | st.integers(-10 ** 400, 10 ** 400) | st.none() | st.text(max_size=3) | st.booleans()
errors = st.sampled_from([OSError(121, "no answer"), TimeoutError("hung"), CannotStart("held"), ValueError("bad"),
                          ZeroDivisionError(), KeyError("x"), RecursionError(), MemoryError(), StopIteration(), AssertionError()])
good = st.builds(pull, st.floats(-180, 180), st.floats(-180, 180), st.floats(0, 20)) | st.builds(echo, st.none() | st.floats(0, 500))
odd = (st.fixed_dictionaries({}, optional={"accel": wild | st.tuples(wild, wild, wild), "state": st.just("ok") | wild, "cm": wild})
       | wild | st.lists(wild, max_size=3))
troubles = st.lists(good | odd | errors, min_size=1, max_size=30)


def driven(bench, drive):
    out = []
    for command, updates, intent in drive:
        if command:
            bench.c.command(command, {"gait": "next", "height": "up", "camera_mode": "toggle"}.get(command))
        for _ in range(updates):
            bench.run(DT, intent)
            out.append((bench.hw.angles, bench.hw.power, bench.c.mode))
            json.dumps(bench.c.telemetry(), allow_nan=False)        # the app can read every message
    return out


@given(drives, troubles, troubles)
def test_no_trouble_with_a_sensor_changes_what_the_servos_are_sent(drive, imu, ranger):
    without, bench = Bench(MODEL), Bench(MODEL)
    clock = lambda: bench.t                                         # noqa: E731
    slots = {"imu": Driver(clock, *imu), "range": Driver(clock, *ranger)}
    bench.hw.sensors = Sensors({name: {"enabled": True} for name in slots}, clock=clock, slots=slots)
    assert driven(bench, drive) == driven(without, drive)
    assert bench.c.fault is None and bench.events() == without.events()
    ours, theirs = bench.c.telemetry(), without.c.telemetry()
    assert {k: v for k, v in ours.items() if k != "sense"} == {k: v for k, v in theirs.items() if k != "sense"}


@given(drives, st.lists(odd | errors | st.fixed_dictionaries({}, optional={"imu": odd, "range": odd, "legs": odd}), min_size=1, max_size=20))
def test_not_even_a_body_that_feels_nonsense_changes_what_the_servos_are_sent(drive, felt):
    class Odd(SimHardware):
        asked = 0

        def read_feedback(self):
            self.asked += 1
            now = felt[self.asked % len(felt)]
            if isinstance(now, Exception):
                raise now
            return now
    without, bench = Bench(MODEL), Bench(MODEL, Odd())
    assert driven(bench, drive) == driven(without, drive)
    assert bench.c.fault is None and bench.events() == without.events()
