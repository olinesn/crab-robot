"""The walk, checked the way a floor would: feet on the ground must not slide, enough of them
must be down to hold the robot up, and no leg may be asked for more than it can do."""
import math
import random

import pytest

from helpers import DT, changed, new_gait, support_margin

PATTERNS = {"tripod": 3, "ripple": 4, "wave": 5}      # pattern -> fewest feet it keeps on the floor
SPEEDS = (1, 2, 3)
FORWARD, LEFT, SPIN, MIXED, STILL = (1, 0, 0), (0, 1, 0), (0, 0, 1), (0.7, 0.3, 0.5), (0, 0, 0)
A_DRIVE = [(5.0, FORWARD), (2.0, STILL), (4.0, LEFT), (2.0, STILL), (4.0, SPIN), (2.0, STILL),
           (4.0, MIXED), (3.0, STILL)]


def wild_drive(seed, pieces=60):
    """Sticks thrown about at random: a new push every 0.2 to 1.5 s."""
    rng = random.Random(seed)
    return [(rng.uniform(0.2, 1.5), tuple(rng.uniform(-1, 1) for _ in range(3))) for _ in range(pieces)]


class Walk:
    """Runs a gait and tracks where the body and each foot are on the floor (the world frame)."""

    def __init__(self, gait):
        self.gait = gait
        self.x = self.y = self.heading = 0.0
        self.time = 0.0
        self.worst_slide = 0.0
        self.fewest_down = len(gait.feet)
        self.least_margin = math.inf
        self.farthest = 0.0
        self.highest = 0.0
        self.applied = (0.0, 0.0, 0.0)
        self.each_tick = []            # callables run after every tick, for one-off checks
        self.near_floor = {"rising": 0, "landing": 0}     # ticks checked just after lift-off, just before landing
        self.worst_near_floor_slide = 0.0
        self.highest_near_floor = 0.0

    def on_floor(self, foot):
        c, s = math.cos(self.heading), math.sin(self.heading)
        return self.x + c * foot.x - s * foot.y, self.y + s * foot.x + c * foot.y

    def part_of_swing(self, foot):
        """"rising" or "landing" while a raised foot is in the first or last `dwell` of its time up."""
        if foot.down:
            return None
        u = foot.phase / (1 - self.gait.pattern.duty)
        return "rising" if u < self.gait.dwell else "landing" if u > 1 - self.gait.dwell else None

    def tick(self, stick):
        g = self.gait
        before = [(f.down, self.on_floor(f)) for f in g.feet]
        parts = [self.part_of_swing(f) for f in g.feet]
        vx, vy, wz = g.step(DT, stick[0] * g.top_speed, stick[1] * g.top_speed, stick[2] * g.top_turn)
        self.applied = (vx, vy, wz)
        c, s = math.cos(self.heading), math.sin(self.heading)
        self.x += (c * vx - s * vy) * DT        # the body moves, then turns, as gait.step has it
        self.y += (s * vx + c * vy) * DT
        self.heading += wz * DT
        self.time += DT
        for foot, rest, (was_down, was_at), part in zip(g.feet, g.rest, before, parts):
            if was_down and foot.down:
                self.worst_slide = max(self.worst_slide, math.dist(was_at, self.on_floor(foot)))
            # a foot that has just left the floor, or is about to meet it, must not move over it
            still_rising = part == "rising" and self.part_of_swing(foot) == "rising"
            if still_rising or (was_down and self.part_of_swing(foot) == "rising") or (
                    part == "landing" and (foot.down or self.part_of_swing(foot) == "landing")):
                self.near_floor["rising" if (still_rising or was_down) else "landing"] += 1
                self.worst_near_floor_slide = max(self.worst_near_floor_slide,
                                                  math.dist(was_at, self.on_floor(foot)))
                self.highest_near_floor = max(self.highest_near_floor, foot.lift)
            self.farthest = max(self.farthest, math.dist((foot.x, foot.y), rest))
            self.highest = max(self.highest, foot.lift)
            assert foot.lift >= 0
            assert foot.lift == 0 or not foot.down
        planted = [(f.x, f.y) for f in g.feet if f.down]
        self.fewest_down = min(self.fewest_down, len(planted))
        self.least_margin = min(self.least_margin, support_margin(planted))
        for check in self.each_tick:
            check(self)

    def drive(self, plan):
        for seconds, stick in plan:
            for _ in range(round(seconds / DT)):
                self.tick(stick)
        return self


def all_cases():
    return [(pattern, speed) for pattern in PATTERNS for speed in SPEEDS]


@pytest.mark.parametrize("pattern,speed", all_cases())
@pytest.mark.parametrize("plan", ["a drive", "wild"])
def test_feet_on_the_floor_never_slide(model, pattern, speed, plan):
    walk = Walk(new_gait(model, pattern, speed)).drive(A_DRIVE if plan == "a drive" else wild_drive(speed))
    assert walk.worst_slide < 1e-6, "a planted foot moved across the floor"


@pytest.mark.parametrize("pattern,speed", all_cases())
@pytest.mark.parametrize("plan", ["a drive", "wild"])
def test_enough_feet_stay_down_and_hold_the_body_up(model, pattern, speed, plan):
    walk = Walk(new_gait(model, pattern, speed)).drive(A_DRIVE if plan == "a drive" else wild_drive(10 + speed))
    assert walk.fewest_down >= PATTERNS[pattern]
    # the middle of the body stays well inside the outline of the planted feet
    assert walk.least_margin > 50, f"only {walk.least_margin:.0f} mm from tipping"


@pytest.mark.parametrize("pattern,speed", all_cases())
def test_no_leg_is_asked_for_more_than_it_can_do(model, pattern, speed):
    gait = new_gait(model, pattern, speed)
    heights = (model.stance["height_min_mm"], model.stance["height_mm"], model.stance["height_max_mm"])

    def joints_fit(walk):
        for leg, foot in zip(model.legs, gait.feet):
            for height in heights:
                _, fits = model.leg_servos(leg, (foot.x, foot.y, foot.lift - height))
                assert fits, f"{leg.name} can't reach {foot} with the body {height} mm up"

    walk = Walk(gait)
    walk.each_tick.append(joints_fit)
    walk.drive(A_DRIVE + wild_drive(20 + speed, pieces=25))
    # reach_mm is the limit for planted feet; a foot in the air may swing a little past it
    assert walk.farthest <= model.gait["reach_mm"] + 4
    assert walk.highest == pytest.approx(model.gait["lift_mm"], abs=1.0)


@pytest.mark.parametrize("speed,limit", [(1, 230), (2, 300), (3, 400)])
def test_servos_are_not_asked_to_turn_too_fast(model, speed, limit):
    """Hobby servos of this size turn roughly 300 to 400 degrees a second with nothing on them.
    The kit's are unbranded and Freenove publishes no figure, so the default speed stays under
    300 and only the fastest setting goes near 400."""
    fastest = peak_servo_speed(model, new_gait(model, "tripod", speed), A_DRIVE)
    assert 100 < fastest < limit, f"{fastest:.0f} degrees a second"


@pytest.mark.parametrize("pattern", PATTERNS)
@pytest.mark.parametrize("was,then", [(1, 2), (2, 1), (2, 3), (3, 2), (1, 3), (3, 1)])
def test_changing_speed_mid_walk_does_not_jerk_the_legs(model, pattern, was, then):
    # Wherever in the cycle the button is pressed. The whole pace used to change in one tick: a
    # raised foot was up to 30 mm from where it had been, and its servos were asked for 1200
    # degrees a second. Speed 3 alone asks for nearly 400.
    height = model.stance["height_mm"]

    def servos(gait):
        angles = {}
        for leg, foot in zip(model.legs, gait.feet):
            angles.update(model.leg_servos(leg, (foot.x, foot.y, foot.lift - height))[0])
        return angles

    cycle = round(new_gait(model, pattern, was).period / DT)
    for pressed_after in range(0, cycle, 3):
        gait = new_gait(model, pattern, was)
        walk = Walk(gait).drive([(1.0 + pressed_after * DT, FORWARD)])
        last = servos(gait)
        gait.set_speed(then)
        assert gait.speed == then
        for _ in range(round((model.gait["accel_s"] + 2 * gait.period) / DT)):
            walk.tick(FORWARD)
            now = servos(gait)
            assert max(abs(now[c] - last[c]) for c in now) / DT < 400, "degrees a second"
            last = now
        assert walk.farthest <= model.gait["reach_mm"] + 4
        assert walk.worst_slide < 1e-6 and walk.fewest_down >= PATTERNS[pattern]
        assert walk.applied == pytest.approx((new_gait(model, pattern, then).top_speed, 0, 0)), "the new speed"


@pytest.mark.parametrize("dwell", [0.0, 0.1])
@pytest.mark.parametrize("way", [(1, 1, 0), (-1, 1, 0), (0, 1, 0)])
def test_slowing_down_while_changing_direction_keeps_every_foot_within_reach(model, way, dwell):
    # Turning and walking fade in and out separately, while the slower pace makes each step longer.
    # Together they asked for steps too long for the legs: planted feet ended up 62 mm out.
    model = changed(model, gait={"dwell": dwell})

    def within_reach(walk):
        for foot, rest in zip(walk.gait.feet, walk.gait.rest):
            # 0.1 mm: its room is planned along a straight line, and a turning foot follows an arc
            assert not foot.down or math.dist((foot.x, foot.y), rest) <= model.gait["reach_mm"] + 0.1

    for pressed_after in range(0, round(new_gait(model, "tripod", 3).period / DT), 2):
        gait = new_gait(model, "tripod", 3)
        walk = Walk(gait).drive([(1.0 + pressed_after * DT, SPIN)])
        walk.each_tick.append(within_reach)
        gait.set_speed(1)
        walk.drive([(0.24, way), (2.0, SPIN)])


def test_a_speed_chosen_at_rest_counts_from_the_first_step(model):
    gait = new_gait(model, "tripod", 1)
    Walk(gait).drive([(2.0, FORWARD), (4.0, STILL)])
    assert gait.idle
    gait.set_speed(3)
    assert gait.swing_s == model.gait["swing_s"][2]
    walking = new_gait(model, "tripod", 1)
    Walk(walking).drive([(2.0, FORWARD)])
    walking.set_speed(3)                       # chosen while walking, then sat down and stood up again
    walking.reset()
    assert walking.swing_s == model.gait["swing_s"][2]


@pytest.mark.parametrize("pattern,speed", all_cases())
def test_it_walks_as_far_as_it_says(model, pattern, speed):
    gait = new_gait(model, pattern, speed)
    walk = Walk(gait).drive([(8.0, FORWARD)])
    ideal = gait.top_speed * 8.0
    assert 0.90 * ideal < walk.x <= ideal + 1e-6       # a little is lost getting up to speed
    assert abs(walk.y) < 1e-6 and abs(walk.heading) < 1e-9
    assert walk.applied == pytest.approx((gait.top_speed, 0, 0)), "at full speed, and not held back"


def test_directions(model):
    assert Walk(new_gait(model)).drive([(3.0, (-1, 0, 0))]).x < -100          # backwards
    left = Walk(new_gait(model)).drive([(3.0, LEFT)])
    assert left.y > 100 and abs(left.x) < 1e-6                                # crab-wise to the left
    assert Walk(new_gait(model)).drive([(3.0, (0, -1, 0))]).y < -100
    spin = Walk(new_gait(model)).drive([(3.0, SPIN)])
    assert spin.heading > math.radians(40) and math.hypot(spin.x, spin.y) < 1e-6   # counter-clockwise, on the spot
    assert Walk(new_gait(model)).drive([(3.0, (0, 0, -1))]).heading < -math.radians(40)


def test_a_curve_is_walking_and_turning_at_once(model):
    walk = Walk(new_gait(model)).drive([(6.0, (0.6, 0, 0.6))])
    assert walk.heading > math.radians(30)
    assert walk.y > 20, "turning left while walking forward carries the robot to its left"
    assert walk.worst_slide < 1e-6


@pytest.mark.parametrize("pattern,speed", all_cases())
def test_letting_go_stops_it_standing_square(model, pattern, speed):
    gait = new_gait(model, pattern, speed)
    walk = Walk(gait).drive([(3.0, MIXED)])
    assert not gait.idle
    stopped_at = None
    for _ in range(round(6.0 / DT)):
        walk.tick(STILL)
        if gait.idle and stopped_at is None:
            stopped_at = walk.time - 3.0
    assert stopped_at is not None and stopped_at < 4.0, "never came to rest"
    for foot, rest in zip(gait.feet, gait.rest):
        assert foot.down and foot.lift == 0
        assert math.dist((foot.x, foot.y), rest) <= 1.0
    assert gait.step(DT, 0, 0, 0) == (0.0, 0.0, 0.0)


def test_standing_still_does_nothing(model):
    gait = new_gait(model)
    walk = Walk(gait).drive([(2.0, STILL)])
    assert gait.idle and walk.farthest == 0 and walk.highest == 0


@pytest.mark.parametrize("pattern", PATTERNS)
def test_a_tick_in_which_no_time_has_passed_moves_nothing(model, pattern):
    # Two readings of the clock can be the same, or a clock can be set back; the controller
    # then asks for a step of no length. That must be a step of no length, not a fault, and
    # the walk must carry on exactly as if it had not been asked.
    plain, doubled = new_gait(model, pattern), new_gait(model, pattern)

    def feet(gait):
        return [(f.x, f.y, f.lift, f.down, f.phase) for f in gait.feet]

    for tick in range(round(14.0 / DT)):            # four seconds of walking, then time to come to rest
        push = MIXED if tick < 200 else STILL
        want = (push[0] * plain.top_speed, push[1] * plain.top_speed, push[2] * plain.top_turn)
        moved = plain.step(DT, *want)
        assert doubled.step(DT, *want) == moved
        assert doubled.step(0.0, *want) == (0.0, 0.0, 0.0)
        assert doubled.step(-DT, *want) == (0.0, 0.0, 0.0)
        assert feet(doubled) == feet(plain)
    assert plain.idle and doubled.idle


def test_speed_builds_up_gradually(model):
    gait = new_gait(model)
    speeds = []
    for _ in range(round(1.0 / DT)):
        speeds.append(gait.step(DT, gait.top_speed, 0, 0)[0])
    assert speeds[0] < 0.1 * gait.top_speed
    assert all(b >= a - 1e-9 for a, b in zip(speeds, speeds[1:]))
    assert speeds[-1] == pytest.approx(gait.top_speed)
    full_after = next(i for i, v in enumerate(speeds) if v >= 0.999 * gait.top_speed) * DT
    assert full_after == pytest.approx(model.gait["accel_s"], abs=0.05)


def test_asking_for_too_much_is_cut_down_not_refused(model):
    gait = new_gait(model)
    walk = Walk(gait).drive([(4.0, (3, 3, 3))])       # far more than any stick can ask
    assert walk.worst_slide < 1e-6
    assert walk.farthest <= model.gait["reach_mm"] + 4
    assert math.hypot(*walk.applied[:2]) <= gait.top_speed + 1e-6


def test_faster_setting_walks_faster(model):
    tops = [new_gait(model, "tripod", speed).top_speed for speed in SPEEDS]
    assert tops == sorted(tops) and tops[0] < tops[-1]
    gait = new_gait(model)
    gait.set_speed(99)
    assert gait.speed == len(model.gait["swing_s"])
    gait.set_speed(-5)
    assert gait.speed == 1


def test_steadier_patterns_are_slower(model):
    tops = [new_gait(model, pattern).top_speed for pattern in ("tripod", "ripple", "wave")]
    assert tops[0] > tops[1] > tops[2]


def test_changing_pattern_mid_walk_stops_first_then_carries_on(model):
    gait = new_gait(model, "tripod")
    walk = Walk(gait).drive([(2.0, FORWARD)])
    gait.set_pattern("wave")
    seen_idle = False
    for _ in range(round(8.0 / DT)):
        walk.tick(FORWARD)                     # the stick stays pushed throughout
        if gait.pattern_name == "tripod":
            assert not seen_idle
        seen_idle = seen_idle or gait.idle
    assert seen_idle, "it must come to rest before changing"
    assert gait.pattern_name == "wave"
    assert walk.applied[0] == pytest.approx(gait.top_speed), "and then walk on"
    assert walk.worst_slide < 1e-6 and walk.fewest_down >= 3
    gait.set_pattern("no such pattern")
    assert gait.pattern_name == "wave"


def peak_servo_speed(model, gait, plan):
    """The fastest any leg servo is asked to turn over a drive, in degrees a second."""
    height = model.stance["height_mm"]
    fastest, last = 0.0, None

    def measure(walk):
        nonlocal fastest, last
        now = {}
        for leg, foot in zip(model.legs, gait.feet):
            now.update(model.leg_servos(leg, (foot.x, foot.y, foot.lift - height))[0])
        if last is not None:
            fastest = max(fastest, max(abs(now[c] - last[c]) for c in now) / DT)
        last = now

    walk = Walk(gait)
    walk.each_tick.append(measure)
    walk.drive(plan)
    return fastest


@pytest.mark.parametrize("pattern,speed", all_cases())
def test_with_a_dwell_feet_leave_and_meet_the_floor_straight_up_and_down(model, pattern, speed):
    """The optional dwell: for the first and last few millimetres of its time in the air a foot
    stays over one spot on the floor, so touching a little early or late doesn't scuff."""
    slow = changed(model, gait={"dwell": 0.1})
    walk = Walk(new_gait(slow, pattern, speed)).drive(A_DRIVE + wild_drive(30 + speed, pieces=20))
    assert walk.near_floor["rising"] > 50 and walk.near_floor["landing"] > 50
    assert walk.worst_near_floor_slide < 1e-6
    assert 1.0 < walk.highest_near_floor < 0.15 * slow.gait["lift_mm"], "the dwell covers the last few mm only"
    # and everything else still holds
    assert walk.worst_slide < 1e-6
    assert walk.fewest_down >= PATTERNS[pattern] and walk.least_margin > 50
    assert walk.farthest <= slow.gait["reach_mm"] + 8


def test_a_dwell_costs_servo_speed(model):
    """Why the dwell is off by default: the same walk needs faster servos with it on."""
    plain = peak_servo_speed(model, new_gait(model), A_DRIVE)
    with_dwell_model = changed(model, gait={"dwell": 0.1})
    with_dwell = peak_servo_speed(with_dwell_model, new_gait(with_dwell_model), A_DRIVE)
    assert model.gait["dwell"] == 0
    assert with_dwell > 1.15 * plain


def test_a_landing_foot_does_not_jump(model):
    """As shipped (no dwell) the swing is one smooth curve, and it ends where the foot lands."""
    gait = new_gait(model, "tripod", 2)
    walk = Walk(gait)
    jumps = []
    was = {}

    def watch(walk):
        for i, foot in enumerate(gait.feet):
            at = walk.on_floor(foot)
            if foot.down and was.get(i, (True, at))[0] is False:
                jumps.append(math.dist(at, was[i][1]))        # moved over the floor in its landing tick
            was[i] = (foot.down, at)

    walk.each_tick.append(watch)
    walk.drive([(5.0, FORWARD)])
    assert len(jumps) > 15
    assert max(jumps) < 1.0
    assert walk.worst_slide < 1e-6 and walk.fewest_down >= 3


def test_pattern_timing_comes_from_the_robot_file(model):
    gait = new_gait(model, "tripod")
    offsets = dict(zip([leg.name for leg in model.legs], gait.pattern.offsets))
    assert offsets["RF"] == offsets["RR"] == offsets["LM"]
    assert offsets["RM"] == offsets["LR"] == offsets["LF"]
    assert abs(offsets["RF"] - offsets["RM"]) == pytest.approx(0.5)
    wave = new_gait(model, "wave")
    assert sorted(wave.pattern.offsets) == pytest.approx([i / 6 for i in range(6)])
