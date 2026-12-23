"""A sensor that shares the I2C bus with the servo boards doesn't make servo power go off late when that bus is
in trouble. The bus, the troubles and the time limits are those of test_stop_in_time.py.

One limit is longer. In the rare trouble where a message takes 0.3 s to fail, the sensor's own message can be
the first to find out, and its 0.3 s comes on top, once (../../sensors.md, "What a blocked read delays")."""
import pytest

from crab.hardware.mpu import Mpu
from crab.hardware.sensors import LONGEST_REST_S, Sensors
from helpers import DT
from test_mpu import FakeMpu
from test_sensors import pull
from test_stop_in_time import FREEING, HUNG, MODEL, RARE_S, TROUBLE, Drive, all_of, moments, only, the_pi

SENSOR = 0x68


class Chip:
    """A motion sensor as the bus sees it: fourteen bytes at a time."""

    def write(self, data):
        pass

    def read(self, n):
        return bytes(n)


class OnTheBus:
    """The least a driver for it can be: one message each way per update."""

    def __init__(self, settings, bus, clock):
        self.bus, self.clock = bus, clock

    def read(self):
        self.bus.write(SENSOR, b"\x3b")
        self.bus.read(SENSOR, 14)
        return dict(pull(), t=self.clock())

    def close(self):
        pass


def with_a_sensor(hw, kernel, clock, driver):
    kernel.chips[SENSOR] = Chip() if driver is OnTheBus else FakeMpu(clock)
    settings = {"imu": dict(MODEL.sensors["imu"], enabled=True)}
    hw.sensors = Sensors(settings, hw.bus, clock, {"imu": driver})
    while hw.read_feedback()["imu"] is None:        # the real one has to settle first
        clock.sleep(DT)


both_drivers = pytest.mark.parametrize("driver", [OnTheBus, Mpu], ids=["the least there can be", "the real one"])


def asked(kernel, since=0.0):
    return [started for address, started, _, _ in kernel.log if address == SENSOR and started >= since]


@both_drivers
@pytest.mark.parametrize("phase", Drive.PHASES)
@pytest.mark.parametrize("trouble", TROUBLE)
def test_servo_power_is_off_in_time_with_a_sensor_on_the_same_bus(trouble, phase, driver):
    wrong, limit = TROUBLE[trouble]
    if limit == RARE_S:
        limit += FREEING[0]
    took = []
    for moment in moments(0.02, Drive.PHASES[phase][1]):
        with the_pi() as (hw, kernel, power, clock):
            with_a_sensor(hw, kernel, clock, driver)
            drive = Drive(hw, clock, phase)
            drive.to(moment)
            assert asked(kernel) and drive.c.telemetry()["sense"] == {"tilt": [0.0, 0.0]}
            began, kernel.trouble = clock.now, wrong
            drive.run(1.5)
            assert power.cut_at, f"after 1.5 s of it servo power is still on ({moment:.2f} s into {phase})"
            took.append(power.cut_at[0] - began)
    assert max(took) <= limit, f"{max(took):.2f} s"


@both_drivers
@pytest.mark.parametrize("trouble", ["bus hung", "nobody answers"])
def test_a_sensor_alone_in_trouble_never_costs_the_robot_its_servo_power(trouble, driver):
    wrong, _ = TROUBLE[trouble]
    with the_pi() as (hw, kernel, power, clock):
        with_a_sensor(hw, kernel, clock, driver)
        drive = Drive(hw, clock, "walking")
        drive.to(0.5)
        began, kernel.trouble = clock.now, only(wrong(SENSOR), SENSOR)
        drive.run(LONGEST_REST_S)
        assert drive.c.mode == "active" and not power.cut_at and drive.c.fault is None and hw.bad_writes == 0
        assert 1 <= len(asked(kernel, began)) <= 5, "one message per try, and a rest after each"


@both_drivers
def test_a_hung_bus_gets_no_message_for_the_sensor_while_servo_messages_fail(driver):
    with the_pi() as (hw, kernel, power, clock):
        with_a_sensor(hw, kernel, clock, driver)
        drive = Drive(hw, clock, "walking")
        drive.to(0.5)
        began, kernel.trouble = clock.now, all_of(HUNG)
        while not power.cut_at:
            drive.run(0.02)
        assert asked(kernel, began) == [], "walking, a servo message goes first in every update, and fails"
