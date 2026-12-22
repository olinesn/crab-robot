"""Leg geometry: where the foot is for given joint angles, and the joint angles that put it there.

A leg has three joints in a row:
  coxa   turns the whole leg about a vertical axis at the hip
  femur  lifts the upper leg about a horizontal axis, coxa_mm further out
  tibia  bends the knee

Leg frame: origin on the hip's vertical axis, x straight out from the body, y to the left of
that (counter-clockwise seen from above), z up. Lengths in mm, angles in radians:
  coxa   0 = pointing along x, + = counter-clockwise seen from above
  femur  0 = level, + = up
  tibia  0 = in line with the femur, + = folded down

A leg with more joints (the crab legs planned later) needs a different solver, but only this
file's interface matters to the rest of the code: fk(angles) -> foot, ik(foot) -> angles.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Leg3:
    coxa: float
    femur: float
    tibia: float

    @property
    def reach_min(self):
        """Shortest distance from the hip lift axis to the foot (knee fully folded)."""
        return abs(self.femur - self.tibia)

    @property
    def reach_max(self):
        """Longest distance from the hip lift axis to the foot (leg straight)."""
        return self.femur + self.tibia

    def fk(self, q):
        """Joint angles (coxa, femur, tibia) -> foot position (x, y, z) in the leg frame."""
        q1, q2, q3 = q
        out = self.coxa + self.femur * math.cos(q2) + self.tibia * math.cos(q2 - q3)
        z = self.femur * math.sin(q2) + self.tibia * math.sin(q2 - q3)
        return out * math.cos(q1), out * math.sin(q1), z

    def ik(self, p):
        """Foot position (x, y, z) in the leg frame -> ((coxa, femur, tibia), reachable).

        Always the knee-up answer. If the point is too far or too near, the leg stretches or
        folds as far as it can towards it and reachable is False.
        """
        x, y, z = p
        q1 = math.atan2(y, x)
        out = math.hypot(x, y) - self.coxa          # level distance from the hip lift axis
        d = math.hypot(out, z)                      # straight-line distance to the foot
        lo, hi = self.reach_min + 1e-6, self.reach_max - 1e-6
        reachable = lo <= d <= hi
        d = min(max(d, lo), hi)
        f, t = self.femur, self.tibia
        to_foot = math.atan2(z, out)                                       # above level
        femur_to_foot = math.acos(_unit((f * f + d * d - t * t) / (2 * f * d)))
        knee_inside = math.acos(_unit((f * f + t * t - d * d) / (2 * f * t)))
        q2 = to_foot + femur_to_foot
        if q2 > math.pi:        # a foot tucked behind and above the hip: say -70 degrees, not 290
            q2 -= 2 * math.pi
        return (q1, q2, math.pi - knee_inside), reachable


def _unit(v):
    return -1.0 if v < -1.0 else 1.0 if v > 1.0 else v
