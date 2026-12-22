"""Walking: turns "move at this speed" into where each foot should be, 50 times a second.

How a walk is put together:
  - Every leg repeats one cycle: foot in the air going to the front (swing), then foot on the
    floor pushing the body along (stance). A pattern says how the legs' cycles are shifted
    against each other, for example three legs at a time.
  - A foot on the floor must not slide. So, seen from the body, it moves exactly against the
    body's own motion: body forward at 100 mm/s means every stance foot goes back at
    100 mm/s, and when the body turns the stance feet circle the other way.
  - A foot in the air is steered to the spot where it must land for the coming stance to be
    centred on the foot's rest spot. It leaves and meets the floor at the floor's own speed,
    so at the moment of contact it isn't sliding. Servos lag and a body sags, so real feet
    touch a little early or late. The optional "dwell" guards against that: for that share
    of its time up, at each end, a foot keeps moving with the floor while it rises or comes
    down, so it goes straight up and down over one spot. It costs servo speed, so it is off
    unless the robot file turns it on.
  - The speed is what the sticks ask for, changed gradually, and held back whenever a foot on
    the floor would otherwise be dragged out of reach before its next step.
  - A faster or slower setting chosen mid-walk changes the pace gradually too. At once, it would
    put a raised foot somewhere else from one tick to the next.
  - When the sticks are let go, each foot returns to its rest spot and the cycle stops.

This is the stock kit's biggest limit removed: its server walks one whole fixed step per
command, so it can't change direction mid-step or blend walking with turning.

Everything here is flat: positions on the floor plane plus a lift height. The controller
adds the body height and solves the joints. Units: mm, seconds, radians; x forward, y left.
This file knows nothing about servos, so a learned policy can later replace or correct it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

SETTLED_MM = 1.0       # a foot this close to its rest spot doesn't need another step


@dataclass(frozen=True)
class Pattern:
    duty: float        # share of a cycle each foot spends on the floor
    offsets: tuple     # where each leg is in the cycle when the cycle starts, 0-1

    @classmethod
    def from_config(cls, cfg, leg_names):
        """cfg["steps"]: groups of leg names that step together, in the order they take turns."""
        groups = cfg["steps"]
        turn = {name: k for k, group in enumerate(groups) for name in group}
        return cls(cfg["duty"], tuple((1 - turn[name] / len(groups)) % 1.0 for name in leg_names))


@dataclass
class Foot:
    x: float
    y: float
    lift: float = 0.0    # mm above the floor
    down: bool = True
    phase: float = 0.0   # where this leg is in its cycle, 0-1; it steps when this wraps to 0
    x0: float = 0.0      # where it left the floor
    y0: float = 0.0


class Gait:
    def __init__(self, rest, leg_names, cfg):
        """rest: each foot's rest spot (x, y) in the body frame. cfg: the robot file's [gait]."""
        self.rest = [tuple(p) for p in rest]
        self.cfg = cfg
        self.patterns = {name: Pattern.from_config(p, leg_names)
                         for name, p in cfg["patterns"].items()}
        self.stride = cfg["stride_mm"]
        self.reach = cfg["reach_mm"]
        self.lift = cfg["lift_mm"]
        self.dwell = cfg.get("dwell", 0.0)             # share of the time in the air, at each end
        self.speed = cfg["default_speed"]              # 1 = slowest
        self.pattern_name = cfg["default_pattern"]
        self._next_pattern = None
        self.reset()

    def reset(self):
        """All feet on their rest spots, standing still."""
        self.feet = [Foot(x, y) for x, y in self.rest]
        self.phase = 0.0
        self.idle = True
        self.twist = (0.0, 0.0, 0.0)    # the speed aimed for: forward, left (mm/s), turn (rad/s)
        self.held_back = 1.0            # share of that speed the legs allowed in the last tick
        self._swing_s = self.cfg["swing_s"][self.speed - 1]     # follows the speed setting gradually

    # ---------------------------------------------------------------- settings

    @property
    def pattern(self):
        return self.patterns[self.pattern_name]

    @property
    def swing_s(self):
        """Time one foot spends in the air, right now: on its way to what the speed setting says."""
        return self._swing_s

    @property
    def period(self):
        """Time for one whole cycle."""
        return self.swing_s / (1.0 - self.pattern.duty)

    @property
    def stance_s(self):
        """Time one foot spends on the floor."""
        return self.period * self.pattern.duty

    @property
    def top_speed(self):
        """Fastest walk in mm/s: the longest step allowed, taken in one stance."""
        return self.stride / self.stance_s

    @property
    def top_turn(self):
        """Fastest turn on the spot in rad/s: the outermost foot then takes the longest step."""
        return self.top_speed / max(math.hypot(x, y) for x, y in self.rest)

    def set_speed(self, speed):
        """Choose the speed setting. If the robot is walking, its pace changes over accel_s."""
        self.speed = max(1, min(len(self.cfg["swing_s"]), int(speed)))
        if self.idle:
            self._swing_s = self.cfg["swing_s"][self.speed - 1]

    def set_pattern(self, name):
        """Change the pattern. If the robot is walking it stops first, then carries on."""
        if name in self.patterns:
            self._next_pattern = name if name != self.pattern_name else None

    # ---------------------------------------------------------------- one control tick

    def step(self, dt, vx, vy, wz):
        """Advance by dt towards walking at (vx, vy) mm/s and turning at wz rad/s.

        Updates self.feet and returns the motion the body really makes in this tick, as
        (vx, vy, wz), which is what odometry should add up.
        """
        if dt <= 0.0:                                   # no time has passed: nothing moves
            return 0.0, 0.0, 0.0
        if self._next_pattern:
            if self.idle:
                self.pattern_name, self._next_pattern = self._next_pattern, None
            else:
                vx = vy = wz = 0.0                      # come to rest first
        self._ease_pace(dt)
        # Cut down again after easing: walking and turning fade separately, and while the pace slows
        # each step gets longer, so the two together could ask for a longer step than allowed.
        self.twist = self._fit(*self._ease(self._fit(vx, vy, wz), dt))
        vx, vy, wz = self.twist
        moving = math.hypot(vx, vy) > 0.5 or abs(wz) > 0.003

        if self.idle:
            if not moving:
                return 0.0, 0.0, 0.0
            self.idle, self.phase = False, 0.0
            for foot, offset in zip(self.feet, self.pattern.offsets):
                foot.phase = offset or 1.0              # a leg at the start of its cycle steps first

        self.phase = (self.phase + dt / self.period) % 1.0
        swing_share = 1.0 - self.pattern.duty

        # 1. Who has finished a step, and whose turn is it next? Landings first, so that a leg
        #    coming down and a leg going up in the same tick never count as both in the air.
        turn_to_step = []
        for foot, rest, offset in zip(self.feet, self.rest, self.pattern.offsets):
            before, foot.phase = foot.phase, (self.phase + offset) % 1.0
            if foot.phase < before:                     # this leg's cycle starts again
                turn_to_step.append((foot, rest))
            elif not foot.down and foot.phase >= swing_share:
                foot.lift, foot.down = 0.0, True        # it is already moving with the floor
        for foot, rest in turn_to_step:
            if foot.down and (moving or math.dist((foot.x, foot.y), rest) > SETTLED_MM):
                foot.down, foot.x0, foot.y0 = False, foot.x, foot.y

        # 2. Feet on the floor ride backwards under the body, as fast as the legs allow.
        k = self.held_back = self._within_reach(dt, vx, vy, wz)
        ax, ay, aw = vx * k, vy * k, wz * k
        c, s = math.cos(-aw * dt), math.sin(-aw * dt)

        def with_the_floor(foot):
            px, py = foot.x - ax * dt, foot.y - ay * dt
            foot.x, foot.y = c * px - s * py, s * px + c * py

        for foot in self.feet:
            if foot.down:
                with_the_floor(foot)

        # 3. Feet in the air: straight up over the floor, across to the landing spot, straight down.
        for foot, rest in zip(self.feet, self.rest):
            if foot.down:
                continue
            u = foot.phase / swing_share                # 0 to 1 through its time in the air
            if u < self.dwell:
                with_the_floor(foot)
                foot.x0, foot.y0 = foot.x, foot.y       # where the crossing will start from
            elif u > 1.0 - self.dwell:
                with_the_floor(foot)
            else:
                self._cross(foot, rest, (u - self.dwell) / (1.0 - 2.0 * self.dwell),
                            (vx, vy, wz), (ax, ay, aw))
            foot.lift = self.lift * (1 - math.cos(2 * math.pi * u)) / 2

        if not moving and all(f.down and math.dist((f.x, f.y), r) <= SETTLED_MM
                              for f, r in zip(self.feet, self.rest)):
            self.idle, self.twist, self.held_back = True, (0.0, 0.0, 0.0), 1.0
            self.set_speed(self.speed)                  # at rest the pace can change at once
        return ax, ay, aw

    # ---------------------------------------------------------------- the pieces

    def _fit(self, vx, vy, wz):
        """Cut the asked speed down, keeping its direction, until no foot's step is too long."""
        longest = max(math.hypot(vx - wz * y, vy + wz * x) for x, y in self.rest) * self.stance_s
        k = min(1.0, self.stride / longest) if longest > 1e-9 else 1.0
        return vx * k, vy * k, wz * k

    def _ease(self, want, dt):
        """Move the walking speed towards what is wanted, no faster than accel_s allows."""
        dv = self.top_speed / self.cfg["accel_s"] * dt
        dw = self.top_turn / self.cfg["accel_s"] * dt
        return tuple(now + max(-most, min(most, goal - now))
                     for now, goal, most in zip(self.twist, want, (dv, dv, dw)))

    def _ease_pace(self, dt):
        """Move the time of a step towards the speed setting's: from slowest to fastest in accel_s."""
        times = self.cfg["swing_s"]
        most = (max(times) - min(times)) / self.cfg["accel_s"] * dt
        self._swing_s += max(-most, min(most, times[self.speed - 1] - self._swing_s))

    def _landing(self, rest, vx, vy, wz):
        """Where a foot should come down: half a stance's travel ahead of its rest spot."""
        half = self.stance_s / 2
        return rest[0] + (vx - wz * rest[1]) * half, rest[1] + (vy + wz * rest[0]) * half

    def _cross(self, foot, rest, u, aim, actual):
        """Place a raised foot that is u (0-1) of the way across to where it will come down.

        The path is a smooth curve from where its rise ended to the point above its landing
        spot. The landing spot is chosen for the speed aimed for. The curve starts and ends
        moving at the speed the floor really has under the body right now, so the foot joins
        the "moving with the floor" parts at each end without a jerk.
        """
        vx, vy, wz = actual
        lx, ly = self._landing(rest, *aim)
        # it comes down moving with the floor for dwell x swing_s, so start that much upstream
        down_s = self.dwell * self.swing_s
        tx, ty = lx + (vx - wz * ly) * down_s, ly + (vy + wz * lx) * down_s
        t = self.swing_s * (1.0 - 2.0 * self.dwell)
        leave = (-(vx - wz * foot.y0) * t, -(vy + wz * foot.x0) * t)
        arrive = (-(vx - wz * ty) * t, -(vy + wz * tx) * t)
        h_from, h_leave = (1 + 2 * u) * (1 - u) ** 2, u * (1 - u) ** 2
        h_to, h_arrive = u * u * (3 - 2 * u), u * u * (u - 1)
        foot.x = h_from * foot.x0 + h_leave * leave[0] + h_to * tx + h_arrive * arrive[0]
        foot.y = h_from * foot.y0 + h_leave * leave[1] + h_to * ty + h_arrive * arrive[1]

    def _within_reach(self, dt, vx, vy, wz):
        """The share (0-1) of the speed aimed for that the legs can take right now.

        Each foot on the floor has a known time left until its next step, and may not get
        further than reach_mm from its rest spot before then. That gives every foot a speed
        limit; the body takes the lowest. In steady walking this is 1. It is lower when
        setting off (some legs have a long wait before their first step) and for a moment
        after a sharp change of direction.
        """
        k = 1.0
        for foot, rest in zip(self.feet, self.rest):
            if not foot.down:
                continue
            ux, uy = -(vx - wz * foot.y), -(vy + wz * foot.x)     # the floor's speed under this foot
            speed = math.hypot(ux, uy)
            # Time until this leg steps again, in whole ticks: a foot is moved once per tick, so
            # planning with the exact time would leave too little room for its last tick. With
            # a dwell it keeps moving with the floor while it rises, which needs room too.
            wait = max(1, math.ceil((1.0 - foot.phase) * self.period / dt - 1e-6)) * dt
            if self.dwell:
                wait += self.dwell * self.swing_s + dt
            if speed * wait < 1e-9:
                continue
            # how far it can still go that way before leaving the circle of radius reach
            ex, ey = foot.x - rest[0], foot.y - rest[1]
            along = (ex * ux + ey * uy) / speed
            inside = along * along - (ex * ex + ey * ey - self.reach ** 2)
            room = max(0.0, -along + math.sqrt(inside)) if inside > 0 else 0.0
            k = min(k, room / (speed * wait))
        return k
