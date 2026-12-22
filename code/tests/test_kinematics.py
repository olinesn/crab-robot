"""Leg geometry: joint angles <-> foot position."""
import itertools
import math

import pytest

from crab.kinematics import Leg3

LEG = Leg3(33, 90, 110)      # the kit's leg


def test_straight_out_and_level():
    assert LEG.fk((0, 0, 0)) == pytest.approx((33 + 90 + 110, 0, 0))


def test_signs_of_the_three_joints():
    x, y, z = LEG.fk((math.radians(30), 0, 0))
    assert y > 0, "coxa +: the leg swings to its left (counter-clockwise from above)"
    assert z == pytest.approx(0)
    assert LEG.fk((0, math.radians(30), 0))[2] > 0, "femur +: the leg lifts"
    assert LEG.fk((0, 0, math.radians(30)))[2] < 0, "tibia +: the knee folds the foot down"


def test_ik_matches_the_triangle_worked_by_hand():
    # Foot 140 mm out and level with the hip: the femur, the tibia and the 107 mm line from the
    # hip lift axis to the foot make a triangle with all three sides known.
    (coxa, femur, tibia), reachable = LEG.ik((140, 0, 0))
    assert reachable
    assert coxa == 0
    assert math.degrees(femur) == pytest.approx(
        math.degrees(math.acos((90**2 + 107**2 - 110**2) / (2 * 90 * 107))), abs=1e-9)
    assert math.degrees(tibia) == pytest.approx(
        180 - math.degrees(math.acos((90**2 + 110**2 - 107**2) / (2 * 90 * 110))), abs=1e-9)


def test_ik_undoes_fk_across_the_working_range():
    checked = 0
    for coxa, femur, tibia in itertools.product(range(-60, 61, 15), range(-70, 91, 10), range(5, 171, 11)):
        q = tuple(math.radians(v) for v in (coxa, femur, tibia))
        out = 33 + 90 * math.cos(q[1]) + 110 * math.cos(q[1] - q[2])
        if out <= 1:                # foot behind the hip axis: IK would rightly turn the hip round
            continue
        back, reachable = LEG.ik(LEG.fk(q))
        assert reachable
        assert back == pytest.approx(q, abs=1e-7)
        checked += 1
    assert checked > 1500


def test_fk_undoes_ik_for_reachable_feet():
    for x, y, z in itertools.product(range(60, 201, 20), range(-80, 81, 40), range(-120, 41, 20)):
        q, reachable = LEG.ik((x, y, z))
        if reachable:
            assert LEG.fk(q) == pytest.approx((x, y, z), abs=1e-6)


def test_too_far_stretches_towards_the_point():
    q, reachable = LEG.ik((400, 0, -100))
    assert not reachable
    assert q[2] == pytest.approx(0, abs=1e-2), "leg straight"
    foot = LEG.fk(q)
    assert math.hypot(foot[0] - 33, foot[2]) == pytest.approx(200, abs=1e-3)
    assert math.atan2(foot[2], foot[0] - 33) == pytest.approx(math.atan2(-100, 400 - 33), abs=1e-6)


def test_too_near_folds_as_far_as_it_can():
    # nearer the hip lift axis than the folded knee allows (110 - 90 = 20 mm)
    for point in ((33, 0, 0), (40, 0, 5), (45, 0, -10), (-50, 0, 0)):
        q, reachable = LEG.ik(point)
        assert not reachable
        assert math.degrees(q[2]) == pytest.approx(180, abs=0.2), "knee fully folded"


def test_any_point_gives_finite_angles_within_a_turn():
    for point in itertools.product((-300, -50, 0, 33, 50, 300), (-300, 0, 300), (-300, 0, 12, 300)):
        q, _ = LEG.ik(point)
        assert all(math.isfinite(v) and -math.pi <= v <= math.pi for v in q), point


def test_a_foot_tucked_behind_and_above_the_hip_is_not_a_full_turn_out():
    # Found by the round-trip test: this pose came back as femur 290 degrees, not -70, and the
    # joint limit would then have pushed the servo to the wrong end of its travel.
    q = tuple(math.radians(v) for v in (0, -70, 170))
    back, reachable = LEG.ik(LEG.fk(q))
    assert reachable
    assert math.degrees(back[1]) == pytest.approx(-70, abs=1e-6)
