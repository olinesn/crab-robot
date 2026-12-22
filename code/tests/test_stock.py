"""The new code must send the kit's servos the same angles the stock Freenove server would.

tests/data/stock_servo_angles.json holds what the stock formulas give for a spread of foot
positions (see its "about"). If these pass, a robot assembled and calibrated by Freenove's
tutorial stands and reaches the same way under this code, with no re-assembly.
"""
import json
from pathlib import Path

import pytest

from crab.model import RobotModel, offsets_from_stock_points

DATA = json.loads((Path(__file__).parent / "data" / "stock_servo_angles.json").read_text())


def check(model, leg, foot_body, case, tolerance):
    servos, fits = model.leg_servos(leg, foot_body)
    assert fits, f"leg {case['leg']} foot {case['foot']}: our limits cut short a pose the stock code allows"
    for channel, expected in zip(case["channels"], case["servo_deg"]):
        assert servos[channel] == pytest.approx(expected, abs=tolerance), (
            f"leg {case['leg']} foot {case['foot']} channel {channel}")


def test_channels_are_wired_as_the_stock_code_has_them(model):
    for case in DATA["leg_frame"]:
        leg = model.legs[case["leg"] - 1]
        assert [j.channel for j in leg.joints] == case["channels"]


def test_feet_given_in_the_leg_frame(model):
    assert len(DATA["leg_frame"]) >= 60
    for case in DATA["leg_frame"]:
        leg = model.legs[case["leg"] - 1]
        check(model, leg, leg.to_body(case["foot"]), case, 1e-4)


def test_feet_given_in_the_body_frame(model):
    # Stock body frame: x to the right, y forward, and its zero height 14 mm below the hips
    # (ours is level with them).
    assert len(DATA["body_frame"]) >= 30
    for case in DATA["body_frame"]:
        x, y, z = case["foot"]
        check(model, model.legs[case["leg"] - 1], (y, -x, z - 14), case, 1e-4)


def test_calibration_imported_from_the_stock_file(model):
    text = "\n".join("\t".join(str(v) for v in point) for point in DATA["calibration_points"]) + "\n"
    calibrated = RobotModel(model.cfg, offsets_from_stock_points(model, text))
    assert len(DATA["calibrated"]) >= 20
    for case in DATA["calibrated"]:
        leg = calibrated.legs[case["leg"] - 1]
        # offsets are stored to 3 decimals, so allow a thousandth of a degree per joint
        check(calibrated, leg, leg.to_body(case["foot"]), case, 2e-3)


def test_an_untouched_stock_calibration_means_no_offsets(model):
    offsets = offsets_from_stock_points(model, "140\t0\t0\n" * 6)
    assert set(offsets) == {j.name for leg in model.legs for j in leg.joints}
    assert all(v == 0 for v in offsets.values())


def test_assembly_pose_is_the_one_stock_servo_py_holds(model):
    ours = model.assembly_servos()
    for channel, expected in DATA["assembly_pose"]["servo_deg"].items():
        assert ours[int(channel)] == pytest.approx(expected, abs=1e-9)
    assert ours[model.pan.channel] == 90 and ours[model.tilt.channel] == 90
