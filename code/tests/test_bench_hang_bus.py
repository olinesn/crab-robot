"""bench/hang_bus.py, which hangs the robot's real bus: on stand-ins, because a mistake in it would leave
the real clock line held low, or measure nothing."""
import importlib.util
import json
from pathlib import Path

import pytest

from test_stop_in_time import HUNG, PROMISE_S, all_of, the_pi

SCRIPT = Path(__file__).resolve().parents[1] / "bench" / "hang_bus.py"
spec = importlib.util.spec_from_file_location("hang_bus", SCRIPT)
hang_bus = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hang_bus)

GPIO3_CONTROL, LEVELS = 0x1C, 0x10008       # kernel: gpio * 8 + 4, and the bank's inputs
AS_I2C = 0x0000_0083                        # function 3, and one of the filter bits that must survive


class Pins:
    """The Pi 5's pin registers, as far as the script uses them. The line reads low while it is told to."""

    def __init__(self, control=AS_I2C):
        self.memory = bytearray(hang_bus.SIZE)
        self.set(GPIO3_CONTROL, control)
        self.set(LEVELS, 0xFFFF_FFFF)

    def get(self, at):
        return int.from_bytes(self.memory[at:at + 4], "little")

    def set(self, at, value):
        self.memory[at:at + 4] = value.to_bytes(4, "little")

    @property
    def held(self):
        return self.get(GPIO3_CONTROL) >> 12 & 0xF == 0b1110        # puts out: yes (3), low (2)


def test_it_holds_only_the_clock_line_and_lets_go_of_it_after_that_time():
    pins, said, slept = Pins(), [], []

    def sleep(s):
        slept.append((s, pins.held))
        assert pins.get(GPIO3_CONTROL) & 0xFFF == AS_I2C, "the I2C controller stays connected"

    before = bytes(pins.memory)
    hang_bus.hold(hang_bus.ClockLine(pins.memory), 3, sleep=sleep, clock=lambda: 7.0, say=lambda s, flush: said.append(s))
    assert slept == [(3, True)] and bytes(pins.memory) == before, "and every register is as it was"
    assert [sorted(json.loads(s)) for s in said] == [["held", "low"], ["let_go", "low"]]


@pytest.mark.parametrize("ending", [KeyboardInterrupt, SystemExit, RuntimeError])
def test_it_lets_go_of_the_line_however_it_ends(ending):
    pins = Pins()

    def sleep(s):
        assert pins.held
        raise ending

    with pytest.raises(ending):
        hang_bus.hold(hang_bus.ClockLine(pins.memory), 3, sleep=sleep, say=lambda *a, **k: None)
    assert not pins.held


def test_it_changes_nothing_on_a_pin_that_is_not_the_clock():
    pins = Pins(control=0x85)               # function 5: a plain pin
    before = bytes(pins.memory)
    with pytest.raises(SystemExit, match="not the I2C clock"):
        hang_bus.hold(hang_bus.ClockLine(pins.memory), 3, sleep=lambda s: pytest.fail("it went on"))
    assert bytes(pins.memory) == before


def test_what_it_measures_on_a_bus_that_hangs():
    with the_pi() as (hw, kernel, power, clock):
        bus = hang_bus.Watched(hw.bus, clock)
        for board in (*hw.boards, hw.adc):
            board.bus = bus
        held, let_go = clock.now + 2.0, clock.now + 5.0
        kernel.trouble = lambda address: HUNG if held <= clock.now < let_go else None
        off = hang_bus.watch(hw, bus, clock.now + 6.0, clock=clock, sleep=clock.sleep)
        assert power.cut_at == [off]
        numbers = hang_bus.report(bus.messages, held, let_go, off)
    assert numbers["errors"] == [110] and numbers["power_off_after_s"] <= PROMISE_S
    assert numbers["longest_failed_ms"] == pytest.approx(45, abs=0.1), "what the stand-in takes"
    assert numbers["longest_before_ms"] < 2 and numbers["messages_before"] > 50
    assert numbers["failed_messages"] == len(numbers["failed_ms"]) >= 2


def test_it_says_so_if_servo_power_never_went_off():
    with the_pi() as (hw, kernel, power, clock):
        bus = hang_bus.Watched(hw.bus, clock)
        off = hang_bus.watch(hw, bus, clock.now + 1.0, clock=clock, sleep=clock.sleep)
        assert off is None and hang_bus.report(bus.messages, clock.now, clock.now, off)["power_off_after_s"] is None
        kernel.trouble = all_of(None)
