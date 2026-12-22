"""Rules the walk must keep whatever the sticks do. Hypothesis makes up the drives (profiles: conftest.py):
sticks pushed any way, the speed and the gait changed at any moment, ticks that come late.

test_gait.py drives the same walk along a few set routes and measures how fast and how far it goes."""
import math

import pytest

pytest.importorskip("hypothesis")
from hypothesis import assume, given
from hypothesis import strategies as st

from crab.model import RobotModel
from helpers import DT, changed, new_gait, support_margin

MODEL = RobotModel.load(local=None, calibration=None)
WITH_DWELL = changed(MODEL, gait={"dwell": 0.1})
FEWEST_DOWN = {"tripod": 3, "ripple": 4, "wave": 5}       # what design.md promises: 3, 2 and 1 in the air
REACH = MODEL.gait["reach_mm"]
ARC_MM = 0.1      # the walk plans a foot's room along a straight line; while turning the foot follows an arc

models = st.sampled_from([MODEL, WITH_DWELL])
patterns = st.sampled_from(sorted(FEWEST_DOWN))
speeds = st.sampled_from([1, 2, 3])
axis = st.sampled_from([0.0, 1.0, -1.0]) | st.floats(-1, 1)
sticks = st.tuples(axis, axis, axis)
STILL = (0.0, 0.0, 0.0)


def pieces(tick=st.just(DT), buttons=st.none()):
    """A drive: a list of (stick, how many ticks, how long each tick is, a button pressed first or None)."""
    return st.lists(st.tuples(sticks, st.integers(1, 50), tick, buttons), min_size=1, max_size=8)


button = st.none() | st.tuples(st.just("speed"), speeds) | st.tuples(st.just("pattern"), patterns)
# The controller cuts a tick to 0.1 s at most, and two readings of the clock can be the same.
ragged = st.sampled_from([DT, DT, 0.021, 0.0, 0.005, 0.04, 0.1])


def drive(gait, plan):
    """Walk the plan. After each tick yields (the feet before it, the motion the gait reports, the tick's length)."""
    for stick, ticks, dt, pressed in plan:
        if pressed:
            (gait.set_speed if pressed[0] == "speed" else gait.set_pattern)(pressed[1])
        for _ in range(ticks):
            before = [(f.x, f.y, f.lift, f.down, f.phase) for f in gait.feet]
            size = max(1.0, math.hypot(stick[0], stick[1]))        # as the controller does with a corner push
            moved = gait.step(dt, stick[0] / size * gait.top_speed, stick[1] / size * gait.top_speed,
                              stick[2] * gait.top_turn)
            yield before, moved, dt


def carried(x, y, moved, dt):
    """Where a spot on the floor is, seen from the body, after the body has made this motion."""
    vx, vy, wz = moved
    x, y = x - vx * dt, y - vy * dt
    c, s = math.cos(wz * dt), math.sin(wz * dt)
    return c * x + s * y, -s * x + c * y


@given(models, patterns, speeds, pieces(ragged, button))
def test_a_foot_on_the_floor_stays_on_its_spot(model, pattern, speed, plan):
    gait = new_gait(model, pattern, speed)
    for before, moved, dt in drive(gait, plan):
        for foot, (x, y, _, was_down, _) in zip(gait.feet, before):
            if foot.down and was_down:
                assert math.dist((foot.x, foot.y), carried(x, y, moved, dt)) < 1e-6


@given(models, patterns, speeds, pieces(ragged, st.none() | st.tuples(st.just("speed"), speeds)))
def test_enough_feet_are_down_and_the_body_is_over_them(model, pattern, speed, plan):
    gait = new_gait(model, pattern, speed)
    for _ in drive(gait, plan):
        planted = [(f.x, f.y) for f in gait.feet if f.down]
        assert len(planted) >= FEWEST_DOWN[pattern]
        assert support_margin(planted) > 0


@given(models, patterns, speeds, pieces(ragged, button))
def test_a_foot_is_lifted_and_set_down_gently(model, pattern, speed, plan):
    """On the floor its lift is 0; in the air it follows a smooth hump, low near both ends."""
    gait = new_gait(model, pattern, speed)
    for _ in drive(gait, plan):
        for foot in gait.feet:
            if foot.down:
                assert foot.lift == 0
            else:
                from_the_end = min(foot.phase / (1 - gait.pattern.duty), 1 - foot.phase / (1 - gait.pattern.duty))
                hump = model.gait["lift_mm"] * min(1.0, (math.pi * from_the_end) ** 2)
                assert 0 <= foot.lift <= hump + 1e-6


@given(models, patterns, speeds, pieces(buttons=button), st.floats(MODEL.stance["height_min_mm"], MODEL.stance["height_max_mm"]))
def test_no_leg_is_asked_for_more_than_it_can_do(model, pattern, speed, plan, height):
    # the speed button too: from fast to slow it once left feet 62 mm out
    gait = new_gait(model, pattern, speed)
    for _ in drive(gait, plan):
        for leg, foot, rest in zip(model.legs, gait.feet, gait.rest):
            if foot.down:
                assert math.dist((foot.x, foot.y), rest) <= REACH + ARC_MM
            _, fits = model.leg_servos(leg, (foot.x, foot.y, foot.lift - height))
            assert fits, f"{leg.name} can't reach {foot} with the body {height} mm up"


@given(models, patterns, speeds, pieces(ragged, button))
def test_every_number_stays_a_number(model, pattern, speed, plan):
    gait = new_gait(model, pattern, speed)
    for _, moved, _ in drive(gait, plan):
        assert all(math.isfinite(v) for v in (*moved, gait.phase, gait.held_back))
        assert all(math.isfinite(v) for f in gait.feet for v in (f.x, f.y, f.lift))
        assert 0 <= gait.held_back <= 1


@given(models, patterns, speeds, pieces(ragged, button))
def test_letting_go_brings_every_foot_home(model, pattern, speed, plan):
    gait = new_gait(model, pattern, speed)
    for _ in drive(gait, plan):
        pass
    limit = model.gait["accel_s"] + 2 * gait.period       # slow down, then at most one step for each foot
    for _ in range(math.ceil(limit / DT)):
        gait.step(DT, *STILL)
    assert gait.idle
    for foot, rest in zip(gait.feet, gait.rest):
        assert foot.down and foot.lift == 0 and math.dist((foot.x, foot.y), rest) <= 1.0
    assert gait.step(DT, *STILL) == STILL


@given(models, patterns, speeds, sticks)
def test_a_held_stick_gives_the_speed_asked_for(model, pattern, speed, stick):
    gait = new_gait(model, pattern, speed)
    size = max(1.0, math.hypot(stick[0], stick[1]))
    want = (stick[0] / size * gait.top_speed, stick[1] / size * gait.top_speed, stick[2] * gait.top_turn)
    assume(math.hypot(want[0], want[1]) > 1 or abs(want[2]) > 0.01)      # below this it stands still
    # cut down, keeping its direction, until the foot that travels furthest makes the longest step allowed
    longest = max(math.hypot(want[0] - want[2] * y, want[1] + want[2] * x) for x, y in gait.rest) * gait.stance_s
    k = min(1.0, model.gait["stride_mm"] / longest)
    for _ in range(math.ceil((model.gait["accel_s"] + 2 * gait.period) / DT)):
        moved = gait.step(DT, *want)
    assert moved == pytest.approx(tuple(v * k for v in want), rel=1e-6, abs=1e-6)


@given(models, patterns, speeds, sticks)
def test_in_a_steady_walk_each_step_is_centred_on_the_rest_spot(model, pattern, speed, stick):
    gait = new_gait(model, pattern, speed)
    assume(math.hypot(*stick[:2]) > 0.2)
    warm_up = math.ceil((model.gait["accel_s"] + 2 * gait.period) / DT)
    landed, middles, highest = {}, [], 0.0
    for tick, (before, moved, dt) in enumerate(
            drive(gait, [((stick[0], stick[1], 0.0), warm_up + math.ceil(2 * gait.period / DT), DT, None)])):
        if tick < warm_up:
            continue
        for i, (foot, was) in enumerate(zip(gait.feet, before)):
            highest = max(highest, foot.lift)
            if foot.down and not was[3]:
                landed[i] = foot.x, foot.y
            elif was[3] and not foot.down and i in landed:
                middles.append(math.dist(gait.rest[i], ((landed[i][0] + was[0]) / 2, (landed[i][1] + was[1]) / 2)))
    a_tick = gait.top_speed * DT
    assert len(middles) >= 4
    assert max(middles) <= a_tick + model.gait["dwell"] * gait.swing_s * gait.top_speed + 1e-6
    assert highest > 0.95 * model.gait["lift_mm"]


@given(patterns, speeds, pieces())
def test_with_a_dwell_a_foot_goes_straight_up_and_down(pattern, speed, plan):
    gait = new_gait(WITH_DWELL, pattern, speed)
    dwell, in_air = gait.dwell, 1 - gait.pattern.duty
    for before, moved, dt in drive(gait, plan):
        for foot, (x, y, _, was_down, was_phase) in zip(gait.feet, before):
            u, was_u = foot.phase / in_air, was_phase / in_air
            rising = not foot.down and u < dwell
            landing = not was_down and was_u > 1 - dwell and (foot.down or u > was_u)
            if rising or landing:
                assert math.dist((foot.x, foot.y), carried(x, y, moved, dt)) < 1e-6


@given(models, patterns, speeds, pieces(buttons=st.none() | st.tuples(st.just("pattern"), patterns)))
def test_the_pattern_changes_only_at_rest_and_the_last_one_asked_for_wins(model, pattern, speed, plan):
    gait = new_gait(model, pattern, speed)
    now, was_idle = gait.pattern_name, gait.idle
    for _ in drive(gait, plan):
        assert gait.pattern_name == now or was_idle
        now, was_idle = gait.pattern_name, gait.idle
    asked = [pressed[1] for *_, pressed in plan if pressed]
    for _ in range(math.ceil((model.gait["accel_s"] + 2 * gait.period) / DT) + 1):
        gait.step(DT, *STILL)
    assert gait.pattern_name == (asked[-1] if asked else pattern)


@given(models, patterns, speeds, pieces(buttons=button))
def test_no_foot_jumps(model, pattern, speed, plan):
    """The fastest a raised foot moves over the body: across its whole reach in the shortest swing. The
    curve it follows peaks at 1.5 times its average, and half the walking speed comes on top."""
    gait = new_gait(model, pattern, speed)
    swing = min(model.gait["swing_s"]) * (1 - 2 * gait.dwell)
    most = 1.5 * 2 * (REACH + 5) / swing * DT + 0.5 * new_gait(model, pattern, 3).top_speed * DT
    for before, _, _ in drive(gait, plan):
        for foot, (x, y, *_rest) in zip(gait.feet, before):
            assert math.dist((foot.x, foot.y), (x, y)) <= most


def steady(gait, stick, cycles=2):
    """Walk with this stick until the speed is steady, then yields each tick of the next few cycles."""
    settle = math.ceil((gait.cfg["accel_s"] + 2 * gait.period) / DT)
    for tick, record in enumerate(drive(gait, [(stick, settle + math.ceil(cycles * gait.period / DT), DT, None)])):
        if tick >= settle:
            yield record


@given(models, patterns, speeds, sticks)
def test_a_foot_leaves_and_meets_the_floor_at_the_floors_own_speed(model, pattern, speed, stick):
    """Next to the floor a foot may only drift from the spot under it as slowly as a smooth curve
    sets off: with the square of the time since it started across, or until it arrives.

    The walk counts in whole ticks: a foot that sets off part way through one misses the rest of that
    tick's ride with the floor (at most 4 mm, at speed 3)."""
    gait = new_gait(model, pattern, speed)
    assume(math.hypot(*stick[:2]) > 0.05 or abs(stick[2]) > 0.05)
    in_air = 1 - gait.pattern.duty
    reach_out = model.gait["stride_mm"] + gait.top_speed * gait.swing_s       # a step, plus the floor's own travel

    def across(foot_phase):
        """How far through its crossing, 0-1 (outside that, it moves with the floor)."""
        return (foot_phase / in_air - gait.dwell) / (1 - 2 * gait.dwell)

    for before, moved, dt in steady(gait, stick):
        for foot, (x, y, _, was_down, was_phase) in zip(gait.feet, before):
            if foot.down and was_down:
                continue
            was = 0.0 if was_down else max(0.0, across(was_phase))
            now = 1.0 if foot.down else min(1.0, max(0.0, across(foot.phase)))
            drift = math.dist((foot.x, foot.y), carried(x, y, moved, dt))
            if now < 0.2 and was == 0.0:
                missed = gait.top_speed * max(0.0, dt - now * gait.swing_s * (1 - 2 * gait.dwell))
                assert drift <= 3 * now ** 2 * reach_out + missed + ARC_MM
            elif was > 0.8 and now == 1.0:
                assert drift <= 3 * (1 - was) ** 2 * reach_out + ARC_MM


@given(st.sampled_from(["ripple", "wave", "tripod"]), speeds, sticks)
def test_legs_take_turns_in_the_order_the_robot_file_gives(pattern, speed, stick):
    gait = new_gait(MODEL, pattern, speed)
    assume(math.hypot(*stick[:2]) > 0.05 or abs(stick[2]) > 0.05)
    steps = MODEL.gait["patterns"][pattern]["steps"]
    turn = [next(k for k, group in enumerate(steps) if leg.name in group) for leg in MODEL.legs]
    turns = []
    for before, _, _ in steady(gait, stick):
        lifted = {turn[i] for i, (foot, was) in enumerate(zip(gait.feet, before)) if was[3] and not foot.down}
        assert len(lifted) <= 1, "two groups left the floor at once"
        turns += lifted
    assert len(turns) >= len(steps)
    assert all(b == (a + 1) % len(steps) for a, b in zip(turns, turns[1:]))


@given(patterns, speeds, sticks)
def test_with_a_dwell_a_foot_stays_within_reach_while_it_rises(pattern, speed, stick):
    """It still moves with the floor then, so the walk must have kept room for that, setting off
    included. A foot already up is no longer counted when the others let the walk speed up, which
    takes it up to 2 mm further."""
    gait = new_gait(WITH_DWELL, pattern, speed)
    for _ in drive(gait, [(stick, math.ceil(3 * gait.period / DT), DT, None)]):
        for foot, rest in zip(gait.feet, gait.rest):
            if not foot.down and foot.phase / (1 - gait.pattern.duty) < gait.dwell:
                assert math.dist((foot.x, foot.y), rest) <= REACH + 2
