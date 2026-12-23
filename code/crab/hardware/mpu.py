"""The motion sensor on the robot's board: how the body leans and turns.

The socket is labelled MPU6050, but kits come with either of two chips. This one asks the chip which it is:

  MPU-6500   identity 0x70. Awake at power-on. Its accelerometer has a filter register of its own
  MPU-6050   identity 0x68. Asleep at power-on. One filter register for both. Not yet tried on a real chip

The registers and scales come from the makers' register maps (RM-MPU-6500A-00 rev. 2.1, RM-MPU-6000A rev. 4.0);
../../../sensors.md lists each fact with its page. Values leave here in the body's axes and the units that the
robot file gives under [sensors.imu]. No fusion, no offset correction, no smoothing: only the chip's own filters.

How it is called, and what its errors mean: sensors.py.
"""
from __future__ import annotations

import math
import time
from typing import NamedTuple

from . import CannotStart

G = 9.80665                 # m/s2

# Registers, the same in both chips except the last
FILTER, GYRO_RANGE, ACCEL_RANGE, ACCEL_FILTER = 0x1A, 0x1B, 0x1C, 0x1D
DATA = 0x3B                 # 14 bytes: acceleration x, y, z, temperature, turn rate x, y, z. High byte first
POWER, AWAKE = 0x6B, 0x01   # awake, on the best clock it has
IDENTITY = 0x75

GYRO_RANGES = {250: 0x00, 500: 0x08, 1000: 0x10, 2000: 0x18}    # degrees/s -> what goes into the register
ACCEL_RANGES = {4: 0x08, 8: 0x10, 16: 0x18}     # g. Not 2: that is the power-on value, and would hide a reset
FILTERS = {184: 1, 92: 2, 41: 3, 20: 4, 10: 5, 5: 6}            # Hz, as the MPU-6500 has them; the 6050's are close
FULL_SCALE = 32768          # counts at the end of a range

SETTLE_S = 0.1              # readings count from this long after the set-up
LOOK_S = 1.0                # look this often whether the chip still has its settings
STUCK_READS = 25            # this many times the same 14 bytes is no live sensor: its noise alone changes them


class Chip(NamedTuple):
    """What differs between the two."""
    name: str
    own_accel_filter: bool
    counts_per_degree: float    # of temperature...
    degrees_at_zero: float      # ...and what a count of 0 stands for
    tried: bool                 # on a real one


CHIPS = {0x70: Chip("MPU-6500", True, 333.87, 21.0, True),
         0x68: Chip("MPU-6050", False, 340.0, 36.53, False)}
STRANGERS = {0x71: "an MPU-9250", 0x73: "an MPU-9255", 0x74: "an MPU-6515", 0x78: "an MPU-6880", 0x98: "an ICM-20689"}


class NotRight(OSError):
    """The chip answers, but not as it should. An OSError, because to the caller it is one more failed read."""


class Mpu:
    """One motion sensor, set up afresh each time this is made."""

    def __init__(self, settings, bus, clock):
        """Four short messages, and no waiting: read() gives None until the chip has settled."""
        self._address = settings.get("address")
        if self._address not in (0x68, 0x69):
            raise CannotStart(f"address must be 0x68 or 0x69, the two this chip can have, not {self._address!r}")
        self._gyro_range = _one_of(settings, "gyro_range_dps", GYRO_RANGES)
        self._accel_range = _one_of(settings, "accel_range_g", ACCEL_RANGES)
        slow = FILTERS[_one_of(settings, "filter_hz", FILTERS)]
        self._axes = mounting(settings.get("axes"))
        self._bus, self._clock = bus, clock

        self.identity = self._ask(IDENTITY, 1)[0]
        if self.identity not in CHIPS:
            raise CannotStart(f"the chip at 0x{self._address:02x} gives 0x{self.identity:02x} as its identity"
                              f"{', ' + STRANGERS[self.identity] if self.identity in STRANGERS else ''}. "
                              "This version reads only the MPU-6500 (0x70) and the MPU-6050 (0x68)")
        self.chip = CHIPS[self.identity]
        wanted = bytes((slow, GYRO_RANGES[self._gyro_range], ACCEL_RANGES[self._accel_range]))
        if self.chip.own_accel_filter:
            wanted += bytes((slow,))                            # its register is the next one
        bus.write(self._address, bytes((POWER, AWAKE)))
        bus.write(self._address, bytes((FILTER,)) + wanted)     # one message: the chip steps on by itself
        got = self._ask(FILTER, len(wanted))
        if got != wanted:
            raise NotRight(f"the {self.chip.name} did not take its settings: sent {wanted.hex(' ')}, "
                           f"it has {got.hex(' ')}")
        self._looked = clock()
        self._ready = self._looked + SETTLE_S
        self._last, self._same = None, 0

    def _ask(self, register, n):
        return self._bus.write_read(self._address, bytes((register,)), n)

    def read(self):
        now = self._clock()
        if now < self._ready - 0.001:
            return None
        if now - self._looked >= LOOK_S - 0.001:
            self._look()
            self._looked = now
        t = self._clock()
        data = self._ask(DATA, 14)
        self._same = self._same + 1 if data == self._last else 1
        self._last = data
        if self._same >= STUCK_READS:
            raise NotRight(f"the {self.chip.name} is stuck: the same reading {self._same} times running")
        return {"t": t, **converted(counts(data), self.chip, self._accel_range, self._gyro_range, self._axes)}

    def _look(self):
        """A chip whose supply dipped starts again at its power-on settings, and an MPU-6500 then goes on
        sending numbers that look right, at another scale. Only reading a setting back shows it."""
        got = self._ask(ACCEL_RANGE, 1)[0]
        if got != ACCEL_RANGES[self._accel_range]:
            raise NotRight(f"the {self.chip.name} has lost its settings (range register 0x{got:02x}, not "
                           f"0x{ACCEL_RANGES[self._accel_range]:02x}): it reset itself, so its supply dipped")

    def close(self):
        pass                    # it holds no pin, and the bus isn't its own

    # ---------------------------------------------------------------- for the bench commands

    @staticmethod
    def check(settings, bus, clock=time.monotonic, sleep=time.sleep):
        """Names the chip, and half a second of readings, averaged. The pull along the chip's own axes is what
        the `axes` setting is worked out from."""
        try:
            sensor = Mpu(settings, bus, clock)
        except CannotStart as e:
            return [str(e)]
        chip = sensor.chip
        lines = [f"{chip.name} at 0x{settings['address']:02x} (identity 0x{sensor.identity:02x})"
                 + ("" if chip.tried else f". {chip.name}: not yet tried on a real chip")]
        sleep(SETTLE_S)
        readings = []
        for _ in range(25):
            sleep(0.02)
            readings.append(sensor.read())
        readings = [r for r in readings if r is not None]
        if not readings:
            return lines + ["no reading"]

        def mean(key, i):
            return sum(r[key][i] for r in readings) / len(readings)
        x, y, z = (mean("raw", i) * settings["accel_range_g"] / FULL_SCALE for i in range(3))
        turning = (math.degrees(mean("gyro", i)) for i in range(3))
        return lines + [
            f"{in_words(*lean([mean('accel', i) for i in range(3)]))}   (axes = {settings['axes']}, level_deg not taken off)",
            f"pull along the chip's own axes: x {x:+.2f} g, y {y:+.2f} g, z {z:+.2f} g, together {math.hypot(x, y, z):.2f} g",
            "turning {:+.1f} {:+.1f} {:+.1f} degrees/s about the body's x, y, z; ".format(*turning)
            + f"{sum(r['temp_c'] for r in readings) / len(readings):.1f} C in the chip"]

    @staticmethod
    def sense(reading):
        return "   ".join((in_words(*lean(reading["accel"])),
                           "pull {:+6.2f} {:+6.2f} {:+6.2f} m/s2".format(*reading["accel"]),
                           "turning {:+6.3f} {:+6.3f} {:+6.3f} rad/s".format(*reading["gyro"]),
                           f"{reading['temp_c']:.1f} C"))


def counts(data):
    """The 14 bytes as seven numbers: acceleration x, y, z, temperature, turn rate x, y, z."""
    return tuple(int.from_bytes(data[i:i + 2], "big", signed=True) for i in range(0, 14, 2))


def converted(raw, chip, accel_range_g, gyro_range_dps, axes):
    """The chip's seven numbers -> a reading in the body's axes and in m/s2, rad/s and degrees C."""
    pull, turn = raw[0:3], raw[4:7]
    per_g, per_dps = FULL_SCALE / accel_range_g, FULL_SCALE / gyro_range_dps
    return {"accel": tuple(sign * pull[i] / per_g * G for i, sign in axes),
            "gyro": tuple(math.radians(sign * turn[i] / per_dps) for i, sign in axes),
            "temp_c": raw[3] / chip.counts_per_degree + chip.degrees_at_zero,
            "raw": raw}


def mounting(axes):
    """How the chip sits in the body. ["+x", "+y", "+z"]: for the body's x, y and z, the chip axis that points
    the same way ("-y": the opposite way of the chip's y). -> ((which, sign), ...)"""
    try:
        found = tuple(("xyz".index(name), {"+": 1, "-": -1}[sign]) for sign, name in axes)
        (a, _), (b, _), (c, _) = found
    except (TypeError, ValueError, KeyError):
        raise CannotStart(f'axes must be three chip axes such as ["+x", "+y", "+z"], not {axes!r}') from None
    if {a, b, c} != {0, 1, 2}:
        raise CannotStart(f"axes must name x, y and z once each, not {axes!r}")
    order = 1 if (b - a) % 3 == 1 else -1                       # x y z, y z x and z x y turn the same way
    if order * math.prod(sign for _, sign in found) != 1:
        raise CannotStart(f"axes = {axes!r} is a mirror image, which no way of mounting a chip gives: "
                          "one sign or one letter is wrong")
    return found


def lean(accel):
    """Which way the body leans, from the pull it feels standing still. -> (pitch, roll) in degrees, + = nose
    down, + = right side down."""
    x, y, z = accel
    return math.degrees(math.atan2(-x, math.hypot(y, z))), math.degrees(math.atan2(y, z))


def in_words(pitch, roll):
    pitch, roll = round(pitch, 1), round(roll, 1)
    return (f"nose {abs(pitch):4.1f} degrees {'down' if pitch >= 0 else 'up'}, "
            f"{'right' if roll >= 0 else 'left'} side {abs(roll):4.1f} down")


def _one_of(settings, key, choices):
    value = settings.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value not in choices:
        raise CannotStart(f"{key} must be one of {', '.join(map(str, choices))}, not {value!r}")
    return value
