"""Rules the leg geometry must keep for every leg and every point, not just the worked examples.
Hypothesis picks the inputs (profiles: conftest.py)."""
import math

import pytest

pytest.importorskip("hypothesis")
from hypothesis import assume, given
from hypothesis import strategies as st

from crab.kinematics import Leg3

mm = st.floats(-400, 400)
points = st.tuples(mm, mm, mm)
far_points = st.tuples(*[st.floats(-1e6, 1e6) | st.sampled_from([0.0, -0.0, 33.0, 233.0])] * 3)
# the kit's leg, and any other three-joint leg the robot file could describe
legs = st.just(Leg3(33, 90, 110)) | st.builds(Leg3, st.floats(0, 100), st.floats(20, 250), st.floats(20, 250))


def from_lift_axis(leg, p):
    """Point -> (level distance out, height) from the hip lift axis, in the leg's own upright plane."""
    return math.hypot(p[0], p[1]) - leg.coxa, p[2]


@given(legs, points)
def test_a_reachable_foot_goes_exactly_where_it_was_asked(leg, p):
    q, reachable = leg.ik(p)
    if reachable:
        assert math.dist(leg.fk(q), p) < 1e-5


@given(legs, points)
def test_reachable_means_between_folded_and_straight(leg, p):
    d = math.hypot(*from_lift_axis(leg, p))
    shortest, longest = abs(leg.femur - leg.tibia), leg.femur + leg.tibia
    assume(min(abs(d - shortest), abs(d - longest)) > 1e-3)      # on the very edge either answer will do
    assert leg.ik(p)[1] == (shortest < d < longest)


@given(legs, points)
def test_an_unreachable_foot_goes_as_near_as_the_leg_can(leg, p):
    q, reachable = leg.ik(p)
    assume(not reachable)
    out, z = from_lift_axis(leg, p)
    d = math.hypot(out, z)
    assume(d > 1e-3)                                             # on the axis itself every direction is as good
    can = min(max(d, abs(leg.femur - leg.tibia)), leg.femur + leg.tibia)
    knee = leg.femur * math.cos(q[1]), leg.femur * math.sin(q[1])
    foot = knee[0] + leg.tibia * math.cos(q[1] - q[2]), knee[1] + leg.tibia * math.sin(q[1] - q[2])
    assert math.dist(foot, (out / d * can, z / d * can)) < 1e-2, "not straight towards the point"


@given(legs, far_points)
def test_any_point_gives_angles_a_joint_can_have(leg, p):
    (coxa, femur, tibia), _ = leg.ik(p)
    assert -math.pi <= coxa <= math.pi and -math.pi <= femur <= math.pi
    assert 0 <= tibia <= math.pi, "the knee never bends backwards"


@given(legs, st.floats(-179, 179), st.floats(-80, 90), st.floats(1, 170))
def test_a_pose_comes_back_as_the_same_pose(leg, coxa, femur, tibia):
    q = tuple(math.radians(v) for v in (coxa, femur, tibia))
    out = leg.coxa + leg.femur * math.cos(q[1]) + leg.tibia * math.cos(q[1] - q[2])
    assume(out > 1)                             # behind the hip's turn axis the whole leg turns round instead
    d = math.hypot(out - leg.coxa, leg.fk(q)[2])
    assume(d > leg.reach_min + 1e-3 and d > 1)
    back, reachable = leg.ik(leg.fk(q))
    assert reachable
    assert back == pytest.approx(q, abs=1e-5)
