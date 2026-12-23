"""The ultrasonic sensor's driver (crab/hardware/ranger.py) against a stand-in for the sensor and its two
pins. No GPIO library is needed or imported. Time is a number: the stand-in and the driver's own questions
about the time move it by microseconds, the test by updates."""
import errno
import sys
import types

import pytest

from crab.hardware import CannotStart, ranger, sensors
from crab.hardware.ranger import Ranger
from crab.hardware.sensors import Sensors
from helpers import DT, Bench, Clock

SETTINGS = {"enabled": True, "trigger_pin": 27, "echo_pin": 22, "max_cm": 300, "every_updates": 5}
UNPLUGGED, HANGS = "unplugged", "hangs"


class Ticking(Clock):
    """A clock that also moves by itself: asking for the time takes a microsecond."""

    def __call__(self):
        self.now += 1e-6
        return self.now


class Sonar:
    """An HC-SR04 and its two pins. `ahead` is what it finds at each ping: a distance in cm, UNPLUGGED, or
    HANGS (its echo pin goes up and stays up). The last one goes on for ever."""

    def __init__(self, clock, *ahead):
        self.clock, self.ahead = clock, list(ahead)
        self.pings, self.looks, self.pulses = [], [], []        # when; when; how long the trigger was up, in s
        self.waiting = []                                       # edges the kernel keeps: (up?, when in ns)
        self.level_edges = []                                   # every edge ever, for the pin's level
        self.up_at, self.closed = None, 0
        self.trigger_is_up = False

    def __call__(self, trigger, echo):
        self.numbers = (trigger, echo)
        return self

    def edge(self, up, at):
        self.waiting.append((up, round(at * 1e9)))
        self.level_edges.append((up, at))

    def trigger(self, up):
        self.clock.now += 2e-6
        if up:
            self.up_at = self.clock.now
        elif self.trigger_is_up:
            self.pulses.append(self.clock.now - self.up_at)
            self.pings.append(self.clock.now)
            found = self.ahead.pop(0) if len(self.ahead) > 1 else self.ahead[0]
            if found != UNPLUGGED and not self.echo_is_high():
                rise = self.clock.now + 0.00045
                self.edge(True, rise)
                if found != HANGS:
                    self.edge(False, rise + found * 58e-6)
        self.trigger_is_up = up

    def echo_is_high(self):
        past = [up for up, at in self.level_edges if at <= self.clock.now]
        return bool(past) and past[-1]

    def edges(self):
        self.looks.append(self.clock.now)
        now = [e for e in self.waiting if e[1] <= self.clock.now * 1e9]
        self.waiting = self.waiting[len(now):]
        return now

    def close(self):
        self.closed += 1


def made(*ahead, **settings):
    clock = Ticking()
    sonar = Sonar(clock, *ahead)
    return Ranger({**SETTINGS, **settings}, None, clock, sonar), sonar, clock


def updates(driver, clock, seconds):
    """Read it 50 times a second for this long. -> what it gave, update by update"""
    start, out = clock.now, []
    for i in range(round(seconds / DT)):
        clock.now = max(clock.now, start + i * DT)
        out.append(driver.read())
    clock.now = max(clock.now, start + seconds)
    return out


def different(readings):
    """The readings, each once."""
    return list({r["t"]: r for r in readings if r}.values())


# ---------------------------------------------------------------- edges become distances

# 173.0 and 173.5 are the ends of what 60 pings gave on this robot's Pi, 23 December 2026 (sensors.md)
@pytest.mark.parametrize("cm", [2.0, 10.0, 118.0, 173.0, 173.5, 299.9])
def test_the_length_of_the_echo_gives_the_distance(cm):
    driver, sonar, clock = made(cm)
    readings = updates(driver, clock, 1.0)
    assert [r["state"] for r in different(readings)] == ["ok"] * 9
    assert [r["cm"] for r in different(readings)] == pytest.approx([cm] * 9, abs=0.01)


def test_the_echo_is_timed_by_the_kernel_not_by_when_the_loop_looks():
    driver, sonar, clock = made(100.0)
    updates(driver, clock, 0.1)
    clock.now += 0.3                                    # the loop is held up with the echo waiting
    assert driver.read() is None, "this is the first call after the ping"
    reading = driver.read()
    assert reading["cm"] == pytest.approx(100.0, abs=0.01), "and it isn't taken for an echo that never came"
    assert reading["t"] == pytest.approx(sonar.pings[0] + 0.00045 + 0.0058, abs=1e-6), "when it was heard"


def test_a_reading_keeps_the_raw_times_so_that_a_recording_can_be_replayed():
    driver, sonar, clock = made(100.0)
    ping, rise, fall = updates(driver, clock, 0.2)[-1]["raw"]
    assert all(type(t) is int for t in (ping, rise, fall))
    assert ping / 1e9 == pytest.approx(sonar.pings[0], abs=2e-5) and (fall - rise) / 58000 == pytest.approx(100.0, abs=0.01)


def test_the_same_reading_comes_again_until_there_is_a_newer_one():
    driver, sonar, clock = made(50.0, 60.0)
    given = updates(driver, clock, 0.4)
    assert [None if r is None else round(r["cm"]) for r in given] == [None] * 6 + [50] * 5 + [60] * 9
    assert len({r["t"] for r in given if r}) == 3


def test_nothing_is_smoothed():
    driver, sonar, clock = made(200.0, 20.0, 200.0)
    assert [round(r["cm"]) for r in different(updates(driver, clock, 0.5))] == [200, 20, 200, 200]


# ---------------------------------------------------------------- when it pings and looks

def test_it_pings_every_fifth_update_and_looks_from_the_second_update_after():
    driver, sonar, clock = made(100.0)
    start = clock.now
    updates(driver, clock, 0.5)
    assert [round((t - start) / DT) for t in sonar.pings] == [4, 9, 14, 19, 24]
    assert [round((t - start) / DT) for t in sonar.looks] == [6, 11, 16, 21], "one look is enough, and none comes sooner"


def test_the_trigger_is_held_for_at_least_10_us():
    driver, sonar, clock = made(100.0)
    updates(driver, clock, 2.0)
    assert len(sonar.pulses) == 20 and min(sonar.pulses) >= 10e-6 and max(sonar.pulses) < 30e-6
    assert not sonar.trigger_is_up


@pytest.mark.parametrize("every", [1, 2, 3])
def test_pings_are_never_closer_together_than_the_sensor_asks_for(every):
    driver, sonar, clock = made(10.0, every_updates=every)
    updates(driver, clock, 2.0)
    gaps = [b - a for a, b in zip(sonar.pings, sonar.pings[1:])]
    assert min(gaps) >= 0.06 and max(gaps) < 0.13


def test_no_ping_while_the_echo_is_still_high():
    driver, sonar, clock = made(0.2 / 58e-6, 50.0)      # an echo of 200 ms, as some of these sensors give
    start = clock.now
    readings = updates(driver, clock, 0.6)
    assert [round((t - start) / DT) for t in sonar.pings[:2]] == [4, 19], "it ends in update 15: the next turn is 19"
    assert [r["state"] for r in different(readings)] == ["no_echo", "ok", "ok"]


# ---------------------------------------------------------------- no echo, and no answer

def test_an_echo_longer_than_max_cm_is_no_echo():
    driver, sonar, clock = made(300.5, 299.5)
    first, second = different(updates(driver, clock, 0.3))
    assert first["state"] == "no_echo" and first["cm"] is None
    assert second["state"] == "ok"
    driver, sonar, clock = made(100.5, max_cm=100)
    assert {r["state"] for r in different(updates(driver, clock, 0.3))} == {"no_echo"}


def test_an_echo_line_that_never_rises_is_no_reading_and_it_pings_again_at_the_next_turn():
    driver, sonar, clock = made(50.0, UNPLUGGED, UNPLUGGED, 60.0)
    start = clock.now
    given = updates(driver, clock, 0.6)
    assert [None if r is None else round(r["cm"]) for r in given] == [None] * 6 + [50] * 6 + [None] * 9 + [60] * 9
    assert [round((t - start) / DT) for t in sonar.pings] == [4, 9, 14, 19, 24, 29]


def test_an_echo_line_that_stays_high_is_no_reading_and_gets_one_ping_a_second():
    driver, sonar, clock = made(50.0, HANGS)
    start = clock.now
    given = updates(driver, clock, 6.0)
    second_ping = sonar.pings[1] - start
    at_none = next(i for i, r in enumerate(given) if i > 10 and r is None) * DT
    assert at_none - second_ping == pytest.approx(1.0, abs=0.03), "until then the last reading, which is ageing"
    assert given[-1] is None and given[int(at_none / DT):] == [None] * (300 - round(at_none / DT))
    gaps = [b - a for a, b in zip(sonar.pings[1:], sonar.pings[2:])]
    assert len(gaps) == 5 and all(1.0 <= gap <= 1.15 for gap in gaps)


def test_a_line_that_is_let_go_again_reads_at_once():
    driver, sonar, clock = made(HANGS, 70.0)
    updates(driver, clock, 2.5)
    assert driver.why == ranger.STAYS_HIGH
    sonar.edge(False, clock.now)
    assert updates(driver, clock, 0.4)[-1]["cm"] == pytest.approx(70.0, abs=0.01)
    assert driver.why is None


def test_a_line_that_is_high_from_the_start_is_treated_the_same():
    driver, sonar, clock = made(70.0)
    sonar.edge(True, clock.now)
    start = clock.now
    assert updates(driver, clock, 4.0) == [None] * 200
    assert sonar.pings[0] - start > 1.0 and len(sonar.pings) == 3


def test_edges_from_before_a_ping_are_not_its_echo():
    driver, sonar, clock = made(UNPLUGGED, 80.0)
    updates(driver, clock, 0.17)                        # the first ping is given up; the second comes at 0.18
    sonar.edge(True, clock.now)
    sonar.edge(False, clock.now + 0.001)
    assert [r["cm"] for r in different(updates(driver, clock, 0.15))] == pytest.approx([80.0], abs=0.01)


# ---------------------------------------------------------------- what it will not start with

@pytest.mark.parametrize("wrong", [{"trigger_pin": 4}, {"echo_pin": 4}, {"trigger_pin": 17}, {"trigger_pin": 2}, {"echo_pin": 3},
                                   {"trigger_pin": None}, {"echo_pin": "22"}, {"echo_pin": True}, {"echo_pin": 27},
                                   {"every_updates": 0}, {"every_updates": "5"},
                                   {"max_cm": "300"}, {"max_cm": 0}, {"max_cm": float("nan")}])
def test_a_wrong_setting_claims_no_pin(wrong):
    """Above all a trigger pin of 4: a trigger rests low, and low on that pin switches the servos on."""
    with pytest.raises(CannotStart) as said:
        Ranger({**SETTINGS, **wrong}, None, Clock(), lambda *_: pytest.fail("it claimed a pin"))
    assert next(iter(wrong)) in str(said.value)


def test_a_refused_pin_is_named_with_the_reason():
    with pytest.raises(CannotStart, match="trigger_pin = 4 is the pin of servo power"):
        Ranger({**SETTINGS, "trigger_pin": 4})


def test_an_echo_pin_with_nothing_on_it_is_allowed_and_gives_no_reading():
    """The bench's "no reading" check sets it so."""
    driver, sonar, clock = made(UNPLUGGED, echo_pin=26)
    assert sonar.numbers == (27, 26) and updates(driver, clock, 2.0) == [None] * 100


def test_the_pins_it_never_touches_are_those_of_the_robot_file(model):
    hw = model.hardware
    assert {hw["servo_power_pin"], hw["buzzer_pin"]} <= set(ranger.NOT_OURS)
    settings = model.sensors["range"]
    clock = Ticking()
    sonar = Sonar(clock, 50.0)
    Ranger(settings, None, clock, sonar)
    assert sonar.numbers == (settings["trigger_pin"], settings["echo_pin"]) == (27, 22)


def test_close_leaves_the_trigger_low_and_frees_the_pins():
    driver, sonar, clock = made(50.0)
    sonar.trigger(True)
    driver.close()
    assert not sonar.trigger_is_up and sonar.closed == 1


def test_close_frees_the_pins_even_if_the_trigger_fails():
    driver, sonar, clock = made(50.0)

    def fails(up):
        raise OSError(errno.EIO, "gone")
    sonar.trigger = fails
    with pytest.raises(OSError):
        driver.close()
    assert sonar.closed == 1


# ---------------------------------------------------------------- the GPIO library, played by a stand-in

class FakeGpiod:
    """libgpiod version 2, as far as the driver uses it. Its calls and names are those that worked on the
    robot's Pi on 23 December 2026 (libgpiod 2.2.1)."""

    def __init__(self, chips, error=None):
        self.chips, self.error, self.asked, self.released = chips, error, None, 0
        self.values, self.events = {}, []
        fake = self

        class Chip:
            def __init__(self, path):
                if fake.chips[path] is None:
                    raise PermissionError(errno.EACCES, "Permission denied")
                self.path = path

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def get_info(self):
                return types.SimpleNamespace(label=fake.chips[self.path])
        self.Chip = Chip
        self.line = types.SimpleNamespace(
            Clock=types.SimpleNamespace(MONOTONIC="monotonic"), Edge=types.SimpleNamespace(BOTH="both"),
            Direction=types.SimpleNamespace(OUTPUT="out", INPUT="in"),
            Value=types.SimpleNamespace(ACTIVE="active", INACTIVE="inactive"))
        self.Type = types.SimpleNamespace(RISING_EDGE="rising", FALLING_EDGE="falling")
        self.LineSettings = lambda **settings: settings

    def request_lines(self, path, consumer, config):
        if self.error:
            raise self.error
        self.asked = (path, config)
        return self

    def set_value(self, line, value):
        self.values[line] = value

    def get_value(self, line):
        return self.values.get(line, "inactive")

    def wait_edge_events(self, timeout=None):
        assert timeout == 0, "anything else can hold the loop up, and None waits for ever"
        return bool(self.events)

    def read_edge_events(self):
        assert self.events, "with none there, it would wait for one"
        events, self.events = self.events, []
        return [types.SimpleNamespace(event_type=kind, Type=self.Type, timestamp_ns=at) for kind, at in events]

    def release(self):
        self.released += 1


@pytest.fixture
def library(monkeypatch):
    """Put this in the place of gpiod. None: it isn't installed."""
    def put(fake):
        monkeypatch.setitem(sys.modules, "gpiod", fake)
        monkeypatch.setitem(sys.modules, "gpiod.line", getattr(fake, "line", None))
        chips = getattr(fake, "chips", {})
        monkeypatch.setattr(ranger.glob, "glob", lambda pattern: list(chips))
        return fake
    return put


@pytest.mark.parametrize("chips, chosen", [
    ({"/dev/gpiochip0": "pinctrl-rp1", "/dev/gpiochip10": "gpio-brcmstb@107d508500"}, "/dev/gpiochip0"),
    ({"/dev/gpiochip0": "gpio-brcmstb@107d508500", "/dev/gpiochip4": "pinctrl-rp1"}, "/dev/gpiochip4"),
    ({"/dev/gpiochip0": "pinctrl-bcm2711"}, "/dev/gpiochip0"), ({"/dev/gpiochip1": None}, "/dev/gpiochip0"), ({}, "/dev/gpiochip0")])
def test_it_claims_its_two_pins_on_the_chip_with_the_header_and_nothing_else(library, chips, chosen):
    fake = library(FakeGpiod(chips))
    driver = Ranger(SETTINGS, None, Ticking())
    path, config = fake.asked
    assert path == chosen and set(config) == {27, 22}
    assert config[27] == {"direction": "out", "output_value": "inactive"}
    assert config[22] == {"direction": "in", "edge_detection": "both", "event_clock": "monotonic"}
    driver.close()
    assert fake.values[27] == "inactive" and fake.released == 1


def test_a_ping_through_the_library(library):
    fake = library(FakeGpiod({}))
    clock = Ticking()
    driver = Ranger(SETTINGS, None, clock)
    updates(driver, clock, 5 * DT)
    rise = round(clock.now * 1e9)
    fake.events = [("rising", rise), ("falling", rise + 5_800_000)]
    assert updates(driver, clock, 2 * DT)[-1]["cm"] == pytest.approx(100.0)
    fake.values[22] = "active"
    assert updates(driver, clock, 2.0)[-1] is None and driver.why == ranger.STAYS_HIGH


@pytest.mark.parametrize("fake, says", [
    (None, "apt install python3-libgpiod"),
    (types.SimpleNamespace(__version__="1.6.3"), "version 1"),
    (FakeGpiod({}, OSError(errno.EBUSY, "Device or resource busy")), "held by another program"),
    (FakeGpiod({}, PermissionError(errno.EACCES, "Permission denied")), "gpio group")],
    ids=["no library", "version 1", "pins held", "no permission"])
def test_what_keeps_it_from_starting_is_said_and_leaves_the_walk_alone(library, model, fake, says):
    library(fake)
    with pytest.raises(CannotStart, match=says):
        Ranger(SETTINGS)
    assert says in Ranger.check(SETTINGS)[0]
    without, bench = Bench(model), Bench(model)
    bench.hw.sensors = Sensors({"range": SETTINGS}, clock=bench.clock, slots={"range": Ranger})
    for one in (without, bench):
        one.stand()
        one.run(70)
    assert bench.hw.angles == without.hw.angles and bench.c.mode == "active" and bench.c.fault is None
    assert bench.c.telemetry()["sense"] == {"range": None}
    assert 3 <= bench.hw.sensors.rests <= 4, "tried again every 30 s, no more often"


def test_another_error_from_the_library_is_a_failed_read_not_a_reason_to_wait_30_s(library):
    library(FakeGpiod({}, OSError(errno.EIO, "Input/output error")))
    with pytest.raises(OSError):
        Ranger(SETTINGS)


# ---------------------------------------------------------------- the whole way to the screen

def test_the_distance_reaches_the_state_message(model, monkeypatch):
    bench = Bench(model, clock=Ticking())
    sonar = Sonar(bench.clock, 118.04)
    monkeypatch.setattr(ranger, "_gpiod_pins", sonar)
    assert sensors.SLOTS["range"] is Ranger
    bench.hw.sensors = Sensors({"range": SETTINGS}, clock=bench.clock)
    bench.run(0.5)
    assert bench.c.telemetry()["sense"] == {"range": ["ok", 118.0]}
    sonar.ahead = [2000.0]                              # nothing in reach: an echo of 116 ms
    bench.run(0.8)
    assert bench.c.telemetry()["sense"] == {"range": ["ok", 118.0]}, "the nearest of the last second"
    bench.run(0.8)
    assert bench.c.telemetry()["sense"] == {"range": ["no_echo", 300]}
    sonar.ahead = [UNPLUGGED]
    bench.run(1.5)
    assert bench.c.telemetry()["sense"] == {"range": None}
    assert bench.hw.sensors.rests == 0, "none of this is a failure of the driver"
    bench.hw.close()
    assert sonar.closed == 1


# ---------------------------------------------------------------- check and sense

@pytest.mark.parametrize("ahead, says", [
    ([43.21], ["43.2 to 43.2 cm (10 pings: 10 heard, 0 with no echo, 0 with no answer at all)"]),
    ([43.21, 45.0, 400.0], ["43.2 to 45.0 cm (10 pings: 2 heard, 8 with no echo, 0 with no answer at all)", "not \"clear\""]),
    ([400.0], ["no echo (10 pings: 0 heard, 10 with no echo", "not \"clear\""]),
    ([UNPLUGGED], ["the echo line never rose"]), ([HANGS], ["the echo line stays high"]),
    ([50.0, UNPLUGGED], ["50.0 to 50.0 cm (10 pings: 1 heard, 0 with no echo, 9 with no answer at all)", "never rose"])],
    ids=["heard", "now and then", "no echo", "unplugged", "hangs", "a loose wire"])
def test_check_says_what_came_back(monkeypatch, ahead, says):
    clock = Ticking()
    sonar = Sonar(clock, *ahead)
    monkeypatch.setattr(ranger, "_gpiod_pins", sonar)
    start = clock.now
    lines = Ranger.check(SETTINGS, None, clock, clock.sleep)
    assert len(lines) == len(says) and all(part in line for part, line in zip(says, lines)), lines
    assert clock.now - start < 2.3 and sonar.closed == 1


def test_sense_shows_the_distance_and_how_long_the_echo_lasted():
    driver, sonar, clock = made(100.0, 1000.0)
    first, second = different(updates(driver, clock, 0.35))[:2]
    assert Ranger.sense(first) == "100.0 cm   (echo 5.80 ms)"
    assert Ranger.sense(second) == "no echo   (echo 58.00 ms)"
