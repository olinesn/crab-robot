"""The robot file: what is read from it, what is laid over it, and what it refuses."""
import copy
import json
import math

import pytest

from crab.model import DEFAULT_CONFIG, RobotModel, save_calibration
from helpers import changed


def test_joint_order_is_fixed(model):
    """A learned walking policy is trained against this order: changing it silently breaks it."""
    names = [j.name for j in model.joints()]
    assert names == [f"{leg}.{part}" for leg in ("RF", "RM", "RR", "LR", "LM", "LF")
                     for part in ("coxa", "femur", "tibia")] + ["head.pan", "head.tilt"]
    assert len({j.channel for j in model.joints()}) == 20


def test_legs_sit_where_the_kit_puts_them(model):
    by_name = {leg.name: leg for leg in model.legs}
    assert by_name["RF"].mount == pytest.approx((94 * math.cos(math.radians(36)), -94 * math.sin(math.radians(36))))
    assert by_name["LM"].mount == pytest.approx((0, 85), abs=1e-9)
    for leg in model.legs:
        x, y = model.rest_xy(leg)
        assert (y > 0) == (leg.side == "left"), "left legs rest on the left"
        assert math.hypot(x, y) == pytest.approx(math.hypot(*leg.mount) + 140)
        mirror = by_name[("L" if leg.side == "right" else "R") + leg.name[1]]
        assert model.rest_xy(mirror) == pytest.approx((x, -y)), "the two sides mirror each other"


def test_servo_angles_and_feet_convert_both_ways(model):
    for leg in model.legs:
        foot = (*model.rest_xy(leg), -45.0)
        servos, fits = model.leg_servos(leg, foot)
        assert fits
        assert model.foot_from_servos(leg, servos) == pytest.approx(foot, abs=1e-6)
        assert leg.to_body(leg.to_leg(foot)) == pytest.approx(foot)


def test_a_joint_limit_holds_the_servo_and_says_so(model):
    leg = model.legs[0]
    inside, fits = model.leg_servos(leg, (*model.rest_xy(leg), -45.0))
    assert fits
    tibia = leg.joints[2]
    servo, cut = tibia.servo_deg(math.radians(tibia.max_deg + 30))
    assert cut and servo == tibia.servo_deg(math.radians(tibia.max_deg))[0]
    far, fits = model.leg_servos(leg, leg.to_body((400.0, 0.0, 0.0)))
    assert not fits, "out of reach"
    assert all(0 <= angle <= 180 for angle in far.values())


def test_head_servos(model):
    assert model.head_servos(0.0, 0.0) == {model.pan.channel: 90, model.tilt.channel: 90}
    up_left = model.head_servos(math.radians(30), math.radians(20))
    assert up_left[model.pan.channel] == pytest.approx(90 + 30 * model.pan.sign)
    assert up_left[model.tilt.channel] == pytest.approx(90 + 20 * model.tilt.sign)
    assert model.head_servos(math.radians(400), 0.0)[model.pan.channel] in (0, 180), "held at the neck's limit"


def test_battery_grades(model):
    b = model.battery
    assert [model.battery_state(v) for v in (8.4, b["warn_v"], b["warn_v"] - 0.01, b["stop_v"],
                                             b["stop_v"] - 0.01, b["absent_v"], 3.9, 0.0)] == \
        ["ok", "ok", "low", "low", "flat", "flat", "absent", "absent"]
    assert b["stop_v"] / 2 >= 3.0, "never run a lithium cell below 3.0 V"


def test_no_cells_and_usb_power_reads_as_absent_not_flat(model):
    """What the robot's own reader gave on 22 December 2026 with no cells fitted and the Pi on USB power:
    0.1 V for the servo pair, 4.0 V for the Pi's. A supply a little stronger must not look flat either."""
    assert model.battery_state(0.1) == "absent"
    assert [model.battery_state(v, pi=True) for v in (0.1, 4.0, 4.3)] == ["absent"] * 3
    assert model.battery_state(5.0, pi=True) == "flat", "2.5 V a cell: a real pair, run right down"


def test_the_usb_supply_moves_only_the_pi_pairs_limit(model):
    """Nothing but its own cells feeds the servo pair, and its limit decides whether the robot sits down."""
    assert model.battery_state(4.1) == "flat" and model.battery_state(4.1, pi=True) == "absent"
    for volts in (8.0, 6.7, 6.3):
        assert model.battery_state(volts) == model.battery_state(volts, pi=True)


# ---------------------------------------------------------------- this robot's own files

def test_local_toml_is_laid_over_the_robot_file(tmp_path, model):
    local = tmp_path / "local.toml"
    local.write_text('[server]\npin = "2468"\n\n[head.tilt]\nsign = -1\n\n[stance]\nrest_height_mm = 27\n')
    mine = RobotModel.load(local=local, calibration=None)
    assert mine.cfg["server"] == {"port": model.cfg["server"]["port"], "pin": "2468"}, "the rest of the table is kept"
    assert mine.tilt.sign == -1 and mine.tilt.channel == model.tilt.channel
    assert mine.pan.sign == model.pan.sign
    assert mine.stance["rest_height_mm"] == 27 and mine.stance["height_mm"] == model.stance["height_mm"]
    assert len(mine.legs) == 6


def test_missing_local_files_are_fine(tmp_path, model):
    plain = RobotModel.load(local=tmp_path / "nope.toml", calibration=tmp_path / "nope.json")
    assert plain.cfg == model.cfg and plain.offsets == {}


def test_calibration_file_round_trip(tmp_path, model):
    path = tmp_path / "calibration.json"
    offsets = {j.name: round(0.37 * n - 3, 3) for n, leg in enumerate(model.legs) for j in leg.joints}
    save_calibration(offsets, path, source="point.txt")
    assert json.loads(path.read_text())["source"] == "point.txt"
    mine = RobotModel.load(local=None, calibration=path)
    assert mine.offsets == offsets
    leg = mine.legs[2]
    plain, _ = model.leg_servos(leg, (*model.rest_xy(leg), -45.0))
    shifted, _ = mine.leg_servos(leg, (*model.rest_xy(leg), -45.0))
    for joint in leg.joints:
        assert shifted[joint.channel] - plain[joint.channel] == pytest.approx(joint.sign * offsets[joint.name])


def test_calibration_for_some_other_robot_is_refused(tmp_path):
    path = tmp_path / "calibration.json"
    save_calibration({"RF.coxa": 1.0, "arm.claw": 2.0}, path)
    with pytest.raises(ValueError, match="arm.claw"):
        RobotModel.load(local=None, calibration=path)


def test_a_different_robot_file_can_be_named(tmp_path, model):
    other = tmp_path / "bigger.toml"
    other.write_text(DEFAULT_CONFIG.read_text().replace('femur_mm = 90', 'femur_mm = 120'))
    bigger = RobotModel.load(other, local=None, calibration=None)
    assert bigger.legs[0].shape.femur == 120 and model.legs[0].shape.femur == 90
    with pytest.raises(FileNotFoundError):
        RobotModel.load(tmp_path / "missing.toml")


# ---------------------------------------------------------------- mistakes it catches

def broken(model, edit):
    cfg = copy.deepcopy(model.cfg)
    edit(cfg)
    return cfg


def test_two_servos_on_one_channel_is_refused(model):
    cfg = broken(model, lambda c: c["legs"][1]["channels"].update(femur=15))
    with pytest.raises(ValueError, match=r"used twice.*15"):
        RobotModel(cfg)


def test_a_channel_on_no_board_is_refused(model):
    cfg = broken(model, lambda c: c["head"]["pan"].update(channel=32))
    with pytest.raises(ValueError, match="head.pan.*32"):
        RobotModel(cfg)


def test_a_sign_that_is_not_a_direction_is_refused(model):
    cfg = broken(model, lambda c: c["servo"]["left"]["femur"].update(sign=0))
    with pytest.raises(ValueError, match="sign must be 1 or -1"):
        RobotModel(cfg)


def test_a_gait_that_forgets_a_leg_is_refused(model):
    cfg = broken(model, lambda c: c["gait"]["patterns"]["tripod"].update(steps=[["RF", "RR", "LM"], ["RM", "LR"]]))
    with pytest.raises(ValueError, match="tripod.*every leg"):
        RobotModel(cfg)
    cfg = broken(model, lambda c: c["gait"]["patterns"]["wave"].update(duty=0.4))
    with pytest.raises(ValueError, match="wave.*duty"):
        RobotModel(cfg)


def test_changed_helper_leaves_the_original_alone(model):
    other = changed(model, safety={"idle_sit_s": 3})
    assert other.safety["idle_sit_s"] == 3 and model.safety["idle_sit_s"] == 120
