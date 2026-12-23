"""The motion sensor's driver (crab/hardware/mpu.py), against stand-ins that behave as the two chips' register
maps say, register by register: an MPU-6500 and an MPU-6050. Then `check` and `sense --board-traffic` on them.

The stand-ins are the makers' papers, not real chips. From a real one there is so far a single reading, taken on
this robot on 23 December 2026. Time is a number the tests move forward."""
import errno
import itertools
import json
import logging
import math

import pytest

from crab import __main__ as cli
from crab.controller import Controller
from crab.hardware import CannotStart, SimHardware, mpu, pi
from crab.hardware.mpu import CHIPS, Mpu, converted, lean, mounting
from crab.hardware.pi import NO_SIGNAL, PCA9685, LinuxI2C
from crab.hardware.sensors import SLOTS, Sensors
from crab.model import RobotModel
from helpers import DT, Clock, changed
from test_hardware_pi import FakeBus, FakePCA9685

MODEL = RobotModel.load(local=None, calibration=None)
SETTINGS = dict(MODEL.sensors["imu"], enabled=True)
G = 9.80665
MPU6500, MPU6050 = 0x70, 0x68
CONFIG, GYRO_CONFIG, ACCEL_CONFIG, ACCEL_CONFIG_2, DATA, PWR_MGMT_1, WHO_AM_I = 0x1A, 0x1B, 0x1C, 0x1D, 0x3B, 0x6B, 0x75

# From the register maps: setting -> low-pass filter in Hz, (gyro, accelerometer)
HZ_6500 = {0: (250, 460), 1: (184, 184), 2: (92, 92), 3: (41, 41), 4: (20, 20), 5: (10, 10), 6: (5, 5)}
HZ_6050 = {0: (256, 260), 1: (188, 184), 2: (98, 94), 3: (42, 44), 4: (20, 21), 5: (10, 10), 6: (5, 5)}


class FakeMpu:
    """One of the two chips. It feels `pull` (in g) and `turn` (degrees/s) along and about its own axes, and
    puts what it feels into its registers at the scale its range registers ask for."""

    def __init__(self, clock, identity=MPU6500):
        self.clock, self.identity = clock, identity
        self.pull, self.turn, self.celsius = (0.0, 0.0, 1.0), (0.0, 0.0, 0.0), 26.0
        self.noisy = True               # a live chip's last bits never stand still
        self.log = []                   # (register, bytes written or number read)
        self.power_on()

    def power_on(self):
        self.reg = [0] * 128
        self.reg[WHO_AM_I] = self.identity
        self.reg[PWR_MGMT_1] = 0x40 if self.identity == MPU6050 else 0x01
        self.pointer, self.samples = 0, 0
        self.settled = self.clock() + 0.1

    @property
    def asleep(self):
        return bool(self.reg[PWR_MGMT_1] & 0x40)

    @property
    def hz(self):
        """(gyro, accelerometer): the filters it runs with."""
        if self.identity == MPU6050:
            return HZ_6050[self.reg[CONFIG] & 7]
        return HZ_6500[self.reg[CONFIG] & 7][0], HZ_6500[self.reg[ACCEL_CONFIG_2] & 7][1]

    def write(self, data):
        self.pointer = data[0]
        if data[1:]:
            self.log.append((data[0], bytes(data[1:])))
        for value in data[1:]:
            self._set(self.pointer, value)
            self.pointer += 1

    def _set(self, register, value):
        assert register in (CONFIG, GYRO_CONFIG, ACCEL_CONFIG, ACCEL_CONFIG_2, PWR_MGMT_1), f"0x{register:02x}: not ours to write"
        assert not (register == ACCEL_CONFIG_2 and self.identity == MPU6050), "an MPU-6050 has no such register"
        if register == PWR_MGMT_1 and value & 0x80:
            return self.power_on()
        if register == PWR_MGMT_1 and self.asleep and not value & 0x40:
            self.settled = self.clock() + 0.1
        self.reg[register] = value

    def read(self, n):
        self.log.append((self.pointer, n))
        if self.pointer == DATA and not self.asleep:
            self._sample()
        out = bytes(self.reg[self.pointer:self.pointer + n])
        self.pointer += n
        return out

    def _sample(self):
        self.samples += 1
        wobble = self.samples % 2 if self.noisy else 0
        g, dps = 2 << (self.reg[ACCEL_CONFIG] >> 3 & 3), 250 << (self.reg[GYRO_CONFIG] >> 3 & 3)
        warmth = ((self.celsius - 21) * 333.87 if self.identity == MPU6500 else (self.celsius - 36.53) * 340)
        values = [v / g * 32768 + wobble for v in self.pull] + [warmth] + [v / dps * 32768 for v in self.turn]
        if self.clock() < self.settled - 1e-9:
            values = [32767] * 7                # nothing to believe yet
        for i, v in enumerate(values):
            high, low = divmod(round(v) & 0xFFFF, 256)
            self.reg[DATA + 2 * i:DATA + 2 * i + 2] = [high, low]


@pytest.fixture
def clock():
    return Clock()


def wired(clock, identity=MPU6500, **settings):
    """A chip on a bus, and its driver, just made."""
    bus = FakeBus()
    chip = bus.chips[0x68] = FakeMpu(clock, identity)
    return chip, bus, Mpu(dict(SETTINGS, **settings), bus, clock)


def settled(clock, *args, **settings):
    chip, bus, sensor = wired(clock, *args, **settings)
    clock.sleep(0.1)
    return chip, bus, sensor


both = pytest.mark.parametrize("identity", [MPU6500, MPU6050], ids=["MPU-6500", "MPU-6050"])


# ---------------------------------------------------------------- setting it up

@both
def test_the_set_up_wakes_the_chip_and_gives_it_the_ranges_and_filters_of_the_robot_file(clock, identity):
    chip, bus, sensor = wired(clock, identity)
    assert not chip.asleep and chip.reg[PWR_MGMT_1] == 0x01
    assert chip.reg[GYRO_CONFIG] == 0x08 and chip.reg[ACCEL_CONFIG] == 0x08, "500 degrees/s and 4 g"
    assert chip.hz == ((20, 20) if identity == MPU6500 else (20, 21)), "both filters, whichever register sets them"
    assert sensor.chip.name == ("MPU-6500" if identity == MPU6500 else "MPU-6050")
    assert len(chip.log) == 4, "beside a busy thread each message can cost the loop 5 ms"
    assert chip.log[0] == (WHO_AM_I, 1), "it asks who is there before it changes anything"


@both
def test_readings_count_from_a_tenth_of_a_second_later_and_nothing_waits(clock, identity):
    chip, bus, sensor = wired(clock, identity)
    before, start = len(chip.log), clock.now
    assert start == 1000.0, "the set-up itself took no time"
    seen = []
    for i in range(10):
        clock.now = start + i * DT
        seen.append(sensor.read())
    assert seen[:5] == [None] * 5 and None not in seen[5:]
    assert len(chip.log) == before + 5, "and nothing is asked of it meanwhile"
    assert seen[5]["accel"] == pytest.approx((0, 0, G), abs=0.01) and seen[5]["t"] == pytest.approx(1000.1)


@pytest.mark.parametrize("identity, named", [(0x71, "an MPU-9250"), (0x98, "an ICM-20689"), (0x00, "0x00"), (0xFF, "0xff")])
def test_any_other_chip_is_named_and_not_used(clock, identity, named):
    bus = FakeBus()
    chip = bus.chips[0x68] = FakeMpu(clock, identity)
    with pytest.raises(CannotStart, match=named):
        Mpu(SETTINGS, bus, clock)
    assert chip.log == [(WHO_AM_I, 1)], "nothing was written to it"


def test_a_chip_that_does_not_take_its_settings_is_a_failed_read(clock):
    bus = FakeBus()
    chip = bus.chips[0x68] = FakeMpu(clock)
    take = chip._set
    chip._set = lambda register, value: None if register == ACCEL_CONFIG else take(register, value)
    with pytest.raises(OSError, match="did not take its settings"):
        Mpu(SETTINGS, bus, clock)


@pytest.mark.parametrize("wrong", [
    {"gyro_range_dps": 300}, {"accel_range_g": 2}, {"accel_range_g": True}, {"accel_range_g": "4"}, {"filter_hz": 25},
    {"filter_hz": [20]}, {"filter_hz": None}, {"address": 0x40}, {"address": "0x68"}, {"address": None}, {"axes": None}],
    ids=str)
def test_a_setting_that_makes_no_sense_is_named_before_the_bus_is_touched(clock, wrong):
    """2 g among them: that is the power-on value, so a chip that had reset itself would go unnoticed."""
    with pytest.raises(CannotStart, match=next(iter(wrong))):
        Mpu(dict(SETTINGS, **wrong), None, clock)


# ---------------------------------------------------------------- one reading

def test_a_reading_is_one_transfer_of_fourteen_bytes_high_byte_first(clock):
    chip, bus, sensor = settled(clock)
    chip._sample = lambda: None
    chip.reg[DATA:DATA + 14] = bytes.fromhex("0102 fffe 2000 0700 00ff ff00 8000")
    chip.log.clear()
    assert sensor.read()["raw"] == (258, -2, 8192, 1792, 255, -256, -32768)
    assert chip.log == [(DATA, 14)]


@both
@pytest.mark.parametrize("dps", [250, 500, 1000, 2000])
@pytest.mark.parametrize("g", [4, 8, 16])
def test_every_range_gives_the_same_pull_and_turn(clock, identity, g, dps):
    chip, bus, sensor = settled(clock, identity, accel_range_g=g, gyro_range_dps=dps)
    chip.pull, chip.turn = (0.5, -0.25, 0.75), (90.0, -45.0, 10.0)
    reading = sensor.read()
    assert reading["accel"] == pytest.approx([v * G for v in (0.5, -0.25, 0.75)], abs=0.01)
    assert reading["gyro"] == pytest.approx([math.radians(v) for v in (90, -45, 10)], abs=0.001)


@both
def test_each_chip_has_its_own_temperature_formula(clock, identity):
    chip, bus, sensor = settled(clock, identity)
    for chip.celsius in (-10.0, 0.0, 21.0, 36.53, 60.0):
        assert sensor.read()["temp_c"] == pytest.approx(chip.celsius, abs=0.01)


@pytest.mark.parametrize("identity, name, setting", [(MPU6500, hz, n) for n, (hz, _) in HZ_6500.items() if n]
                         + [(MPU6050, hz, n) for n, (hz, _) in HZ_6500.items() if n])
def test_every_filter_setting(clock, identity, name, setting):
    chip, bus, sensor = wired(clock, identity, filter_hz=name)
    assert all(hz == pytest.approx(name, rel=0.08) for hz in chip.hz) and chip.reg[CONFIG] == setting


def test_a_real_reading_taken_on_this_robot():
    """The chip at power-on (2 g, 250 degrees/s), the board lying on a table, 23 December 2026."""
    raw = (2200, 720, 16612, 1792, 232, -43, 90)
    reading = converted(raw, CHIPS[MPU6500], 2, 250, mounting(["+x", "+y", "+z"]))
    assert math.hypot(*reading["accel"]) / G == pytest.approx(1.02, abs=0.005)
    assert reading["temp_c"] == pytest.approx(26.4, abs=0.05), "a warm room, as it was"
    assert converted(raw, CHIPS[MPU6050], 2, 250, mounting(["+x", "+y", "+z"]))["temp_c"] == pytest.approx(41.8, abs=0.05)
    assert all(abs(v) < math.radians(5) for v in reading["gyro"]), "a chip lying still, within its papers' offset"
    assert all(abs(v) < 10 for v in lean(reading["accel"])), "nearly level"
    assert reading["raw"] == raw


# ---------------------------------------------------------------- axes and angles

@pytest.mark.parametrize("pitch, roll", [(0, 0), (30, 0), (-30, 0), (0, 30), (0, -30), (0, 120), (0, -120), (0, 179),
                                         (45, 100), (-45, -100), (80, 10), (-80, 170), (20, -35)])
def test_known_pulls_give_known_angles_in_every_quarter_and_the_screen_shows_the_same(clock, pitch, roll):
    p, r = math.radians(pitch), math.radians(roll)
    chip, bus, sensor = settled(clock)
    chip.pull = (-math.sin(p), math.cos(p) * math.sin(r), math.cos(p) * math.cos(r))
    assert lean(sensor.read()["accel"]) == pytest.approx((pitch, roll), abs=0.05)
    body = SimHardware(sensors=Sensors({"imu": SETTINGS}, bus, clock))
    controller = Controller(MODEL, body)
    for _ in range(20):
        controller.tick(clock.now)
        clock.sleep(DT)
    assert controller.telemetry()["sense"]["tilt"] == pytest.approx([pitch, roll], abs=0.1)


def turned(axes, body):
    """What the chip feels along its own axes when the body feels this along its own: `axes` undone."""
    felt = [0.0, 0.0, 0.0]
    for value, (sign, name) in zip(body, axes):
        felt["xyz".index(name)] = value if sign == "+" else -value
    return tuple(felt)


ALL_WAYS = [[s + n for s, n in zip(signs, names)] for names in itertools.permutations("xyz")
            for signs in itertools.product("+-", repeat=3)]


def is_a_turn(axes):
    rows = [turned(axes, row) for row in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    (a, b, c), (d, e, f), (g, h, i) = rows
    return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g) == 1


def test_the_mounting_turns_the_chips_axes_into_the_bodys_for_every_way_it_can_sit(clock):
    ways = [axes for axes in ALL_WAYS if is_a_turn(axes)]
    assert len(ways) == 24
    for axes in ways:
        chip, bus, sensor = settled(clock, axes=axes)
        chip.pull, chip.turn = turned(axes, (0.1, 0.2, 0.9)), turned(axes, (10.0, 20.0, 30.0))
        reading = sensor.read()
        assert reading["accel"] == pytest.approx([v * G for v in (0.1, 0.2, 0.9)], abs=0.01), axes
        assert reading["gyro"] == pytest.approx([math.radians(v) for v in (10, 20, 30)], abs=0.001), axes
        assert reading["raw"][:3] == pytest.approx([v * 8192 for v in chip.pull], abs=2), "raw stays the chip's own"


@pytest.mark.parametrize("axes", [axes for axes in ALL_WAYS if not is_a_turn(axes)], ids="".join)
def test_a_mounting_that_is_a_mirror_image_is_refused(axes):
    """A slip at the bench: the tilt can look right with it while the turn rates have the wrong sign."""
    with pytest.raises(CannotStart, match="mirror"):
        mounting(axes)


@pytest.mark.parametrize("axes", [["+x", "+x", "+z"], ["+x", "+y"], ["x", "y", "z"], ["+x", "+y", "+w"], "+x+y+z", 3, None,
                                  ["+x", "+y", "+z", "+x"], [1, 2, 3], ["+xy", "+y", "+z"]], ids=str)
def test_a_mounting_that_makes_no_sense_is_refused(axes):
    with pytest.raises(CannotStart, match="axes"):
        mounting(axes)


# ---------------------------------------------------------------- when it goes wrong

@both
def test_a_chip_that_resets_itself_is_caught_within_a_second_and_set_up_afresh(clock, identity, caplog):
    bus = FakeBus()
    chip = bus.chips[0x68] = FakeMpu(clock, identity)
    box = Sensors({"imu": SETTINGS}, bus, clock)
    good = lambda r: r is not None and r["accel"] == pytest.approx((0, 0, G), abs=0.01)     # noqa: E731

    def run(seconds):
        out = []
        for _ in range(round(seconds / DT)):
            out.append((clock.now, box.read()["imu"]))
            clock.sleep(DT)
        return out
    assert all(good(r) for _, r in run(3.37)[5:]) and box.rests == 0
    chip.write(bytes((PWR_MGMT_1, 0x80)))               # what `i2cset -y 1 0x68 0x6B 0x80` does at the bench
    reset_at = clock.now
    with caplog.at_level(logging.INFO):
        after = run(4.0)
    gone = next(t for t, r in after if r is None)
    back = next(t for t, r in after if t > gone and good(r))
    assert gone - reset_at <= 1.0 and back - gone == pytest.approx(1.1, abs=0.05)
    assert all(good(r) for t, r in after if t >= back) and box.rests == 1
    # An MPU-6050 is asleep after a reset, so its bytes stand still, and that can show before the look does.
    assert "lost its settings" in caplog.text or (identity == MPU6050 and "is stuck" in caplog.text)
    assert "reading again" in caplog.text
    if identity == MPU6500:         # the reason for looking: it goes on sending, at twice the scale
        wrong = [r for t, r in after if t < gone]
        assert wrong and wrong[-1]["accel"][2] == pytest.approx(2 * G, abs=0.02)


def test_the_look_costs_one_short_message_a_second(clock):
    chip, bus, sensor = settled(clock)
    chip.log.clear()
    for _ in range(500):
        sensor.read()
        clock.sleep(DT)
    looks = [entry for entry in chip.log if entry != (DATA, 14)]
    assert set(looks) == {(ACCEL_CONFIG, 1)} and len(looks) in (9, 10) and len(chip.log) == 500 + len(looks)


def test_the_same_bytes_25_times_running_is_a_stuck_chip(clock):
    chip, bus, sensor = settled(clock)
    chip.noisy = False
    for _ in range(24):
        assert sensor.read()
    chip.turn = (1.0, 0.0, 0.0)                         # one other reading in between: it lives
    for _ in range(24):
        assert sensor.read()
    with pytest.raises(OSError, match="stuck"):
        sensor.read()


@pytest.mark.parametrize("number, kind", [(121, OSError), (errno.ETIMEDOUT, TimeoutError)])
def test_a_bus_error_reaches_the_container_as_it_is(clock, number, kind):
    chip, bus, sensor = settled(clock)

    def fails(*_):
        raise OSError(number, "stand-in")
    bus.write_read = fails
    with pytest.raises(kind) as e:
        sensor.read()
    assert isinstance(e.value, TimeoutError) == (kind is TimeoutError), "a time-out is what rests a sensor for 30 s"
    with pytest.raises(kind):
        Mpu(SETTINGS, bus, clock)


def test_it_is_the_driver_in_the_motion_sensors_slot_and_closing_it_says_nothing(clock):
    assert SLOTS["imu"] is Mpu
    chip, bus, sensor = settled(clock)
    chip.log.clear()
    sensor.close()
    assert chip.log == [] and not bus.closed


def test_a_robot_file_as_shipped_leaves_the_chip_alone(clock):
    assert MODEL.sensors["imu"]["enabled"] is False
    box = Sensors(MODEL.sensors, None, clock)           # no bus at all: touching it would be an error
    assert box.read() is None and box.rests == 0


# ---------------------------------------------------------------- on Linux's own calls

def test_write_read_is_one_transfer_on_the_kernels_side():
    """Through LinuxI2C and a stand-in for the kernel that takes the structures apart by its own layout."""
    from test_stop_in_time import the_pi
    with the_pi() as (hw, kernel, power, clock):
        chip = kernel.chips[0x68] = FakeMpu(clock)
        chip.pull = (0.0, -0.5, 1.0)
        bus = LinuxI2C(1)
        assert bus.write_read(0x68, bytes((WHO_AM_I,)), 1) == b"\x70"
        before = len(kernel.log)
        clock.sleep(0.1)
        data = bus.write_read(0x68, bytes((DATA,)), 14)
        assert mpu.counts(data)[:3] == (1, -8191, 16385)
        assert len(kernel.log) == before + 1
        assert kernel.time_out == 0.02, "the short time-out holds for this kind of message too"
        kernel.trouble = lambda address: ("hung", errno.ETIMEDOUT)
        with pytest.raises(TimeoutError):
            bus.write_read(0x68, bytes((DATA,)), 14)
        bus.close()


# ---------------------------------------------------------------- check

@both
def test_check_names_the_chip_and_shows_its_tilt_and_the_pull_along_its_own_axes(clock, identity):
    bus = FakeBus()
    chip = bus.chips[0x68] = FakeMpu(clock, identity)
    chip.pull = (math.cos(math.radians(10)), 0.0, -math.sin(math.radians(10)))
    lines = Mpu.check(dict(SETTINGS, axes=["+z", "-y", "+x"]), bus, clock, clock.sleep)
    name = "MPU-6500" if identity == MPU6500 else "MPU-6050"
    assert lines[0].startswith(f"{name} at 0x68 (identity 0x{identity:02x})")
    assert ("MPU-6050: not yet tried on a real chip" in lines[0]) == (identity == MPU6050)
    assert "nose 10.0 degrees down, right side  0.0 down" in lines[1]
    assert "x +0.98 g, y +0.00 g, z -0.17 g, together 1.00 g" in lines[2]
    assert "26.0 C" in lines[3]


def test_check_says_what_it_can_when_the_chip_is_another_or_a_setting_is_wrong(clock):
    bus = FakeBus()
    bus.chips[0x68] = FakeMpu(clock, 0x71)
    assert "an MPU-9250" in Mpu.check(SETTINGS, bus, clock, clock.sleep)[0]
    assert "mirror" in Mpu.check(dict(SETTINGS, axes=["-x", "+y", "+z"]), bus, clock, clock.sleep)[0]
    bus.dead.add(0x68)
    box = Sensors({"imu": SETTINGS}, bus, clock)
    assert box.check()[0] == "motion sensor: could not ask (OSError: [Errno 121] Remote I/O error)"


def test_one_reading_as_text(clock):
    chip, bus, sensor = settled(clock)
    p = math.radians(5)
    chip.pull, chip.noisy = (math.sin(p), 0.0, math.cos(p)), False
    text = Mpu.sense(sensor.read())
    assert text.startswith("nose  5.0 degrees up, right side  0.0 down") and "+9.77 m/s2" in text and "26.0 C" in text


# ---------------------------------------------------------------- sense, and both kinds of bus traffic

@pytest.fixture
def board(monkeypatch, tmp_path, clock):
    """A Pi whose motion sensor is switched on in local.toml, seen from the command line. -> its bus"""
    bus = FakeBus()
    bus.chips[0x68] = FakeMpu(clock)
    (tmp_path / "local.toml").write_text("[sensors.imu]\nenabled = true\n")
    monkeypatch.setattr(cli, "LOCAL_CONFIG", tmp_path / "local.toml")
    monkeypatch.setattr(pi, "LinuxI2C", lambda number: bus)
    monkeypatch.setattr(pi, "_gpiozero_pins", lambda *_: pytest.fail("it claimed a pin"))
    monkeypatch.setattr(Sensors.__init__, "__defaults__", (None, clock, None))
    monkeypatch.setattr(cli._sense_until_told, "__defaults__", (clock, clock.sleep))
    monkeypatch.setattr(cli, "_typed", lambda: None)
    return bus


def traffic(capsys, *more):
    code = cli.main(["sense", "--board-traffic", "--seconds", "2", *more])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_board_traffic_sends_both_boards_what_release_sends_and_reads_the_sensor(capsys, board):
    for address in (0x40, 0x41):
        PCA9685(board, address, sleep=lambda s: None)       # as an earlier program left them
    board.writes.clear()
    code, out, err = traffic(capsys)
    assert code == 0 and err == "" and board.closed
    assert "100 updates: 0 of 200 messages to the servo boards failed; 95 readings of the motion sensor, 0 failed reads" in out
    to_the_boards = [w for w in board.writes if w[0] != 0x68]
    released = FakeBus()
    release = PCA9685(released, 0x40, sleep=lambda s: None)
    released.writes.clear()
    release.set({}, force=True)
    [(_, what_release_sends)] = released.writes
    assert to_the_boards == [(address, what_release_sends) for address in (0x41, 0x40)] * 100
    assert what_release_sends[1:] == 16 * NO_SIGNAL


def test_board_traffic_counts_what_fails(capsys, board):
    board.dead.add(0x40)
    silent = traffic(capsys)
    assert silent[0] == 1 and "a servo board doesn't answer" in silent[2] and board.writes == []
    board.dead.clear()
    write, sent = board.write, []

    def lossy(address, data):
        sent.append(address)
        if len(sent) == 30:
            raise OSError(121, "Remote I/O error")
        write(address, data)
    board.write = lossy
    code, out, _ = traffic(capsys)
    assert code == 1 and "1 of 200 messages to the servo boards failed (the last: OSError" in out


@pytest.mark.parametrize("address", [0x40, 0x41])
def test_board_traffic_will_not_start_while_a_board_drives_a_servo(capsys, board, address):
    """It claims no pin, so nothing else would keep it from dropping a robot that the program holds up."""
    PCA9685(board, address, sleep=lambda s: None).set({15: 90.0})
    board.writes.clear()
    code, out, err = traffic(capsys)
    assert code == 1 and "giving a servo its position" in err and "Nothing was sent" in err
    assert "release lets go of the servos AT ONCE" in err and "drops" in err, "the way out it names can drop a robot too"
    assert board.writes == [] and board.chips[address].pulse_us(15) is not None and board.closed


def test_a_board_that_just_got_its_power_drives_nothing():
    bus = FakeBus()
    bus.chips[0x40] = FakePCA9685()
    assert not pi.is_driving(bus, 0x40)


def test_board_traffic_needs_the_motion_sensor_and_the_real_board(capsys, board, monkeypatch, tmp_path):
    for argv in (["sense", "--sim", "--board-traffic"], ["--board-traffic"], ["check", "--board-traffic"]):
        assert cli.main(argv) == 2
        assert "only goes with sense on the robot itself" in capsys.readouterr().err
    (tmp_path / "local.toml").write_text("")
    code, _, err = traffic(capsys)
    assert code == 1 and "switched off" in err and board.writes == []


# ---------------------------------------------------------------- a recording, through the driver again

def replayed(recording):
    """The angles the real driver makes of a file that `sense --record` wrote: [(t, pitch, roll)]. The recorded
    counts go back into a stand-in's registers, and each is read out again."""
    settings, rows = recording["settings"]["imu"], recording["readings"]["imu"]
    clock = Clock(rows[0]["t"] - 0.1)
    bus = FakeBus()
    chip = bus.chips[0x68] = FakeMpu(clock)
    sensor = Mpu(settings, bus, clock)
    chip._sample = lambda: None
    out = []
    for row in rows:
        clock.now = row["t"]
        chip.reg[DATA:DATA + 14] = b"".join(v.to_bytes(2, "big", signed=True) for v in row["raw"])
        reading = sensor.read()                     # raises if 25 in a row are the same
        assert reading["raw"] == tuple(row["raw"])
        out.append((row["t"], *lean(reading["accel"])))
    return out


def by_the_phone(recording, still_s=2.0):
    """[(the phone's two angles, the driver's)] at each note "pitch roll" typed beside the readings, as an
    average over the time before it."""
    angles, out = replayed(recording), []
    for t, note in recording["notes"]:
        pitch, roll = (float(v) for v in note.split())
        still = [(p, r) for at, p, r in angles if t - still_s <= at <= t]
        out.append(((pitch, roll), tuple(sum(v) / len(still) for v in zip(*still))))
    return out


def test_what_sense_records_goes_through_the_driver_again_and_gives_the_angles_typed(capsys, board, clock, monkeypatch, tmp_path):
    """Ready for the recording from the real chip (tests/data/mpu_on_a_pi.json), which the bench makes."""
    poses = {3.0: (0, 0), 6.0: (10, 0), 9.0: (-20, 0), 12.0: (0, 30)}
    start = clock.now

    def typed():
        at = round(clock.now - start, 2)
        due = next((pose for end, pose in poses.items() if at < end), (0, 0))
        p, r = (math.radians(v) for v in due)
        board.chips[0x68].pull = (-math.sin(p), math.cos(p) * math.sin(r), math.cos(p) * math.cos(r))
        end = next((end for end in poses if at == pytest.approx(end - DT)), None)
        return end and "{} {}".format(*poses[end])
    monkeypatch.setattr(cli, "_typed", typed)
    file = tmp_path / "run.json"
    assert cli.main(["sense", "--seconds", "13", "--record", str(file)]) == 0
    capsys.readouterr()
    compared = by_the_phone(json.loads(file.read_text()))
    assert [phone for phone, _ in compared] == [(0, 0), (10, 0), (-20, 0), (0, 30)]
    for phone, ours in compared:
        assert ours == pytest.approx(phone, abs=0.1)
