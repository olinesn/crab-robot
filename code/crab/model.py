"""The robot as data: its legs, joints, servo wiring and limits, read from one TOML file.

Three files make up a robot:
  config/<robot>.toml   the robot as designed (kept in git)
  local.toml            this one robot's changes to it: a PIN, a flipped head servo (not in git)
  calibration.json      this one robot's joint offsets, written by
                        `python3 -m crab import-calibration` (not in git)

Joint order is fixed here and nowhere else: for each leg in the file's order its coxa, femur
and tibia, then head pan, head tilt. A learned walking policy will depend on that order.
"""
from __future__ import annotations

import json
import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .kinematics import Leg3

CODE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = CODE_DIR / "config" / "freenove_big_hexapod.toml"
LOCAL_CONFIG = CODE_DIR / "local.toml"
CALIBRATION = CODE_DIR / "calibration.json"

PARTS = ("coxa", "femur", "tibia")
# The foot position the stock calibration is measured against, in the leg frame (control.py).
STOCK_CALIBRATION_POINT = (140.0, 0.0, 0.0)


@dataclass(frozen=True)
class Joint:
    name: str          # "RF.coxa", "head.pan"
    channel: int       # servo channel 0-31, numbered as in the stock code
    sign: int          # +1 or -1: which way the servo turns when the joint angle grows
    zero_deg: float    # servo angle at joint angle 0
    min_deg: float     # joint angle limits
    max_deg: float

    def servo_deg(self, q_rad, offset_deg=0.0):
        """Joint angle in radians -> (servo angle 0-180, True if a limit cut it short)."""
        q = math.degrees(q_rad)
        held = min(max(q, self.min_deg), self.max_deg)
        servo = self.zero_deg + self.sign * (held + offset_deg)
        clipped = min(max(servo, 0.0), 180.0)
        return clipped, (held != q or clipped != servo)

    def joint_rad(self, servo_deg, offset_deg=0.0):
        """Servo angle -> joint angle in radians (the tests and the leg picture use this)."""
        return math.radians((servo_deg - self.zero_deg) / self.sign - offset_deg)


@dataclass(frozen=True)
class Leg:
    index: int
    name: str
    side: str
    angle: float                  # direction the leg points from straight ahead, radians
    mount: tuple                  # (x, y) of the hip turn axis in the body frame, mm
    shape: Leg3
    joints: tuple                 # (coxa, femur, tibia)

    def to_leg(self, p):
        """A point in the body frame -> the same point in this leg's frame."""
        dx, dy = p[0] - self.mount[0], p[1] - self.mount[1]
        c, s = math.cos(self.angle), math.sin(self.angle)
        return c * dx + s * dy, -s * dx + c * dy, p[2]

    def to_body(self, p):
        c, s = math.cos(self.angle), math.sin(self.angle)
        return self.mount[0] + c * p[0] - s * p[1], self.mount[1] + s * p[0] + c * p[1], p[2]


class RobotModel:
    def __init__(self, cfg, offsets=None):
        self.cfg = cfg
        self.name = cfg["name"]
        self.stance = cfg["stance"]
        self.gait = cfg["gait"]
        self.head = cfg["head"]
        self.hardware = cfg["hardware"]
        self.battery = cfg["battery"]
        self.safety = cfg["safety"]
        self.sensors = cfg.get("sensors", {})    # not checked here: a mistake in them must not keep the robot
                                                 # from starting, or `release` from working (hardware/sensors.py)
        self.offsets = dict(offsets or {})       # joint name -> degrees

        shape = Leg3(cfg["leg"]["coxa_mm"], cfg["leg"]["femur_mm"], cfg["leg"]["tibia_mm"])
        legs = []
        for i, lc in enumerate(cfg["legs"]):
            wiring = cfg["servo"][lc["side"]]
            joints = tuple(
                Joint(f"{lc['name']}.{part}", lc["channels"][part], wiring[part]["sign"],
                      wiring[part]["zero_deg"], *cfg["limits"][part])
                for part in PARTS)
            a, r = math.radians(lc["mount_angle_deg"]), lc["mount_radius_mm"]
            legs.append(Leg(i, lc["name"], lc["side"], a, (r * math.cos(a), r * math.sin(a)),
                            shape, joints))
        self.legs = tuple(legs)
        self.pan = self._head_joint("pan")
        self.tilt = self._head_joint("tilt")
        self._check()

    def _head_joint(self, part):
        h = self.head[part]
        return Joint(f"head.{part}", h["channel"], h["sign"], h["zero_deg"], *h["limits"])

    def _check(self):
        joints = self.joints()
        channels = [j.channel for j in joints]
        twice = sorted({c for c in channels if channels.count(c) > 1})
        if twice:
            raise ValueError(f"servo channel used twice in the robot file: {twice}")
        for j in joints:
            if j.sign not in (-1, 1):
                raise ValueError(f"{j.name}: sign must be 1 or -1, not {j.sign}")
            if not 0 <= j.channel < 16 * len(self.hardware["pca9685"]):
                raise ValueError(f"{j.name}: channel {j.channel} is not on any servo board")
        names = sorted(leg.name for leg in self.legs)
        for name, pattern in self.gait["patterns"].items():
            if sorted(n for group in pattern["steps"] for n in group) != names:
                raise ValueError(f"gait pattern {name!r} must name every leg exactly once")
            if not 0.5 <= pattern["duty"] < 1:
                raise ValueError(f"gait pattern {name!r}: duty must be between 0.5 and 1")
        unknown = sorted(set(self.offsets) - {j.name for j in joints})
        if unknown:
            raise ValueError(f"calibration names joints this robot doesn't have: {unknown}")

    # ---------------------------------------------------------------- loading

    @classmethod
    def load(cls, path=None, local=LOCAL_CONFIG, calibration=CALIBRATION):
        """Read the robot file, then lay local.toml and calibration.json over it if they exist."""
        with open(path or DEFAULT_CONFIG, "rb") as f:
            cfg = tomllib.load(f)
        if local and Path(local).exists():
            with open(local, "rb") as f:
                _overlay(cfg, tomllib.load(f))
        offsets = {}
        if calibration and Path(calibration).exists():
            offsets = json.loads(Path(calibration).read_text())["offsets_deg"]
        return cls(cfg, offsets)

    # ---------------------------------------------------------------- shape

    def joints(self):
        """Every joint, in the one fixed order."""
        return [j for leg in self.legs for j in leg.joints] + [self.pan, self.tilt]

    def rest_xy(self, leg):
        """Where this leg's foot sits when the robot stands still (body frame, mm)."""
        r = math.hypot(*leg.mount) + self.stance["foot_radius_mm"]
        return r * math.cos(leg.angle), r * math.sin(leg.angle)

    def battery_state(self, volts, pi=False):
        """A two-cell set's voltage -> "ok", "low", "flat", or "absent" (switched off or missing).
        The Pi's set (pi=True) has its own limit for "absent": without cells it reads its USB supply."""
        b = self.battery
        if volts < b["pi_absent_v" if pi else "absent_v"]:
            return "absent"
        return "flat" if volts < b["stop_v"] else "low" if volts < b["warn_v"] else "ok"

    def assembly_servos(self):
        """{channel: servo angle} for the pose the servo horns are fitted in. No calibration
        offsets: this pose is what the offsets are measured from."""
        q = [math.radians(v) for v in self.cfg["assembly"]["joints_deg"]]
        out = {j.channel: j.servo_deg(a)[0] for leg in self.legs for j, a in zip(leg.joints, q)}
        out.update({j.channel: j.servo_deg(0.0)[0] for j in (self.pan, self.tilt)})
        return out

    # ---------------------------------------------------------------- joints <-> servos

    def leg_servos(self, leg, foot):
        """Foot position in the body frame -> ({channel: servo angle}, True if all of it fits).

        False means the foot was out of reach or a joint hit a limit; the angles returned are
        then the nearest the leg can do.
        """
        q, ok = leg.shape.ik(leg.to_leg(foot))
        out = {}
        for joint, angle in zip(leg.joints, q):
            out[joint.channel], clipped = joint.servo_deg(angle, self.offsets.get(joint.name, 0.0))
            ok = ok and not clipped
        return out, ok

    def joint_servos(self, leg, q):
        """Joint angles (radians) for one leg -> {channel: servo angle}."""
        return {j.channel: j.servo_deg(a, self.offsets.get(j.name, 0.0))[0]
                for j, a in zip(leg.joints, q)}

    def head_servos(self, pan, tilt):
        """Head angles in radians -> {channel: servo angle}."""
        return {j.channel: j.servo_deg(a, self.offsets.get(j.name, 0.0))[0]
                for j, a in ((self.pan, pan), (self.tilt, tilt))}

    def foot_from_servos(self, leg, servo_deg):
        """{channel: servo angle} -> where that puts this leg's foot (body frame)."""
        q = [j.joint_rad(servo_deg[j.channel], self.offsets.get(j.name, 0.0)) for j in leg.joints]
        return leg.to_body(leg.shape.fk(q))


def _overlay(base, extra):
    """Copy extra's values into base, table by table (lists are replaced whole)."""
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _overlay(base[key], value)
        else:
            base[key] = value


# -------------------------------------------------------------------- calibration

def offsets_from_stock_points(model, text):
    """Freenove's calibration file (Code/Server/point.txt) -> our joint offsets in degrees.

    The file has one line per leg, legs 1-6: the x, y, z their PC client ended on when that
    foot stood on its mark (their leg frame is ours: x out, y to the left of that, z up). The
    stock code corrects each joint by the difference between the angles for that point and
    the angles for (140, 0, 0); in our joint angles that is ik(point) - ik((140, 0, 0)).
    The stock code rounds to whole degrees and this does not, so the two can differ by up to
    half a degree.
    """
    rows = [[float(v) for v in line.split()] for line in text.splitlines() if line.strip()]
    if len(rows) != len(model.legs) or any(len(r) != 3 for r in rows):
        raise ValueError(f"expected {len(model.legs)} lines of three numbers, one per leg")
    offsets = {}
    for leg, point in zip(model.legs, rows):
        measured, _ = leg.shape.ik(point)
        nominal, _ = leg.shape.ik(STOCK_CALIBRATION_POINT)
        for joint, m, n in zip(leg.joints, measured, nominal):
            offsets[joint.name] = round(math.degrees(m - n), 3)
    return offsets


def save_calibration(offsets, path=CALIBRATION, source=""):
    Path(path).write_text(json.dumps({"source": source, "offsets_deg": offsets}, indent=2) + "\n")
