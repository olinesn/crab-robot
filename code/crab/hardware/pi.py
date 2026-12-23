"""The Freenove connection board on a Raspberry Pi: two PCA9685 servo drivers, an ADS7830
battery reader, a servo power switch and a buzzer.

The stock code sends four separate I2C messages per servo, 72 for a set of leg angles. Here
each board gets all 16 of its channels in one message, so a full update is two messages
(about 3 ms at 400 kHz) and every servo changes at the same moment.

Nothing here needs a library: I2C goes through Linux's own /dev/i2c-N. The GPIO pins use
gpiozero, which Raspberry Pi OS already has.
"""
from __future__ import annotations

import ctypes
import fcntl
import logging
import os
import time

from .sensors import Sensors

log = logging.getLogger("crab.hardware")

I2C_SLAVE = 0x0703          # ioctl: choose which device this file handle talks to
I2C_TIMEOUT = 0x0702        # ioctl: how long a message may take before it fails, in units of 10 ms
I2C_RDWR = 0x0707           # ioctl: send several messages with nothing in between
I2C_M_RD = 0x0001           # ...this one of them is a read
BUS_TIME_OUT = 2            # 20 ms. The longest message takes 1.5 ms at 400 kHz, 6 ms at 100 kHz

# PCA9685 registers and bits (NXP datasheet, sections 7.3.1 and 7.3.5)
MODE1, PRESCALE, LED0_ON_L = 0x00, 0xFE, 0x06
SLEEP, AUTO_INCREMENT = 0x10, 0x20
OSCILLATOR_HZ = 25_000_000
NO_SIGNAL = bytes((0, 0, 0, 0x10))   # the channel's "always off" bit: no pulses, servo goes limp

# The promise is: servo power off within 0.5 s of a servo board or the bus failing (../../../design.md, "What
# stops the robot"). These are times, not counts: `pose` writes less often than the control loop does, and a
# message on a hung bus takes far longer to fail than one that nobody answers.
CHECK_S = 0.1                        # ask the boards this often whether they are still set up
REFRESH_S = 1.0                      # send every channel again this often, changed or not
GIVE_UP_S = 0.25                     # this long with nothing but failed updates...
GIVE_UP_UPDATES = 2                  # ...and at least this many of them: stop trying


class BoardReset(RuntimeError):
    """A servo board lost its settings while in use. Not an OSError on purpose: the write
    loop rides out OSErrors as bus glitches, and this must stop the robot instead."""


class _Message(ctypes.Structure):       # struct i2c_msg in Linux's i2c.h
    _fields_ = [("address", ctypes.c_uint16), ("flags", ctypes.c_uint16), ("length", ctypes.c_uint16),
                ("data", ctypes.POINTER(ctypes.c_uint8))]


class _Messages(ctypes.Structure):      # struct i2c_rdwr_ioctl_data in its i2c-dev.h
    _fields_ = [("messages", ctypes.POINTER(_Message)), ("count", ctypes.c_uint32)]


class LinuxI2C:
    """An I2C bus through /dev/i2c-N: write(address, bytes), read(address, n) and the two in one, write_read.

    If the bus hangs (its clock line stuck low), a message waits out the bus's time-out before it fails.
    Linux's own is 1 s, and nothing can interrupt the wait: neither Ctrl+C nor STOP. So every opening of
    the bus sets a short one. It belongs to the bus, not to this program: it holds for every program that
    uses the bus, and until the Pi restarts. It is not put back at the end. Linux doesn't say what it was,
    and a bench command that ended would lengthen it under a running robot."""

    def __init__(self, bus=1):
        self.path = f"/dev/i2c-{bus}"
        self._handles = {}

    def _handle(self, address):
        if address not in self._handles:
            fd = os.open(self.path, os.O_RDWR)
            fcntl.ioctl(fd, I2C_TIMEOUT, BUS_TIME_OUT)
            fcntl.ioctl(fd, I2C_SLAVE, address)
            self._handles[address] = fd
        return self._handles[address]

    def write(self, address, data):
        os.write(self._handle(address), data)

    def read(self, address, n):
        return os.read(self._handle(address), n)

    def write_read(self, address, data, n):
        """Write this, then read n bytes, as one transfer that no other message can come between."""
        out, sent = (ctypes.c_uint8 * n)(), (ctypes.c_uint8 * len(data))(*data)
        pair = (_Message * 2)(_Message(address, 0, len(data), sent), _Message(address, I2C_M_RD, n, out))
        fcntl.ioctl(self._handle(address), I2C_RDWR, _Messages(pair, 2))
        return bytes(out)

    def close(self):
        for fd in self._handles.values():
            os.close(fd)
        self._handles = {}


class PCA9685:
    """One 16-channel servo driver board."""

    def __init__(self, bus, address, hz=50, pulse_us=(500, 2500), sleep=time.sleep):
        self.bus, self.address = bus, address
        self.pulse_us = pulse_us
        self._divider = round(OSCILLATOR_HZ / (4096 * hz)) - 1
        self.count_us = (self._divider + 1) * 1e6 / OSCILLATOR_HZ    # length of one of the 4096 counts
        self._sleep = sleep
        self._sent = None
        self.start()

    def start(self):
        """Put the chip in a known state: right frequency, awake, every servo limp."""
        write, address = self.bus.write, self.address
        write(address, bytes((MODE1, SLEEP | AUTO_INCREMENT)))       # the divider only changes asleep
        write(address, bytes((PRESCALE, self._divider)))
        write(address, bytes((MODE1, AUTO_INCREMENT)))               # wake up
        self._sleep(0.001)                                           # its oscillator needs 0.5 ms
        self.set({}, force=True)

    def running(self):
        """False if the chip has lost its settings, which is how it looks after resetting itself
        (a dip in its supply): asleep, and no longer stepping through its registers."""
        self.bus.write(self.address, bytes((MODE1,)))
        return self.bus.read(self.address, 1)[0] & (SLEEP | AUTO_INCREMENT) == AUTO_INCREMENT

    def set(self, angles, force=False):
        """angles: {channel 0-15: servo angle 0-180}. Channels left out get no signal."""
        block = bytearray((LED0_ON_L,))
        lo, hi = self.pulse_us
        for channel in range(16):
            angle = angles.get(channel)
            if angle is None:
                block += NO_SIGNAL
            else:
                angle = min(180.0, max(0.0, angle))      # never a pulse outside the servo's range
                counts = round((lo + (hi - lo) * angle / 180.0) / self.count_us)
                block += bytes((0, 0, counts & 0xFF, counts >> 8))     # pulse starts at count 0
        if force or block != self._sent:
            self._sent = None
            self.bus.write(self.address, bytes(block))
            self._sent = block


def silence(bus, address):
    """Send a servo board the message that release() sends it: no signal on any channel. For the bench: it
    sets nothing up."""
    bus.write(address, bytes((LED0_ON_L,)) + 16 * NO_SIGNAL)


def is_driving(bus, address):
    """True if this servo board gives any servo a signal. Only reads. Where it isn't sure, it says True."""
    if bus.write_read(address, bytes((MODE1,)), 1)[0] & SLEEP:
        return False
    block = bus.write_read(address, bytes((LED0_ON_L,)), 64)
    return not all(block[i + 3] & NO_SIGNAL[3] for i in range(0, 64, 4))


class ADS7830:
    """The 8-channel, 8-bit voltage reader the board uses for its two battery sets."""

    def __init__(self, bus, address, volts_per_count):
        self.bus, self.address, self.volts_per_count = bus, address, volts_per_count

    def read(self, channel):
        select = ((channel << 2) | (channel >> 1)) & 0x07      # the chip's odd channel numbering
        self.bus.write(self.address, bytes((0x84 | (select << 4),)))
        last = self.bus.read(self.address, 1)[0]
        for _ in range(4):                                      # like the stock code: two readings
            value = self.bus.read(self.address, 1)[0]           # in a row must agree
            if value == last:
                break
            last = value
        return last * self.volts_per_count


def _gpiozero_pins(power_pin, buzzer_pin):
    from gpiozero import OutputDevice

    class PowerPin(OutputDevice):
        def stay(self):
            """Leave this pin as it is, also when the program has ended. gpiozero turns every pin into an
            input as Python exits, and with this pin undriven the board switches the servo supply back on
            some 5 to 23 s later (measured on 23 December 2026). Linux itself leaves a pin as it was set."""
            self.pin.close = lambda: None

    return (PowerPin(power_pin, initial_value=True),         # high = servo supply off
            OutputDevice(buzzer_pin, initial_value=False))


class PiHardware:
    def __init__(self, model, bus=None, pins=None, sleep=time.sleep, clock=None):
        hw = model.hardware
        self._clock = clock or time.monotonic
        self.bus = bus or LinuxI2C(hw["i2c_bus"])
        self._power, self._buzzer = (pins or _gpiozero_pins)(hw["servo_power_pin"], hw["buzzer_pin"])
        try:
            self.boards = [PCA9685(self.bus, a, hw["pwm_hz"], hw["pulse_us"], sleep) for a in hw["pca9685"]]
        except OSError:
            self._power.stay()       # they may still send what an earlier program told them
            raise
        self.adc = ADS7830(self.bus, hw["adc_address"], hw["adc_volts_per_count"])
        self._battery_channels = (model.battery["servo_adc_channel"], model.battery["pi_adc_channel"])
        self.sensors = Sensors(model.sensors, self.bus, self._clock)
        self.bad_writes = 0          # failed updates since start
        self._bad_run = 0            # failed updates in a row, now
        self._bad_since = None       # when the first of those began
        self._checked = self._refreshed = self._clock()

    def set_servo_power(self, on):
        if on:
            # Both boards are set up afresh, every channel off, before the servos get power. A
            # board that can't be reached raises here, and the supply then stays off.
            for board in self.boards:
                board.start()
            self._bad_run, self._bad_since = 0, None
            self._power.off()        # low = on
        else:
            self._power.on()

    def write_servos(self, angles):
        """Send every servo its angle. Call it at least every 0.1 s while servos have power, also when no
        angle changes: that is how a board that fails is noticed in time. Raises once that has happened;
        the caller then lets go with release() or close()."""
        per_board = [{} for _ in self.boards]
        for channel, angle in angles.items():
            per_board[channel // 16][channel % 16] = angle
        now = self._clock()
        # On every update after one that failed: check that the boards are still set up, and send every
        # channel again whether or not its angle changed.
        check = self._bad_run > 0 or now - self._checked >= CHECK_S - 0.001
        refresh = self._bad_run > 0 or now - self._refreshed >= REFRESH_S - 0.001
        try:
            for board, mine in zip(self.boards, per_board):
                # Asked twice before believing it: one misread must not drop the robot.
                if check and not board.running() and not board.running():
                    raise BoardReset(f"the servo board at 0x{board.address:02x} reset itself: "
                                     "its supply dipped. Check the cells and the board's power.")
                board.set(mine, force=refresh)
        except OSError:
            # One lost message is not worth falling over for: the next update tries again. A quarter of a
            # second of nothing but failures is a board that is no longer under control. It is counted
            # from the first failure, not from the last success: a Pi that was busy elsewhere for a
            # moment is no sign of a sick bus.
            self.bad_writes += 1
            self._bad_run += 1
            if self._bad_since is None:
                self._bad_since = now
            if self._bad_run >= GIVE_UP_UPDATES and self._clock() - self._bad_since >= GIVE_UP_S:
                raise
        else:
            self._bad_run, self._bad_since = 0, None
            if check:
                self._checked = now
            if refresh:
                self._refreshed = now

    def release(self):
        """Servo supply off, and no signal on any channel."""
        self.set_servo_power(False)             # first: the switch works even if the I2C bus doesn't
        error = None
        for board in self.boards:
            try:
                board.set({}, force=True)
            except OSError as e:                # carry on to the other board before complaining
                error = error or e
        if error:
            raise error

    def read_battery(self):
        try:
            return tuple(self.adc.read(c) for c in self._battery_channels)
        except OSError:
            return None

    @property
    def sensor_rests(self):
        return self.sensors.rests

    def read_feedback(self):
        return self.sensors.read()      # hobby servos report nothing (see crab/hardware/__init__.py)

    def buzzer(self, on):
        self._buzzer.on() if on else self._buzzer.off()

    def close(self):
        """Let go of the servos and of everything else. Raises OSError if a servo board could not be told
        to stop sending: servo power then stays off after the program has ended, until a program reaches
        both boards again (`python3 -m crab release`) or the Pi restarts."""
        quiet = False
        try:
            self.release()
            quiet = True
        finally:
            if quiet:
                self._power.close()
            else:
                self._power.stay()
            self.buzzer(False)
            self._buzzer.close()
            self.sensors.close()
            if hasattr(self.bus, "close"):
                self.bus.close()


def probe(model):
    """Look for each chip on the I2C bus. -> {name: True/False}, for `python3 -m crab check`."""
    hw = model.hardware
    bus = LinuxI2C(hw["i2c_bus"])
    wanted = {f"servo board 0x{a:02x}": a for a in hw["pca9685"]}
    wanted[f"battery reader 0x{hw['adc_address']:02x}"] = hw["adc_address"]
    wanted["motion sensor 0x68 (the robot walks without it)"] = 0x68
    found = {}
    for name, address in wanted.items():
        try:
            bus.read(address, 1)
            found[name] = True
        except OSError:
            found[name] = False
    bus.close()
    return found
