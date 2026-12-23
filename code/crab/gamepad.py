"""An Xbox pad paired to the robot's own Bluetooth: no phone or Wi-Fi needed to drive.

  left stick            walk: forward/back and sideways
  right stick           aim the head (camera)
  LT / RT               turn the body left / right
  A or Menu             stand up / sit down
  B                     STOP: servos off at once
  X                     next walking pattern (tripod, ripple, wave)
  Y                     camera mode on/off: "forward" is where the camera looks, body follows
  LB / RB               slower / faster
  D-pad up / down       body higher / lower
  press the right stick head back to the middle

A pad that connects, or was lost with a stick held, drives only once its sticks and triggers have been
let go: a robot that stopped because its pad was gone must not set off by itself. Buttons always work.

PadMap turns raw pad events into an Intent and button commands, and does no I/O, so it is
tested on any computer. PadReader is the thread that finds a pad and feeds it events.

The same pad shows up with two different axis layouts on Linux (source: the kernel's
hid-microsoft driver and the xpadneo driver, read December 2026):
  kernel's own driver over Bluetooth   right stick = ABS_Z/ABS_RZ, triggers = ABS_BRAKE/ABS_GAS
  xpadneo, and Xbox pads on USB        right stick = ABS_RX/ABS_RY, triggers = ABS_Z/ABS_RZ
Value ranges differ too, so they are always read from the pad itself.
"""
from __future__ import annotations

import logging
import math
import select
import threading
import time

from .intent import NEUTRAL, Intent

log = logging.getLogger("crab.gamepad")

# Linux input event codes (linux/input-event-codes.h), so this file needs no library to import.
EV_KEY, EV_ABS = 0x01, 0x03
ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ = 0x00, 0x01, 0x02, 0x03, 0x04, 0x05
ABS_GAS, ABS_BRAKE, ABS_HAT0X, ABS_HAT0Y = 0x09, 0x0A, 0x10, 0x11
BTN_SOUTH, BTN_EAST, BTN_NORTH, BTN_WEST = 0x130, 0x131, 0x133, 0x134    # A, B, X, Y on an Xbox pad
BTN_TL, BTN_TR, BTN_SELECT, BTN_START, BTN_MODE = 0x136, 0x137, 0x13A, 0x13B, 0x13C
BTN_THUMBL, BTN_THUMBR = 0x13D, 0x13E

BUTTONS = {
    BTN_SOUTH: ("toggle", None),
    BTN_START: ("toggle", None),
    BTN_EAST: ("stop", None),
    BTN_NORTH: ("gait", "next"),
    BTN_WEST: ("camera_mode", "toggle"),
    BTN_TL: ("speed", "down"),
    BTN_TR: ("speed", "up"),
    BTN_THUMBR: ("center", None),
}
DEADZONE = 0.12      # share of full stick travel ignored around the middle
TRIGGER_SLACK = 0.05 # a trigger that doesn't rest at exactly zero must not count as held
SEND_EVERY_S = 0.05
LET_GO_S = 0.25      # at rest for this long is let go; a stick rolled through its middle is not
ASK_AFTER_S = 0.3    # a held stick that says nothing for this long: ask the pad if it is still there


def stick(x, y, deadzone=DEADZONE):
    """Ignore the slack around a stick's middle, and scale the rest so full push is still 1."""
    size = math.hypot(x, y)
    if size <= deadzone:
        return 0.0, 0.0
    k = min(1.0, (size - deadzone) / (1.0 - deadzone)) / size
    return x * k, y * k


class PadMap:
    def __init__(self, axes):
        """axes: {ABS code: (lowest value, highest value)} as the pad reports them."""
        self.axes = dict(axes)
        if ABS_GAS in axes:
            self.right, self.lt, self.rt = (ABS_Z, ABS_RZ), ABS_BRAKE, ABS_GAS
        else:
            self.right, self.lt, self.rt = (ABS_RX, ABS_RY), ABS_Z, ABS_RZ
        triggers = (self.lt, self.rt)
        # sticks rest in the middle of their range, triggers at the bottom of theirs
        self.raw = {code: lo if code in triggers else (lo + hi) / 2 for code, (lo, hi) in axes.items()}
        self.raw[ABS_HAT0X] = self.raw[ABS_HAT0Y] = 0

    def event(self, kind, code, value):
        """Take one pad event. -> list of (command name, value) for buttons that were pressed."""
        if kind == EV_KEY:
            return [BUTTONS[code]] if value == 1 and code in BUTTONS else []
        if kind != EV_ABS:
            return []
        before, self.raw[code] = self.raw.get(code), value
        if code == ABS_HAT0Y and value != before and value != 0:
            return [("height", "up" if value < 0 else "down")]      # up on the D-pad is negative
        return []

    def _centred(self, code):
        """A stick axis as -1..1."""
        lo, hi = self.axes.get(code, (-1, 1))
        return (self.raw.get(code, (lo + hi) / 2) - (lo + hi) / 2) / ((hi - lo) / 2)

    def _pressed(self, code):
        """A trigger as 0..1."""
        lo, hi = self.axes.get(code, (0, 1))
        pull = (self.raw.get(code, lo) - lo) / (hi - lo)
        return min(1.0, pull) if pull > TRIGGER_SLACK else 0.0

    def intent(self):
        # Pads count right and down as positive; the robot counts left, forward and up.
        lx, ly = stick(self._centred(ABS_X), self._centred(ABS_Y))
        rx, ry = stick(self._centred(self.right[0]), self._centred(self.right[1]))
        return Intent(forward=-ly, left=-lx, turn=self._pressed(self.lt) - self._pressed(self.rt),
                      pan=-rx, tilt=-ry)


def find_pads(evdev):
    """Every connected input device that looks like a game pad: two stick axes and an A button."""
    pads = []
    for path in evdev.list_devices():
        try:
            dev = evdev.InputDevice(path)
            caps = dev.capabilities()
        except OSError:
            continue
        axes = {code for code, _ in caps.get(EV_ABS, [])}
        if {ABS_X, ABS_Y} <= axes and BTN_SOUTH in caps.get(EV_KEY, []):
            pads.append(dev)
        else:
            dev.close()
    return pads


class PadReader(threading.Thread):
    """Finds a game pad on the robot, reads it, and keeps looking if it goes away."""

    RUMBLES = {"stood": (0.3, 120), "sat": (0.3, 120), "stopped": (1.0, 400), "fault": (1.0, 800),
               "battery_low": (0.6, 300), "battery_flat": (1.0, 800), "battery_unread": (0.6, 300),
               "battery_lost": (1.0, 800), "servo_power_off": (0.6, 300)}

    def __init__(self, controller, clock=time.monotonic, link_to=lambda dev, clock: None):
        """link_to(device, clock) -> something that can ask that pad whether it is still there
        (padlink.connect), or None."""
        super().__init__(name="pad", daemon=True)
        self.controller, self.clock, self.link_to = controller, clock, link_to
        self.connected = None            # the pad's name while one is connected
        self.quiet_s = controller.model.safety.get("pad_quiet_s", 0.0)
        self._quit = threading.Event()   # (not "_stop": Thread uses that name itself)
        self._seen_event = 0
        self._effect = None              # the rumble now loaded in the pad

    def stop(self):
        self._quit.set()

    def run(self):
        try:
            import evdev
        except ImportError:
            log.warning("python3-evdev is not installed: no game pad on the robot itself")
            return
        while not self._quit.is_set():
            dev = link = None
            try:
                dev = self._find(evdev)
                if dev is None:
                    self._quit.wait(2.0)
                    continue
                self.connected = dev.name
                log.info("game pad connected: %s", dev.name)
                link = self.link_to(dev, self.clock) if self.quiet_s else None
                self._read(evdev, dev, link)
            except OSError:
                log.info("game pad disconnected")
                self._quit.wait(0.5)
            except Exception:                 # a pad that confuses us must not end the thread
                log.exception("game pad reader failed; looking for a pad again")
                self._quit.wait(2.0)
            finally:
                self.connected = None
                self.controller.drop("pad")   # whatever the sticks said last no longer counts
                if link is not None:
                    link.stop()
                if dev is not None:
                    try:
                        dev.close()
                    except OSError:
                        pass

    def _find(self, evdev):
        pads = find_pads(evdev)
        for spare in pads[1:]:
            spare.close()
        return pads[0] if pads else None

    def _read(self, evdev, dev, link=None):
        self._effect = None
        axes = dev.capabilities()[EV_ABS]
        pad = PadMap({code: (info.min, info.max) for code, info in axes})
        for code, info in axes:
            pad.raw[code] = info.value                    # where the sticks are right now
            if self.quiet_s and getattr(info, "fuzz", 0):
                # Linux hides stick changes smaller than this "fuzz". Ask for all of them: each
                # one is a sign that the pad is still there.
                try:
                    dev.set_absinfo(code, fuzz=0)
                except Exception as e:
                    log.debug("could not ask the pad for small changes: %s", e)
        # Linux has 0 for every axis until the pad's first report, and that says nothing about where
        # the sticks are. Any other number came from the pad.
        reported = any(info.value for _, info in axes)
        waiting = pad.intent().active or not reported     # for the sticks to be let go once
        told = False                                      # ...and the log says so
        rest = None                                       # since when they have been at rest while waited for
        sent = 0.0
        heard = self.clock()                              # when the pad last said anything at all
        quiet = False
        if link is not None:
            link.want()                                   # find out now whether this pad answers at all
        while not self._quit.is_set():
            if select.select([dev.fd], [], [], SEND_EVERY_S)[0]:
                try:
                    events = list(dev.read())
                except BlockingIOError:                   # woken for nothing
                    events = []
                for e in events:
                    for name, value in pad.event(e.type, e.code, e.value):
                        # a button in the first report was down before the pad was here: no press.
                        # STOP always counts. (The phone's page does the same: padCommands in intent.js)
                        if reported or name == "stop":
                            self.controller.command(name, value)
                if events:
                    heard = self.clock()
                    reported = True
            now = self.clock()
            if now - sent >= SEND_EVERY_S:
                sent = now
                intent = pad.intent()
                # A pad that walks out of radio range says nothing more, and Linux keeps its
                # last stick position for seconds before it notices the link is gone. But a pad
                # whose stick is held still says nothing either. So it is asked: a held stick
                # with no news and no answer for this long is taken as let go. A pad that has
                # never answered can't be judged by it, and is left to Linux to notice.
                answers = link is not None and link.answered is not None
                if answers:
                    heard = max(heard, link.answered)
                if link is not None and intent.active and now - heard > ASK_AFTER_S:
                    link.want()
                was_quiet, quiet = quiet, answers and intent.active and now - heard > self.quiet_s
                if quiet:
                    waiting = True
                    if not was_quiet:
                        log.warning("no news and no answer from the pad for %.1f s with a stick held: "
                                    "treating it as let go", self.quiet_s)
                if quiet or intent.active or not reported:
                    rest = None
                elif waiting:
                    rest = now if rest is None else rest
                    if now - rest >= LET_GO_S:
                        waiting = False
                        if told:
                            told = False
                            log.info("the pad's sticks were let go: they drive again")
                if waiting and intent.active:
                    intent = NEUTRAL
                    if reported and not quiet and not told:
                        told = True
                        log.info("the pad is here with a stick or trigger held: ignored until it is let go")
                self.controller.submit("pad", intent, now)
                self._rumble(evdev, dev)

    def _rumble(self, evdev, dev):
        """Shake the pad for anything the controller reported since last time."""
        for seq, name in self.controller.telemetry().get("events", []):
            if seq <= self._seen_event:
                continue
            self._seen_event = seq
            if name not in self.RUMBLES:
                continue
            strength, ms = self.RUMBLES[name]
            try:
                if self._effect is not None:
                    dev.erase_effect(self._effect)        # a pad only has room for a few
                effect = evdev.ff.Effect(
                    evdev.ecodes.FF_RUMBLE, -1, 0, evdev.ff.Trigger(0, 0), evdev.ff.Replay(ms, 0),
                    evdev.ff.EffectType(ff_rumble_effect=evdev.ff.Rumble(
                        strong_magnitude=int(0xFFFF * strength), weak_magnitude=int(0x7FFF * strength))))
                self._effect = dev.upload_effect(effect)
                dev.write(evdev.ecodes.EV_FF, self._effect, 1)
            except Exception as e:            # rumble is a nicety: never let it stop the driving
                self._effect = None
                log.debug("no rumble on this pad: %s", e)
