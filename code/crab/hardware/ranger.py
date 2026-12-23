"""The kit's ultrasonic sensor (HC-SR04), through the kernel's GPIO interface. Its place and its limits are
in ../../../sensors.md; the driver interface is in sensors.py.

A short pulse on the trigger pin makes it send a click of sound. It then holds its echo pin high for as long
as the sound was under way, there and back. That takes up to 17 ms for 3 m, and nothing here waits for it:
the kernel notes the time of each edge of the echo pin and keeps it until a later read() asks.

"No echo" is not "clear": it misses things that are soft, thin or slanted.

It needs libgpiod version 2 (python3-libgpiod, in Raspberry Pi OS since Debian Trixie). That is imported only
when a driver is made, so the rest of the program and the tests run without it.
"""
from __future__ import annotations

import errno
import glob
import time

US_PER_CM = 58.0            # echo per centimetre of distance, by the datasheet: sound at about 343 m/s, 20 C
TRIGGER_S = 10e-6           # the sensor asks for a pulse at least this long
FIRST_LOOK = 2              # look for the echo from this many calls after a ping
NO_RISE_S = 0.05            # an echo pin that hasn't risen this long after a ping won't: nothing is plugged in
STUCK_S = 1.0               # an echo pin high for longer than this hangs. It then gets a ping this often
PING_GAP_S = 0.06           # the sensor asks for this long between pings, or it hears the last one

# Pins that are never touched here, whatever local.toml says. A trigger pin rests low, and low on the
# servo power pin switches the servos ON.
NOT_OURS = {2: "the I2C bus", 3: "the I2C bus", 4: "servo power", 17: "the buzzer"}

NEVER_ROSE = "the echo line never rose: is it plugged in, and are all four wires on?"
STAYS_HIGH = "the echo line stays high"
TOO_OLD = ("the Pi's GPIO library is version 1, and this needs version 2: python3-libgpiod in Raspberry Pi OS "
           "from Debian Trixie on")


def _cannot_start(why):
    from .sensors import CannotStart        # here, because sensors.py imports this file
    return CannotStart(why)


class Ranger:
    """See sensors.py for what the container expects of it."""

    def __init__(self, settings, bus=None, clock=time.monotonic, pins=None):
        """pins: a stand-in for _gpiod_pins, for the tests. The clock must be the one that the edges' times
        are on, which on Linux time.monotonic is."""
        trigger, echo = (_pin(settings, name) for name in ("trigger_pin", "echo_pin"))
        if trigger == echo:
            raise _cannot_start(f"trigger_pin and echo_pin are both {echo}")
        self._every, self._max_cm = settings.get("every_updates", 5), settings.get("max_cm", 300)
        if type(self._every) is not int or self._every < 1:
            raise _cannot_start(f"every_updates = {self._every!r} is not a number of updates")
        self._clock = clock
        self._calls = 0
        self._reading = None
        self._pinged_on = None          # the call that sent the open ping. None: no ping is open
        self._ping_at = self._rise_ns = None        # of the open ping: when the trigger went up, and the echo
        self._pinged_at = -float("inf")             # when the trigger last went down
        self._high_since = None         # the echo pin was high at every look since then, with no ping open
        self.pings, self.why = 0, None              # for check: how many, and why the last one gave nothing
        self._pins = (pins or _gpiod_pins)(trigger, echo)

    def read(self):
        self._calls += 1
        now = self._clock()
        if self._pinged_on is not None and self._calls - self._pinged_on >= FIRST_LOOK:
            self._look(now)
        if self._pinged_on is None and self._calls % self._every == 0:
            self._ping_if_quiet(now)
        return self._reading

    def close(self):
        try:
            self._pins.trigger(False)
        finally:
            self._pins.close()

    # ---------------------------------------------------------------- one ping

    def _ping_if_quiet(self, now):
        """Ping, unless the echo pin is still high. One that hangs gets a ping a second, which may free it."""
        if self._pins.echo_is_high():
            if self._high_since is None:
                self._high_since = now
            if now - self._high_since <= STUCK_S:
                return
            self._nothing(STAYS_HIGH)
        else:
            self._high_since = None
        if now - self._pinged_at < (PING_GAP_S if self._high_since is None else STUCK_S):
            return
        self._ping_at, self._rise_ns = self._clock(), None
        self._pins.trigger(True)
        up = self._clock()              # it is up by now, so it is up for at least the time counted from here
        while self._clock() - up < TRIGGER_S:
            pass
        self._pins.trigger(False)
        self._pinged_at, self._pinged_on = self._clock(), self._calls
        self.pings += 1

    def _look(self, now):
        """Have the echo pin's edges arrived? `now` is from before the question, so that a loop that was
        held up doesn't take an echo that is waiting for one that never came."""
        for rose, at_ns in self._pins.edges():
            if at_ns < self._ping_at * 1e9:
                continue                # left over from before this ping
            if rose:
                self._rise_ns = at_ns
            elif self._rise_ns is not None:
                self._answer(at_ns)
                return
        if self._rise_ns is None:
            if now - self._pinged_at > NO_RISE_S:
                self._nothing(NEVER_ROSE if self._high_since is None else STAYS_HIGH)
        elif now - self._rise_ns / 1e9 > STUCK_S:
            self._high_since = self._rise_ns / 1e9
            self._nothing(STAYS_HIGH)

    def _answer(self, fall_ns):
        cm = (fall_ns - self._rise_ns) / 1000.0 / US_PER_CM
        heard = cm <= self._max_cm
        self._reading = {"t": fall_ns / 1e9, "state": "ok" if heard else "no_echo", "cm": cm if heard else None,
                         "raw": (round(self._ping_at * 1e9), self._rise_ns, fall_ns)}
        self._pinged_on = self._high_since = self.why = None

    def _nothing(self, why):
        self._reading, self._pinged_on, self.why = None, None, why

    # ---------------------------------------------------------------- for the bench commands

    @staticmethod
    def check(settings, bus=None, clock=time.monotonic, sleep=time.sleep):
        """Ping for a second, at the control loop's pace. -> what came back, as lines."""
        from .sensors import CannotStart
        try:
            ranger = Ranger(settings, bus, clock)
        except CannotStart as e:
            return [str(e)]
        answers = {}
        try:
            for call in range(110):     # a second, and then until the last ping has its answer
                if call >= 50 and ranger._pinged_on is None:
                    break
                reading = ranger.read()
                if reading is not None:
                    answers[reading["t"]] = reading
                sleep(0.02)
            pings, why = ranger.pings, ranger.why
        finally:
            ranger.close()
        heard = [a["cm"] for a in answers.values() if a["state"] == "ok"]
        if not answers:
            return [why or "no answer"]
        said = f"{min(heard):.1f} to {max(heard):.1f} cm" if heard else "no echo"
        lines = [f"{said} ({pings} pings: {len(heard)} heard, {len(answers) - len(heard)} with no echo, "
                 f"{pings - len(answers)} with no answer at all)"]
        if len(heard) < len(answers):
            lines.append('"no echo" is not "clear": it misses things that are soft, thin or slanted')
        if why:
            lines.append(f"at the end: {why}")
        return lines

    @staticmethod
    def sense(reading):
        ping, rise, fall = reading["raw"]
        said = "no echo" if reading["state"] == "no_echo" else f"{reading['cm']:.1f} cm"
        return f"{said}   (echo {(fall - rise) / 1e6:.2f} ms)"


def _pin(settings, name):
    pin = settings.get(name)
    if type(pin) is not int or pin < 0:
        raise _cannot_start(f"{name} = {pin!r} is not a GPIO number")
    if pin in NOT_OURS:
        raise _cannot_start(f"{name} = {pin} is the pin of {NOT_OURS[pin]}, so it is not touched")
    return pin


# ---------------------------------------------------------------- the pins themselves

def _gpiod_pins(trigger, echo):
    """Claim the two pins, and no other. -> _Pins"""
    try:
        import gpiod
    except ImportError as e:
        raise _cannot_start("the Pi's GPIO library is missing: sudo apt install python3-libgpiod") from e
    if not hasattr(gpiod, "request_lines"):
        raise _cannot_start(TOO_OLD)
    from gpiod.line import Clock, Direction, Edge, Value
    try:
        request = gpiod.request_lines(_header_chip(gpiod), consumer="crab", config={
            trigger: gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE),
            echo: gpiod.LineSettings(direction=Direction.INPUT, edge_detection=Edge.BOTH, event_clock=Clock.MONOTONIC)})
    except PermissionError as e:
        raise _cannot_start("no permission to reach the pins: add yourself to the gpio group (setup_pi.sh does) "
                            "and log in again") from e
    except OSError as e:
        if e.errno != errno.EBUSY:
            raise
        raise _cannot_start(f"GPIO{trigger} or GPIO{echo} is held by another program") from e
    return _Pins(request, trigger, echo, Value)


def _header_chip(gpiod):
    """The Pi 5 has several GPIO chips. -> the one with the 40-pin header, whichever number it got."""
    for path in sorted(glob.glob("/dev/gpiochip*")):
        try:
            with gpiod.Chip(path) as chip:
                if chip.get_info().label == "pinctrl-rp1":
                    return path
        except OSError:
            pass
    return "/dev/gpiochip0"             # where it is on the older Pis


class _Pins:
    """The two claimed pins. Every call returns at once."""

    def __init__(self, request, trigger, echo, value):
        self._request, self._trigger, self._echo, self._value = request, trigger, echo, value

    def trigger(self, up):
        self._request.set_value(self._trigger, self._value.ACTIVE if up else self._value.INACTIVE)

    def echo_is_high(self):
        return self._request.get_value(self._echo) == self._value.ACTIVE

    def edges(self):
        """The echo pin's edges since the last look: [(went up?, when in ns on the kernel's steady clock)]."""
        if not self._request.wait_edge_events(0):       # 0: don't wait. Without it, it waits for ever
            return []
        return [(e.event_type is e.Type.RISING_EDGE, e.timestamp_ns) for e in self._request.read_edge_events()]

    def close(self):
        self._request.release()
