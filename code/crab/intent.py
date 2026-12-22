"""What a driver wants, in one small message that every input device speaks.

An Xbox pad on the robot, the phone app, a pad paired to the phone, and later a VR headset or
an AI policy all send the same thing: an Intent. Nothing outside this file's two classes ever
moves a servo, which is what lets a new input device be added without touching the walking
code. (Pollen's MicroDuck splits its software the same way: one process owns the motors, and
everything else sends it "walk at vx, vy, turn at wz, aim the head".)

Directions follow the usual robot convention: forward, left and counter-clockwise are positive.
"""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass


def is_number(v):
    """True for a number the robot can calculate with. False for true and false, NaN, the infinities,
    and whole numbers too big for a float, which JSON allows and math.isfinite() fails on."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) <= sys.float_info.max


@dataclass(frozen=True)
class Intent:
    forward: float = 0.0     # -1..1, share of top walking speed
    left: float = 0.0        # -1..1, sideways; + = towards the robot's left
    turn: float = 0.0        # -1..1, share of top turning speed; + = counter-clockwise
    pan: float = 0.0         # -1..1, how fast to turn the head; + = left
    tilt: float = 0.0        # -1..1, how fast to tilt the head; + = up
    pan_to: float | None = None    # radians: aim the head at this angle instead (a VR headset)
    tilt_to: float | None = None

    @property
    def active(self):
        """True if the driver is asking for anything at all."""
        return (any(abs(v) > 1e-3 for v in (self.forward, self.left, self.turn, self.pan, self.tilt))
                or self.pan_to is not None or self.tilt_to is not None)

    @classmethod
    def from_message(cls, msg):
        """Build an Intent from a decoded JSON message, ignoring anything that isn't a sane number."""
        def stick(key):
            v = msg.get(key, 0.0)
            return max(-1.0, min(1.0, float(v))) if is_number(v) else 0.0

        def angle(key):
            v = msg.get(key)
            return max(-math.pi, min(math.pi, float(v))) if is_number(v) else None

        return cls(stick("forward"), stick("left"), stick("turn"), stick("pan"), stick("tilt"),
                   angle("pan_to"), angle("tilt_to"))


NEUTRAL = Intent()


class IntentMux:
    """Decides whose Intent the robot follows when several devices are connected.

    Whoever is holding a stick keeps control until they let go; then the next device that
    asks for something gets it. A driver who goes silent for deadman_s (Wi-Fi dropped, pad out
    of range, phone locked) counts as having let go, so the robot stops walking by itself.
    """

    def __init__(self, deadman_s=0.5):
        self.deadman_s = deadman_s
        self._latest = {}        # source -> (intent, time it arrived)
        self._since = {}         # source -> when it started asking for something
        self.driver = None       # source being followed now, or None

    def _asking(self, source, now):
        intent, t = self._latest.get(source, (NEUTRAL, now))
        return intent.active and now - t <= self.deadman_s

    def submit(self, source, intent, now):
        if intent.active and not self._asking(source, now):
            self._since[source] = now
        self._latest[source] = (intent, now)

    def drop(self, source):
        """A device disconnected."""
        self._latest.pop(source, None)
        self._since.pop(source, None)
        if self.driver == source:
            self.driver = None

    def current(self, now):
        """-> (the Intent to follow right now, who it came from or None)."""
        asking = [s for s in self._latest if self._asking(s, now)]
        if self.driver not in asking:
            # first come, first served
            self.driver = min(asking, key=lambda s: self._since[s]) if asking else None
        return (self._latest[self.driver][0], self.driver) if self.driver else (NEUTRAL, None)
