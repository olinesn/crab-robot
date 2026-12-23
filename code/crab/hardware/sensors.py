"""The robot's own senses: a slot for each sensor, and the one place that calls them.

What a sensor says is shown on the screen and nothing else (../../../sensors.md, "Display only"). So
the rule here is that the walk comes first: whatever a sensor does, read() returns, and a sensor in
trouble is left alone for a while instead of being asked again fifty times a second.

A driver is a class, named in SLOTS below:

  Driver(settings, bus, clock)   settings: its table from the robot file. bus: the I2C bus, see LinuxI2C in
                       pi.py. May talk to the sensor, but never waits or sleeps
  read()               its newest reading, in the form hardware/__init__.py gives. The same one again until
                       there is a newer one (their "t" differs). None: no reading now. Raises when the sensor
                       fails; the driver is then closed, and a new one is made after the rest
  close()              lets go of its pins. Sends nothing: the bus may be what is in trouble
  check(settings, bus)    static. Looks for the sensor and tries it. -> lines for `python3 -m crab check`
  sense(reading)          static. -> one reading as text, for `python3 -m crab sense`

It says how it failed by what it raises: a TimeoutError (which is what Python makes of the kernel's
time-out) held the whole loop up; CannotStart won't be better in a second; anything else is a failed read.
"""
from __future__ import annotations

import logging
import time

from ..intent import is_number
from .ranger import Ranger

log = logging.getLogger("crab.sensors")

SLOTS = {"imu": None, "range": Ranger}        # name in the messages and under [sensors] -> its driver. None: not built yet
TITLES = {"imu": "motion sensor", "range": "ultrasonic sensor"}

FIRST_REST_S = 1.0          # after one failed read; twice as long after each further one
LONGEST_REST_S = 30.0       # ...up to this. A time-out rests a sensor this long at once
MOST_TIME_OUTS = 3          # after this many time-outs a sensor is left off until the program restarts


class CannotStart(RuntimeError):
    """The sensor can't be used, and a second from now won't be different: its pins are held by another
    program, or a library is missing. It is tried again after the longest rest, for as long as it takes."""


class _Seat:
    """One switched-on sensor and how it has been doing."""

    def __init__(self, name, driver, settings):
        self.name, self.driver, self.settings = name, driver, settings
        self.sensor = None              # the driver at work. None: to be made at the next try
        self.rest_until = None
        self.next_rest_s = FIRST_REST_S
        self.time_outs = 0
        self.left_off = False
        self.trouble = None             # what went wrong last, until a good reading


class Sensors:
    """The sensors that this robot has switched on. Everything here runs in the control loop's thread."""

    def __init__(self, settings, bus=None, clock=time.monotonic, slots=None):
        """settings: the [sensors] table of the robot file. slots: other drivers than SLOTS, for the tests."""
        self._slots = SLOTS if slots is None else slots
        self._bus, self._clock = bus, clock
        self._settings = {name: _table(settings, name) for name in self._slots}
        self._seats = [_Seat(name, self._slots[name], mine) for name, mine in self._settings.items()
                       if mine.get("enabled") is True]
        self.rests = 0                  # since the start: how often a sensor was put to rest
        for seat in self._seats:
            if seat.driver is None:
                log.warning("%s: switched on, but this version can't read it yet", TITLES[seat.name])

    @property
    def on(self):
        """The names of the sensors that are switched on."""
        return [seat.name for seat in self._seats]

    def read(self):
        """Ask each sensor that isn't resting. -> what read_feedback() returns (hardware/__init__.py).
        Never raises, and never waits longer than the one message a sensor may send."""
        if not self._seats:
            return None
        return {seat.name: self._ask(seat) for seat in self._seats}

    def trouble(self, name):
        """What is wrong with a sensor that is switched on, as text, or None."""
        for seat in self._seats:
            if seat.name == name:
                return "this version can't read it yet" if seat.driver is None else seat.trouble
        return None

    def close(self):
        for seat in self._seats:
            self._put_away(seat)

    # ---------------------------------------------------------------- one sensor

    def _ask(self, seat):
        if seat.driver is None or seat.left_off:
            return None
        if seat.rest_until is not None and self._clock() < seat.rest_until:
            return None
        try:
            if seat.sensor is None:
                seat.sensor = seat.driver(seat.settings, self._bus, self._clock)
            reading = _whole(seat.name, seat.sensor.read())
        except Exception as e:          # a sensor that fails, or a mistake in its code: never the walk's problem
            self._rest(seat, e)
            return None
        if reading is not None:         # None proves nothing: a chip that was just set up has none yet
            if seat.trouble:
                log.info("%s: reading again", TITLES[seat.name])
            seat.rest_until, seat.next_rest_s, seat.trouble = None, FIRST_REST_S, None
        return reading

    def _rest(self, seat, e):
        """Only an error rests a sensor, never the time it took: beside a busy thread a healthy one looks
        slow, because Python passes the turn between threads every 5 ms."""
        self.rests += 1
        self._put_away(seat)
        if isinstance(e, (TimeoutError, CannotStart)):
            seat.next_rest_s = LONGEST_REST_S
        rest_s = seat.next_rest_s
        seat.next_rest_s = min(2 * rest_s, LONGEST_REST_S)
        seat.rest_until = self._clock() + rest_s
        if isinstance(e, TimeoutError):
            seat.time_outs += 1
            seat.left_off = seat.time_outs >= MOST_TIME_OUTS
        news = seat.trouble != _said(e)
        seat.trouble = _said(e)
        if seat.left_off:
            log.warning("%s: %s. That was time-out number %d: left off until the program restarts",
                        TITLES[seat.name], _said(e), seat.time_outs)
        elif news:
            expected = isinstance(e, (OSError, CannotStart))
            log.warning("%s: %s. Resting it, %g s this time", TITLES[seat.name], _said(e), rest_s,
                        exc_info=None if expected else e)

    def _put_away(self, seat):
        sensor, seat.sensor = seat.sensor, None
        if sensor is not None:
            try:
                sensor.close()
            except Exception:
                log.exception("%s: did not close cleanly", TITLES[seat.name])

    # ---------------------------------------------------------------- for the bench commands

    def check(self):
        """Try each sensor that is switched on. -> lines for `python3 -m crab check`. One that is switched
        off is not touched here either: the reason may be that its wiring isn't known to be safe."""
        lines = []
        for name, driver in self._slots.items():
            if driver is None:
                lines.append(f"{TITLES[name]}: this version can't read it yet")
                continue
            if name not in self.on:
                lines.append(f"{TITLES[name]}: switched off, so not tried (enabled = true under [sensors.{name}] "
                             "in local.toml switches it on)")
                continue
            try:
                found = [str(line) for line in driver.check(self._settings[name], self._bus)]
            except Exception as e:
                found = [f"could not ask ({_said(e)})"]
            lines += [f"{TITLES[name]}: {found[0] if found else 'nothing to say'}", *(f"    {x}" for x in found[1:])]
        return lines

    def sense(self, name, reading):
        """One reading as text, for `python3 -m crab sense`."""
        return as_text(name, reading, self._slots.get(name))


def _whole(name, reading):
    """This reading, if it has what hardware/__init__.py promises. If not, its driver has a mistake in it."""
    if reading is not None:
        values = [reading["t"]]
        if name == "imu":
            (ax, ay, az), (gx, gy, gz) = reading["accel"], reading["gyro"]
            values += [ax, ay, az, gx, gy, gz]
        elif reading["state"] == "ok":
            values.append(reading["cm"])
        if not all(map(is_number, values)) or reading.get("state", "ok") not in ("ok", "no_echo"):
            raise ValueError(f"not a reading: {reading}")
    return reading


def as_text(name, reading, driver=None):
    if driver is not None:
        return driver.sense(reading)
    if name == "imu":
        return "pull {:+6.2f} {:+6.2f} {:+6.2f} m/s2   turning {:+6.3f} {:+6.3f} {:+6.3f} rad/s".format(
            *reading["accel"], *reading["gyro"])
    return "no echo" if reading["state"] == "no_echo" else f"{reading['cm']:.1f} cm"


def _table(settings, name):
    """One sensor's settings. A robot file without them, or with something else in their place, has it switched off."""
    mine = settings.get(name) if isinstance(settings, dict) else None
    return mine if isinstance(mine, dict) else {}


def _said(e):
    return f"{type(e).__name__}: {e}"
