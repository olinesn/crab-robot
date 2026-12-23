"""Hang the robot's real I2C bus for a few seconds, and see how soon servo power goes off.

  python3 bench/hang_bus.py measure           run the board driver, hang the bus for 3 s, print what happened
  python3 bench/hang_bus.py measure --old     the same with Linux's own time-out of 1 s, to compare
  python3 bench/hang_bus.py hold 10           only hang the bus for 10 s, while something else runs
  python3 bench/hang_bus.py let-go            in case it was killed while it held the line

On the Pi, from ~/crab-robot, with switch S2 (LOAD) off. For `measure`, stop the robot program first. It
switches the servo supply on through the program's own power pin, but no servo gets a signal.

How it hangs the bus: it tells the Pi's own pin for the clock line (GPIO3) to pull the line low, while the
I2C controller stays connected to that pin. That is what a chip that got stuck does. An I2C line has a
resistor that pulls it up, and everything on it only ever pulls it down, so nothing works against anything.
No wire is needed. Only for a Raspberry Pi 5.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import mmap
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# The Pi 5's pins sit in its RP1 chip. Where its registers are, and what the bits mean: the kernel's
# drivers/pinctrl/pinctrl-rp1.c and its bcm2712-rpi-5-b.dts (which gives the group "gpio" /dev/gpiomem0).
REGISTERS, SIZE = "/dev/gpiomem0", 0x30000
CLOCK_PIN = 3
CONTROL = CLOCK_PIN * 8 + 4             # this pin's control register
LEVELS = 0x10000 + 8                    # what every pin of the header reads right now, one bit each
FUNCTION, I2C = 0x1F, 3                 # the lowest bits say what the pin is connected to; 3 = I2C on GPIO3
OVERRIDES = 0xF000                      # bits 12-13: what the pin puts out; 14-15: whether it puts it out
PULL_LOW = 2 << 12 | 3 << 14            # low, and yes


class ClockLine:
    """The bus's clock line, as its own pin on the Pi can hold it."""

    def __init__(self, memory):
        self._registers = memoryview(memory).cast("I")      # the chip wants whole 32-bit words

    def _control(self):
        return self._registers[CONTROL // 4]

    def is_low(self):
        return not self._registers[LEVELS // 4] >> CLOCK_PIN & 1

    def hold(self):
        now = self._control()
        if now & FUNCTION != I2C:
            raise SystemExit(f"GPIO{CLOCK_PIN} is not the I2C clock here (its function is {now & FUNCTION}, not {I2C}). "
                             "Is this a Raspberry Pi 5 with I2C switched on? Nothing was changed.")
        self._registers[CONTROL // 4] = now & ~OVERRIDES | PULL_LOW

    def let_go(self):
        self._registers[CONTROL // 4] = self._control() & ~OVERRIDES

    def close(self):
        self._registers.release()


@contextlib.contextmanager
def clock_line():
    fd = os.open(REGISTERS, os.O_RDWR | os.O_SYNC)
    try:
        with mmap.mmap(fd, SIZE) as memory:
            line = ClockLine(memory)
            try:
                yield line
            finally:
                line.close()
    finally:
        os.close(fd)


def hold(line, seconds, sleep=time.sleep, clock=time.monotonic, say=print):
    """Hold the clock line low for this long, and let go of it however this ends."""
    try:
        line.hold()
        say(json.dumps({"held": clock(), "low": line.is_low()}), flush=True)
        sleep(seconds)
    finally:
        line.let_go()
    say(json.dumps({"let_go": clock(), "low": line.is_low()}), flush=True)


class Watched:
    """An I2C bus that notes every message: when it began, how long it took, and the error it ended with."""

    def __init__(self, bus, clock=time.monotonic):
        self._bus, self._clock, self.messages = bus, clock, []

    def _note(self, message, *args):
        began, error = self._clock(), None
        try:
            return message(*args)
        except OSError as e:
            error = e.errno
            raise
        finally:
            self.messages.append((began, self._clock() - began, error))

    def write(self, address, data):
        return self._note(self._bus.write, address, data)

    def read(self, address, n):
        return self._note(self._bus.read, address, n)

    def close(self):
        self._bus.close()


def watch(hw, bus, until, clock=time.monotonic, sleep=time.sleep):
    """Keep the boards going as the control loop does, 50 times a second, and let go when the driver says so.
    -> when servo power went off, or None if it never did."""
    hw.set_servo_power(True)
    while clock() < until:
        due = clock() + 0.02
        try:
            hw.write_servos({})                 # no servo gets a signal
        except OSError:
            hw.set_servo_power(False)
            return clock()
        sleep(max(0.0, due - clock()))
    return None


def report(messages, held, let_go, off):
    """What happened, as numbers."""
    hung = [m for m in messages if held <= m[0] < let_go and m[2] is not None]
    fine = [m for m in messages if m[0] < held and m[2] is None]
    return {
        "messages_before": len(fine), "longest_before_ms": round(1000 * max((m[1] for m in fine), default=0), 2),
        "failed_messages": len(hung), "errors": sorted({m[2] for m in hung}),
        "shortest_failed_ms": round(1000 * min((m[1] for m in hung), default=0), 1),
        "longest_failed_ms": round(1000 * max((m[1] for m in hung), default=0), 1),
        "power_off_after_s": None if off is None else round(off - held, 3),
        "failed_ms": [round(1000 * m[1], 1) for m in hung],
    }


def measure(a):
    from crab.hardware import pi
    from crab.model import RobotModel
    if a.old:
        pi.BUS_TIME_OUT = 100                   # Linux's own: 1 s
    model = RobotModel.load()
    bus = Watched(pi.LinuxI2C(model.hardware["i2c_bus"]))
    hw = pi.PiHardware(model, bus=bus)
    # A program of its own holds the line, so that it lets go in time also if this one is stuck.
    holder = None
    try:
        began = time.monotonic()
        holder = subprocess.Popen([sys.executable, __file__, "hold", str(a.seconds), "--after", "2"],
                                  stdout=subprocess.PIPE, text=True)
        off = watch(hw, bus, began + 2 + a.seconds + 1)
        said = [json.loads(line) for line in holder.communicate(timeout=a.seconds + 10)[0].splitlines()]
    finally:
        if holder and holder.poll() is None:
            holder.terminate()                  # it lets go of the line first
            holder.wait(5)
        with contextlib.suppress(OSError):
            hw.close()
    if len(said) != 2 or not said[0]["low"] or said[1]["low"]:
        print(f"The clock line did not go low and high again as asked: {said}. These numbers mean nothing.")
        return 1
    result = {"time_out_ms": 10 * pi.BUS_TIME_OUT, "held_s": a.seconds,
              **report(bus.messages, said[0]["held"], said[1]["let_go"], off)}
    print(json.dumps(result))
    if off is None:
        print("Servo power did NOT go off.")
        return 1
    print(f"Servo power went off {result['power_off_after_s']} s after the bus hung. A message on the hung bus took "
          f"{result['shortest_failed_ms']} to {result['longest_failed_ms']} ms to fail.")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="what", required=True)
    m = sub.add_parser("measure")
    m.add_argument("--seconds", type=float, default=3.0)
    m.add_argument("--old", action="store_true")
    h = sub.add_parser("hold")
    h.add_argument("seconds", type=float)
    h.add_argument("--after", type=float, default=0.0)
    sub.add_parser("let-go")
    a = p.parse_args(argv)
    if a.what == "measure":
        return measure(a)
    for ending in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(ending, lambda *_: sys.exit(1))       # so that the line is let go of
    with clock_line() as line:
        if a.what == "let-go":
            line.let_go()
            print("The clock line is still low: something else holds it." if line.is_low() else "The clock line is free.")
        else:
            time.sleep(a.after)
            hold(line, a.seconds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
