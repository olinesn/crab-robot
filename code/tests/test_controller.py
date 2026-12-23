"""The control loop on a simulated body. Time is a number the test moves forward, so none of
these wait on a real clock."""
import json
import math
import threading

import pytest

from crab.controller import ENGAGE_ORDER, ENGAGE_STEP_S, RISE_S, SETTLE_S, Controller
from crab.hardware import SimHardware
from crab.intent import Intent
from helpers import DT, Bench, Loop, changed

FORWARD = Intent(forward=1.0)


def leg_channels(model, index):
    return {j.channel for j in model.legs[index].joints}


# ---------------------------------------------------------------- off, standing up, sitting down

def test_it_starts_limp_and_unpowered(bench):
    bench.run(1.0)
    assert bench.c.mode == "off"
    assert bench.hw.power is False and bench.hw.angles == {}
    assert bench.c.telemetry()["mode"] == "off"


def test_sticks_do_nothing_until_it_stands(bench):
    bench.run(1.0, FORWARD)
    assert bench.c.mode == "off" and bench.hw.power is False and bench.hw.angles == {}


def test_legs_wake_one_at_a_time_then_the_body_rises(bench, model):
    c, hw = bench.c, bench.hw
    c.command("stand")
    bench.run(DT)
    assert c.mode == "standing_up" and hw.power is True
    assert set(hw.angles) == leg_channels(model, ENGAGE_ORDER[0]), "one leg first, to spread the current surge"
    bench.run(DT)          # look a quarter of the way into each leg's turn, clear of the changeovers
    woken = []
    for count in range(1, 7):
        expected = set().union(*(leg_channels(model, i) for i in ENGAGE_ORDER[:count]))
        if count == 6:
            expected |= {model.pan.channel, model.tilt.channel}      # the head joins last
        assert set(hw.angles) == expected
        woken.append(len(hw.angles))
        bench.run(ENGAGE_STEP_S)
    assert woken == [3, 6, 9, 12, 15, 20]
    assert c.height == pytest.approx(model.stance["rest_height_mm"], abs=0.5), "still on its belly while they wake"

    heights = []
    took = bench.until(lambda: heights.append(c.height) or c.mode == "active")
    assert took == pytest.approx(SETTLE_S + RISE_S, abs=0.1)
    assert all(b >= a - 1e-9 for a, b in zip(heights, heights[1:])), "the body only goes up"
    assert max(b - a for a, b in zip(heights, heights[1:])) < 0.8, "and never jumps"
    assert c.height == pytest.approx(model.stance["height_mm"])
    assert "stood" in bench.events()


def test_standing_pose_is_feet_on_their_rest_spots(bench, model):
    bench.stand()
    for leg in model.legs:
        expected, fits = model.leg_servos(leg, (*model.rest_xy(leg), -model.stance["height_mm"]))
        assert fits
        for channel, angle in expected.items():
            assert bench.hw.angles[channel] == pytest.approx(angle, abs=1e-6)
    assert bench.hw.angles[model.pan.channel] == 90 and bench.hw.angles[model.tilt.channel] == 90


def test_sit_brings_the_feet_home_lowers_and_lets_go(bench, model):
    bench.stand()
    bench.run(2.0, FORWARD)
    bench.c.command("sit")
    bench.run(DT, FORWARD)                     # the driver is still pushing the stick: sitting wins
    assert bench.c.mode == "sitting_down"
    heights = []
    took = bench.until(lambda: heights.append(bench.c.height) or bench.c.mode == "off", intent=FORWARD)
    assert took < 5.0
    assert heights[-1] == pytest.approx(model.stance["rest_height_mm"], abs=0.5)
    assert all(b <= a + 1e-9 for a, b in zip(heights, heights[1:])), "the body only goes down"
    assert bench.c.gait.idle, "the feet were back on their rest spots before it lowered"
    assert bench.hw.power is False and bench.hw.angles == {}
    assert bench.events()[-1] == "sat"


def test_toggle_stands_then_sits(bench):
    bench.c.command("toggle")
    bench.until(lambda: bench.c.mode == "active")
    bench.c.command("toggle")
    bench.until(lambda: bench.c.mode == "off")
    assert bench.hw.power is False


def test_stand_while_standing_and_sit_while_off_do_nothing(bench):
    bench.c.command("sit")
    bench.run(0.2)
    assert bench.c.mode == "off"
    bench.stand()
    writes = bench.hw.writes
    bench.c.command("stand")
    bench.run(0.2)
    assert bench.c.mode == "active" and bench.hw.writes > writes


# ---------------------------------------------------------------- walking, and stopping

def test_it_walks_where_the_stick_points(bench):
    bench.stand()
    bench.run(3.0, FORWARD)
    state = bench.c.telemetry()
    assert state["driver"] == "test"
    assert state["odom"][0] > 300 and abs(state["odom"][1]) < 1
    assert state["walk"][0] == pytest.approx(bench.c.gait.top_speed, abs=0.1)
    assert state["fits"] is True


def test_two_ticks_at_the_same_moment_do_not_upset_the_walk(model):
    plain, doubled = Bench(model), Bench(model)
    for bench in (plain, doubled):
        bench.stand()
        bench.run(1.0, FORWARD)
    last = doubled.t - DT                   # when the last tick was
    for _ in range(3):                      # the clock reads the same again
        doubled.c.submit("test", FORWARD, last)
        doubled.c.tick(last)
    assert doubled.c.mode == "active" and doubled.c.fault is None
    assert doubled.hw.angles == plain.hw.angles, "no time passed: nothing moved"
    for bench in (plain, doubled):
        bench.run(1.0, FORWARD)
    assert doubled.c.odom == pytest.approx(plain.c.odom)
    assert doubled.hw.angles == pytest.approx(plain.hw.angles)
    assert doubled.c.odom[0] > 250, "and it kept walking"


def test_a_diagonal_push_is_no_faster_than_a_straight_one(bench):
    bench.stand()
    bench.run(2.0, Intent(forward=1.0, left=1.0))          # a keyboard can ask for both at once
    vx, vy, _ = bench.c.gait.twist
    assert math.hypot(vx, vy) == pytest.approx(bench.c.gait.top_speed, rel=1e-6)
    assert vx == pytest.approx(vy)


def test_stop_cuts_everything_at_once(bench):
    bench.stand()
    bench.run(1.5, FORWARD)
    assert bench.hw.power is True and len(bench.hw.angles) == 20
    bench.c.command("stop")
    bench.run(DT, FORWARD)
    assert bench.c.mode == "off"
    assert bench.hw.power is False and bench.hw.angles == {}
    assert bench.events()[-1] == "stopped"
    bench.run(1.0, FORWARD)
    assert bench.hw.angles == {}, "and it stays limp however hard the stick is pushed"


def test_stop_works_while_standing_up_and_sitting_down(bench):
    bench.c.command("stand")
    bench.run(0.3)
    bench.c.command("stop")
    bench.run(DT)
    assert bench.c.mode == "off" and bench.hw.power is False
    bench.stand()
    bench.c.command("sit")
    bench.run(0.5)
    bench.c.command("stop")
    bench.run(DT)
    assert bench.c.mode == "off" and bench.hw.angles == {}


def test_a_driver_who_goes_silent_stops_the_walk(bench, model):
    bench.stand()
    bench.run(2.0, FORWARD)
    assert bench.c.gait.twist[0] == pytest.approx(bench.c.gait.top_speed)
    deadman = model.safety["deadman_s"]
    bench.run(deadman - 2 * DT)                # no more messages: Wi-Fi gone, pad out of range
    assert bench.c.gait.twist[0] == pytest.approx(bench.c.gait.top_speed), "still inside the deadman time"
    bench.run(4 * DT)
    assert bench.c.gait.twist[0] < bench.c.gait.top_speed, "slowing"
    assert bench.c.telemetry()["driver"] is None or bench.c.mux.current(bench.t)[1] is None
    took = bench.until(lambda: bench.c.gait.idle, limit_s=4.0)
    assert took < 2.5
    assert bench.c.mode == "active", "it stops walking but stays standing"


def test_releasing_the_stick_stops_sooner_than_the_deadman(bench):
    bench.stand()
    bench.run(2.0, FORWARD)
    bench.run(DT, Intent())                    # the app sends one neutral message on release
    assert bench.c.gait.twist[0] < bench.c.gait.top_speed


def test_two_drivers_first_keeps_control(bench):
    bench.stand()
    for _ in range(100):
        bench.c.submit("pad", FORWARD, bench.t)
        bench.c.submit("app-1", Intent(forward=-1.0), bench.t)
        bench.c.tick(bench.t)
        bench.t += DT
    assert bench.c.telemetry()["driver"] == "pad"
    assert bench.c.odom[0] > 100, "walked forward, the pad's way"
    bench.c.drop("pad")
    bench.run(1.0, Intent(forward=-1.0), source="app-1")
    assert bench.c.telemetry()["driver"] == "app-1"


# ---------------------------------------------------------------- the head

def test_right_stick_aims_the_head_and_stops_at_its_limits(bench, model):
    bench.stand()
    bench.run(0.5, Intent(pan=1.0))
    assert math.degrees(bench.c.pan) == pytest.approx(model.head["stick_rate_deg_s"] * 0.5, abs=3)
    assert bench.hw.angles[model.pan.channel] == pytest.approx(90 + math.degrees(bench.c.pan))
    bench.run(2.0, Intent(pan=1.0))
    assert math.degrees(bench.c.pan) == pytest.approx(model.pan.max_deg)
    bench.run(3.0, Intent(pan=-1.0, tilt=-1.0))
    assert math.degrees(bench.c.pan) == pytest.approx(model.pan.min_deg)
    assert math.degrees(bench.c.tilt) == pytest.approx(model.tilt.min_deg)
    bench.run(3.0, Intent(tilt=1.0))
    assert math.degrees(bench.c.tilt) == pytest.approx(model.tilt.max_deg)
    assert all(0 <= a <= 180 for a in bench.hw.angles.values())


def test_the_head_holds_its_aim_and_centres_on_command(bench):
    bench.stand()
    bench.run(0.4, Intent(pan=1.0, tilt=0.5))
    aimed = (bench.c.pan, bench.c.tilt)
    assert aimed[0] > 0.5
    bench.run(DT, Intent())                    # the stick is let go
    bench.run(1.0)
    assert (bench.c.pan, bench.c.tilt) == pytest.approx(aimed), "letting go leaves it where it points"
    bench.c.command("center")
    bench.run(1.0)
    assert bench.c.pan == pytest.approx(0, abs=1e-9) and bench.c.tilt == pytest.approx(0, abs=1e-9)


def test_an_absolute_aim_is_followed_no_faster_than_the_slew_limit(bench, model):
    """What a VR headset will send: "look exactly there"."""
    bench.stand()
    target = math.radians(60)
    steps = []
    for _ in range(50):
        before = bench.c.pan
        bench.run(DT, Intent(pan_to=target, tilt_to=math.radians(20)))
        steps.append(bench.c.pan - before)
    assert bench.c.pan == pytest.approx(target) and bench.c.tilt == pytest.approx(math.radians(20))
    assert max(steps) <= math.radians(model.head["slew_deg_s"]) * DT + 1e-9
    bench.run(DT, Intent(pan_to=math.radians(170)))
    bench.run(1.0, Intent(pan_to=math.radians(170)))
    assert math.degrees(bench.c.pan) == pytest.approx(model.pan.max_deg), "never past the neck's limit"


def test_camera_mode_walks_where_the_camera_looks_and_the_body_follows(bench):
    bench.stand()
    bench.run(0.5, Intent(pan=1.0))                         # look about 60 degrees to the left
    bench.c.command("camera_mode", "toggle")
    bench.run(DT, Intent())                                 # stick let go
    looking = bench.c.pan
    assert math.radians(50) < looking < math.radians(70)
    assert bench.c.camera_mode is True

    bench.run(0.6, FORWARD)
    vx, vy, wz = bench.c.gait.twist
    assert vy > 0 and wz > 0, "forward on the stick heads left, where the camera looks, and the body turns that way"
    world_aim = bench.c.odom[2] + bench.c.pan
    assert world_aim == pytest.approx(looking, abs=math.radians(1.5)), "the camera keeps looking at the same place"

    bench.run(8.0, FORWARD)
    assert abs(bench.c.pan) < math.radians(17), "the body has come round under the head"
    assert bench.c.odom[2] == pytest.approx(looking - bench.c.pan, abs=math.radians(1.5))
    heading = bench.c.odom[2]
    bench.run(2.0, FORWARD)
    assert bench.c.odom[2] == pytest.approx(heading, abs=math.radians(2)), "then it walks straight"

    bench.c.command("camera_mode", "toggle")
    bench.run(DT)
    assert bench.c.camera_mode is False


def test_a_silent_drivers_last_push_holds_for_the_deadman_time_only(bench, model):
    bench.stand()
    bench.run(0.1, Intent(pan=1.0))
    start = bench.c.pan
    bench.run(3.0)                             # no "let go" message ever arrives
    moved_for = (bench.c.pan - start) / math.radians(model.head["stick_rate_deg_s"])
    assert moved_for == pytest.approx(model.safety["deadman_s"], abs=2 * DT)


def test_without_camera_mode_the_head_does_not_steer(bench):
    bench.stand()
    bench.run(0.5, Intent(pan=1.0))
    bench.run(2.0, FORWARD)
    assert bench.c.odom[2] == 0 and abs(bench.c.odom[1]) < 1e-6


# ---------------------------------------------------------------- buttons

def test_speed_height_and_gait_buttons(bench, model):
    c = bench.c
    bench.stand()
    c.command("speed", "up")
    c.command("speed", "up")
    c.command("speed", "up")
    bench.run(DT)
    assert c.gait.speed == 3, "stops at the fastest"
    c.command("speed", "down")
    c.command("speed", 1)
    bench.run(DT)
    assert c.gait.speed == 1

    c.command("height", "up")
    bench.run(DT)
    assert c.stand_height == model.stance["height_mm"] + model.stance["height_step_mm"]
    assert c.height < c.stand_height, "the body eases up, it doesn't jump"
    bench.run(1.0)
    assert c.height == pytest.approx(c.stand_height)
    for _ in range(20):
        c.command("height", "up")
    bench.run(3.0)
    assert c.stand_height == model.stance["height_max_mm"] and c.height == pytest.approx(c.stand_height)
    assert c.telemetry()["fits"] is True
    for _ in range(20):
        c.command("height", "down")
    bench.run(3.0)
    assert c.height == pytest.approx(model.stance["height_min_mm"])

    assert c.gait.pattern_name == "tripod"
    c.command("gait", "next")
    bench.run(DT)
    assert c.gait.pattern_name == "ripple"
    c.command("gait", "wave")
    bench.run(DT)
    assert c.gait.pattern_name == "wave"
    c.command("gait", "next")
    bench.run(DT)
    assert c.gait.pattern_name == "tripod"


def test_nonsense_commands_are_ignored(bench):
    bench.stand()
    for name, value in (("speed", "sideways"), ("speed", None), ("height", float("nan")), ("speed", 10 ** 400), ("height", -10 ** 400), ("height", "9"),
                        ("gait", "moonwalk"), ("gait", None), ("fly", None), ("camera_mode", None)):
        bench.c.command(name, value)
    bench.run(0.2)
    assert bench.c.mode == "active" and bench.c.fault is None
    assert bench.c.gait.speed == 2 and bench.c.stand_height == 45 and bench.c.gait.pattern_name == "tripod"


def test_beep_sounds_the_buzzer_briefly(bench):
    bench.c.command("beep")
    bench.run(DT)
    assert bench.hw.buzzing is True
    bench.run(0.3)
    assert bench.hw.buzzing is False


# ---------------------------------------------------------------- looking after the cells

def test_low_servo_cells_warn_but_still_drive(model):
    bench = Bench(model, SimHardware(servo_volts=6.7))
    bench.run(1.0)
    assert "battery_low" in bench.events()
    assert bench.c.telemetry()["battery"]["servo_state"] == "low"
    bench.stand()
    bench.run(1.0, FORWARD)
    assert bench.c.odom[0] > 20
    beeps = 0
    for _ in range(round(31 / DT)):
        was = bench.hw.buzzing
        bench.run(DT)
        beeps += bench.hw.buzzing and not was
    assert 2 <= beeps <= 3, "a short beep every 15 seconds"


def test_flat_servo_cells_sit_it_down_and_keep_it_down(model):
    bench = Bench(model)
    bench.stand()
    bench.run(1.0, FORWARD)
    bench.hw.volts = (6.2, 8.0)
    took = bench.until(lambda: bench.c.mode != "active", limit_s=20, intent=FORWARD)
    assert 3 < took < 12, "after the reading has been low for a few seconds, not on one dip"
    assert bench.c.mode == "sitting_down" and "battery_flat" in bench.events()
    bench.until(lambda: bench.c.mode == "off", intent=FORWARD)
    assert bench.hw.power is False
    bench.c.command("stand")
    bench.run(0.5)
    assert bench.c.mode == "off", "it refuses to stand on flat cells"
    assert bench.events()[-1] == "battery_flat"


def test_a_dip_under_load_is_not_mistaken_for_flat_cells(model):
    bench = Bench(model)
    bench.stand()
    bench.run(1.0, FORWARD)
    bench.hw.volts = (5.9, 8.0)            # eighteen servos pulling hard for a moment
    bench.run(1.0, FORWARD)
    bench.hw.volts = (7.9, 8.0)
    bench.run(5.0, FORWARD)
    assert bench.c.mode == "active"
    assert "battery_flat" not in bench.events() and "battery_low" not in bench.events()


def test_servo_supply_switched_off_is_reported_as_that(model):
    bench = Bench(model, SimHardware(servo_volts=0.0))
    bench.run(1.0)
    assert bench.c.telemetry()["battery"]["servo_state"] == "absent"
    bench.c.command("stand")
    bench.run(0.5)
    assert bench.c.mode == "off"
    assert bench.events()[-1] == "servo_power_off"
    assert bench.hw.buzzing is False, "an absent set is not a flat one: no alarm"
    bench.hw.volts = (7.9, 8.0)            # the servos' cells are plugged in
    bench.run(1.0)
    assert bench.c.telemetry()["battery"]["servo_state"] == "ok", "seen at once, not averaged in slowly"
    bench.stand()


def test_pi_cells_low_warns_without_stopping_the_walk(model):
    bench = Bench(model, SimHardware(pi_volts=6.2))
    bench.stand()
    bench.run(3.0, FORWARD)
    assert bench.c.mode == "active"
    assert bench.c.telemetry()["battery"]["pi_state"] == "flat"
    buzzed = False
    for _ in range(round(3 / DT)):
        bench.run(DT, FORWARD)
        buzzed = buzzed or bench.hw.buzzing
    assert buzzed, "the buzzer says so"


def test_enforce_off_shows_the_voltage_but_never_refuses(model):
    bench = Bench(changed(model, battery={"enforce": False}), SimHardware(servo_volts=6.0))
    bench.stand()
    bench.run(3.0, FORWARD)
    assert bench.c.mode == "active"
    assert bench.c.telemetry()["battery"]["servo_state"] == "flat"
    assert bench.hw.buzzing is False


def beeps_in(bench, seconds, intent=None):
    """How often the buzzer starts to sound in this time."""
    count = 0
    for _ in range(round(seconds / DT)):
        was = bench.hw.buzzing
        bench.run(DT, intent)
        count += bench.hw.buzzing and not was
    return count


def test_a_lost_battery_reading_warns_then_sits_it_down_and_keeps_it_down(model):
    """The cells are unprotected, so a robot that can't read them must not walk on for long."""
    warn_s, sit_s = model.battery["unread_warn_s"], model.battery["unread_sit_s"]
    late = 1.1      # asked twice a second: up to 0.5 s to the first missed read, and 0.5 s past the limit
    bench = Bench(model)
    bench.stand()
    bench.run(1.0, FORWARD)
    assert bench.c.telemetry()["unread"] is None

    bench.hw.volts = None                       # the battery reader stops answering, mid-walk
    lost = bench.t
    took = bench.until(lambda: "battery_unread" in bench.events(), intent=FORWARD)
    assert warn_s <= took <= warn_s + late
    assert bench.hw.buzzing, "it beeps at once"
    bench.run(0.2, FORWARD)
    assert bench.c.telemetry()["battery"] is None and bench.c.telemetry()["unread"] == "sit"
    assert bench.c.mode == "active" and "battery_lost" not in bench.events(), "so far it only warns"

    bench.until(lambda: bench.c.mode != "active", intent=FORWARD)
    assert sit_s <= bench.t - lost <= sit_s + late
    assert bench.c.mode == "sitting_down" and bench.events()[-1] == "battery_lost"
    bench.until(lambda: bench.c.mode == "off", intent=FORWARD)
    assert bench.hw.power is False
    assert bench.events().count("battery_unread") == 1 and bench.events().count("battery_lost") == 1

    bench.c.command("stand")
    bench.run(0.5)
    assert bench.c.mode == "off", "it refuses to stand on cells it can't read"
    assert bench.events()[-1] == "battery_unread", "and says why"
    assert 2 <= beeps_in(bench, 31) <= 3, "a short beep every 15 seconds"

    bench.hw.volts = (7.9, 8.0)                 # the reader answers again
    bench.run(1.0)
    assert bench.c.telemetry()["battery"]["servo_state"] == "ok" and bench.c.telemetry()["unread"] is None
    assert beeps_in(bench, 16) == 0
    bench.stand()


def test_one_missed_battery_read_is_no_alarm(model):
    bench = Bench(model)
    bench.stand()
    bench.run(1.0, FORWARD)
    seen = bench.events()
    for _ in range(20):                         # every other read fails: a bad contact, say
        bench.hw.volts = None
        bench.run(0.5, FORWARD)
        assert bench.c.telemetry()["battery"]["servo"] == 7.9, "the last reading counts until the alarm"
        bench.hw.volts = (7.9, 8.0)
        bench.run(0.5, FORWARD)
    assert bench.c.mode == "active" and bench.events() == seen and not bench.hw.buzzing


def test_a_dip_right_after_a_missed_read_is_not_mistaken_for_flat_cells(model):
    bench = Bench(model)
    bench.stand()
    bench.run(1.0, FORWARD)
    bench.hw.volts = None
    bench.run(0.5, FORWARD)
    bench.hw.volts = (5.9, 8.0)                 # eighteen servos pulling hard for a moment
    bench.run(0.5, FORWARD)
    bench.hw.volts = (7.9, 8.0)
    bench.run(5.0, FORWARD)
    assert bench.c.mode == "active"
    assert "battery_flat" not in bench.events() and "battery_low" not in bench.events()


@pytest.mark.parametrize("dip", [0.0, 3.9, 4.1, 4.5, 5.0])
def test_one_deep_dip_does_not_sit_it_down_whatever_its_depth(model, dip):
    """Cells at 7.0 V; for one reading the servos drag them right down, and the next is still low."""
    bench = Bench(model, SimHardware(servo_volts=7.0))
    bench.stand()
    bench.run(1.0, FORWARD)
    for volts, seconds in ((dip, 0.5), (6.3, 0.5), (7.0, 8.0)):
        bench.hw.volts = (volts, 8.0)
        bench.run(seconds, FORWARD)
    assert bench.c.mode == "active" and "battery_flat" not in bench.events()


def test_a_dip_after_a_longer_gap_is_not_mistaken_for_flat_cells_either(model):
    """The warning has been given by then, but the cells are still the ones from before the gap."""
    bench = Bench(model, SimHardware(servo_volts=7.0))
    bench.stand()
    bench.run(1.0, FORWARD)
    for volts, seconds in ((None, 4.0), ((6.2, 8.0), 0.5), ((7.0, 8.0), 8.0)):
        bench.hw.volts = volts
        bench.run(seconds, FORWARD)
    assert "battery_unread" in bench.events()
    assert bench.c.mode == "active" and "battery_flat" not in bench.events()


def test_low_cells_are_announced_again_after_a_gap(model):
    """In between, the screen said only that the cells can't be read."""
    bench = Bench(model, SimHardware(servo_volts=6.7))
    bench.stand()
    bench.run(1.0, FORWARD)
    for volts, seconds in ((None, 4.0), ((6.7, 8.0), 1.0)):
        bench.hw.volts = volts
        bench.run(seconds, FORWARD)
    assert bench.c.mode == "active"
    assert [e for e in bench.events() if e.startswith("battery")] == ["battery_low", "battery_unread", "battery_low"]


def test_cells_changed_while_it_rests_are_seen_at_once(model):
    bench = Bench(model, SimHardware(servo_volts=6.0))
    bench.run(3.0)
    assert bench.c.telemetry()["battery"]["servo_state"] == "flat"
    bench.hw.volts = None
    bench.run(4.0)
    assert bench.c.telemetry()["unread"] == "sit"
    assert beeps_in(bench, 10) <= 1, "no longer the flat alarm: nobody knows how these cells are"
    bench.hw.volts = (8.2, 8.0)
    bench.run(0.6)
    assert bench.c.telemetry()["battery"]["servo"] == 8.2, "not averaged with the old cells"
    bench.stand()


@pytest.mark.parametrize("volts", [0.0, 3.9])
def test_a_servo_pair_with_no_voltage_while_it_stands_counts_as_no_reading(model, volts):
    """A robot that is up has servo power, so this reading is wrong, or LOAD was switched off under it.
    Either way nobody is watching these cells."""
    warn_s, sit_s = model.battery["unread_warn_s"], model.battery["unread_sit_s"]
    late = 1.1      # as in test_a_lost_battery_reading_warns_then_sits_it_down_and_keeps_it_down
    bench = Bench(model)
    bench.stand()
    bench.run(1.0, FORWARD)
    bench.hw.volts = (volts, 8.0)
    lost = bench.t
    took = bench.until(lambda: "battery_unread" in bench.events(), intent=FORWARD)
    assert warn_s <= took <= warn_s + late and bench.hw.buzzing
    bench.until(lambda: bench.c.mode != "active", intent=FORWARD)
    assert sit_s <= bench.t - lost <= sit_s + late
    assert bench.c.mode == "sitting_down" and bench.events()[-1] == "battery_lost"
    bench.until(lambda: bench.c.mode == "off", intent=FORWARD)
    assert bench.hw.power is False

    bench.run(1.0)                              # lying down, it is a supply that is switched off, as ever
    assert bench.c.telemetry()["battery"]["servo_state"] == "absent" and bench.c.telemetry()["unread"] is None
    assert beeps_in(bench, 16) == 0
    bench.c.command("stand")
    bench.run(0.5)
    assert bench.c.mode == "off" and bench.events()[-1] == "servo_power_off"
    bench.hw.volts = (7.9, 8.0)
    bench.run(1.0)
    bench.stand()


def test_enforce_off_only_warns_about_a_servo_pair_with_no_voltage(model):
    bench = Bench(changed(model, battery={"enforce": False}))
    bench.stand()
    bench.hw.volts = (0.0, 8.0)
    bench.run(30.0, FORWARD)
    assert bench.c.mode == "active" and bench.c.telemetry()["unread"] == "warn"
    assert "battery_lost" not in bench.events()


def test_one_deep_dip_of_the_pi_cells_sounds_no_flat_alarm(model):
    bench = Bench(model, SimHardware(pi_volts=7.0))
    bench.stand()
    bench.run(1.0)
    for volts, seconds in ((4.3, 0.5), (6.3, 0.5), (7.0, 5.0)):
        bench.hw.volts = (7.9, volts)
        assert beeps_in(bench, seconds) == 0
        assert bench.c.telemetry()["battery"]["pi_state"] == "ok"


def test_pi_cells_taken_out_on_usb_power_are_seen_within_a_second(model):
    bench = Bench(model)
    bench.run(1.0)
    bench.hw.volts = (7.9, 4.0)                 # what the robot's own reader gives then
    assert beeps_in(bench, 1.1) == 0, "no moment in between when they look flat"
    assert bench.c.telemetry()["battery"]["pi_state"] == "absent"
    assert bench.c.telemetry()["battery"]["servo_state"] == "ok"


def test_a_reading_that_returns_in_time_keeps_it_standing(model):
    bench = Bench(model)
    bench.stand()
    bench.hw.volts = None
    bench.run(model.battery["unread_sit_s"] - 1, FORWARD)
    assert "battery_unread" in bench.events()
    bench.hw.volts = (7.9, 8.0)
    bench.run(model.battery["unread_sit_s"], FORWARD)
    assert bench.c.mode == "active" and "battery_lost" not in bench.events()
    bench.hw.volts = None                       # lost once more: the time counts from the start again
    bench.run(model.battery["unread_sit_s"] - 1, FORWARD)
    assert bench.c.mode == "active" and bench.events().count("battery_unread") == 2


def test_a_robot_that_never_read_its_cells_refuses_to_stand(model):
    bench = Bench(model, SimHardware())
    bench.hw.volts = None
    bench.run(3.0)
    assert bench.events() == ["battery_unread"]
    bench.run(10.0)
    assert bench.events() == ["battery_unread"], "lying down already: nothing to sit down from"
    bench.c.command("stand")
    bench.run(0.5)
    assert bench.c.mode == "off" and bench.hw.power is False


@pytest.mark.parametrize("volts", [None, (0.0, 8.0)])
def test_cells_lost_while_it_stands_up_sit_it_down_too(model, volts):
    bench = Bench(changed(model, battery={"unread_warn_s": 0.5, "unread_sit_s": 1.0}))
    bench.run(0.1)
    bench.hw.volts = volts
    bench.c.command("stand")
    bench.run(0.1)
    assert bench.c.mode == "standing_up"
    bench.until(lambda: bench.c.mode == "sitting_down", limit_s=2)
    bench.until(lambda: bench.c.mode == "off")
    assert "stood" not in bench.events() and "battery_lost" in bench.events()


def test_enforce_off_warns_about_unreadable_cells_but_never_stops(model):
    bench = Bench(changed(model, battery={"enforce": False}))
    bench.stand()
    bench.hw.volts = None
    assert beeps_in(bench, 3.0, FORWARD) >= 1
    bench.run(30.0, FORWARD)
    assert bench.c.mode == "active" and bench.events().count("battery_unread") == 1
    assert bench.c.telemetry()["unread"] == "warn" and "battery_lost" not in bench.events()
    bench.c.command("stop")
    bench.run(0.1)
    bench.stand()


# ---------------------------------------------------------------- doing the safe thing unasked

def test_it_sits_down_when_nobody_touches_it(model):
    bench = Bench(changed(model, safety={"idle_sit_s": 6}))
    bench.stand()
    bench.run(4.0, FORWARD)
    bench.run(5.0)
    assert bench.c.mode == "active", "the idle time counts from the last push, not from standing up"
    bench.until(lambda: bench.c.mode == "off", limit_s=10)
    assert bench.events()[-2:] == ["idle", "sat"]
    assert bench.hw.power is False


def test_aiming_the_head_counts_as_being_there(model):
    bench = Bench(changed(model, safety={"idle_sit_s": 3}))
    bench.stand()
    for _ in range(4):
        bench.run(1.0, Intent(pan=0.3))
        bench.run(1.0, Intent(pan=-0.3))
    assert bench.c.mode == "active"


def test_a_pose_out_of_reach_is_flagged_not_fatal(model):
    tall = changed(model, stance={"height_max_mm": 260})
    bench = Bench(tall)
    bench.stand()
    bench.c.command("height", 260)
    bench.run(8.0)
    assert bench.c.telemetry()["fits"] is False
    assert bench.c.mode == "active" and bench.c.fault is None
    assert all(0 <= a <= 180 for a in bench.hw.angles.values())


class Flaky(SimHardware):
    """A body whose servo writes fail on demand, as a dead I2C bus would."""
    broken = False

    def write_servos(self, angles):
        if self.broken:
            raise OSError(121, "Remote I/O error")
        super().write_servos(angles)


def test_the_loop_keeps_its_rate_and_tells_the_watchdog(model):
    hw = SimHardware()
    controller = Controller(model, hw)
    controller.command("stand")
    loop = Loop(controller)
    loop.run(3.0)
    assert len(loop.sleeps) == pytest.approx(150, abs=2)
    assert all(s == pytest.approx(DT) for s in loop.sleeps)
    assert len(loop.beats) == 6, "twice a second"
    assert controller.mode == "active" and hw.writes > 100


def test_a_loop_that_fell_behind_does_not_sprint_to_catch_up(model):
    controller = Controller(model, SimHardware())
    now = [0.0]
    stop = threading.Event()
    ticks, sleeps = [], []
    real_tick = controller.tick

    def slow_tick(t):
        ticks.append(t)
        if len(ticks) == 5:
            now[0] += 1.0                   # the Pi was busy with something else for a second
        if len(ticks) == 30:
            stop.set()
        real_tick(t)

    def sleep(s):
        sleeps.append(s)
        now[0] += s

    controller.tick = slow_tick
    controller.run(stop, clock=lambda: now[0], sleep=sleep)
    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
    assert gaps[4] == pytest.approx(1.0)
    assert all(g == pytest.approx(DT) for g in gaps[:4] + gaps[5:]), "back to the steady rate at once, no burst"


def test_a_fault_in_the_loop_lets_go_of_the_servos_and_says_so(model):
    hw = Flaky()
    controller = Controller(model, hw)
    controller.command("stand")
    loop = Loop(controller)

    def break_it(elapsed):
        if elapsed > 3.0:
            hw.broken = True

    loop.run(4.0, break_it)
    assert controller.mode == "off" and hw.power is False and hw.angles == {}
    assert "OSError" in controller.fault
    state = controller.telemetry()
    assert state["fault"] == controller.fault and state["mode"] == "off"
    assert [name for _, name in controller._events].count("fault") == 1, "reported once, not every tick"

    hw.broken = False                       # the fault is put right; standing up clears it
    controller.command("stand")
    loop.run(3.0)
    assert controller.mode == "active" and controller.fault is None


def test_a_body_that_cannot_even_let_go_still_ends_up_off(model):
    class Stuck(Flaky):
        def release(self):
            if self.broken:
                raise OSError(121, "Remote I/O error")
            super().release()

    hw = Stuck()
    controller = Controller(model, hw)
    controller.command("stand")
    loop = Loop(controller)
    loop.run(3.0)
    hw.broken = True
    loop.run(1.0)
    assert controller.mode == "off" and "OSError" in controller.fault
    assert [name for _, name in controller._events].count("fault") == 1


def test_shutdown_sits_down_before_letting_go(model):
    bench = Bench(model)
    bench.stand()
    bench.run(1.0, FORWARD)
    now = [bench.t]
    seen = []

    def sleep(s):
        now[0] += s
        seen.append((bench.c.mode, bench.c.height))

    bench.c.shutdown(clock=lambda: now[0], sleep=sleep)
    assert bench.c.mode == "off" and bench.hw.power is False and bench.hw.angles == {}
    assert seen[0][0] == "sitting_down"
    assert min(h for _, h in seen) == pytest.approx(model.stance["rest_height_mm"], abs=0.5)


def test_shutdown_keeps_telling_the_watchdog_while_it_sits_down(model):
    # Sitting down takes seconds. The watchdog gives up after five without a sign of life, and
    # would then cut the sit-down short and drop the robot.
    bench = Bench(model)
    bench.stand()
    bench.run(1.0, FORWARD)
    now = [bench.t]
    beats = [bench.t]

    def sleep(s):
        now[0] += s

    bench.c.shutdown(clock=lambda: now[0], sleep=sleep, beat=lambda: beats.append(now[0]))
    beats.append(now[0])
    assert now[0] - bench.t > 2.0, "it did take a while"
    assert max(b - a for a, b in zip(beats, beats[1:])) <= 0.5 + 1e-9
    assert bench.c.mode == "off"


@pytest.mark.parametrize("can_let_go", [True, False])
def test_shutdown_with_a_body_that_has_stopped_answering_still_ends_off(model, can_let_go):
    class Dead(Flaky):
        def release(self):
            if self.broken and not can_let_go:
                raise OSError(121, "Remote I/O error")
            super().release()

    bench = Bench(model, Dead())
    bench.stand()
    bench.hw.broken = True                  # the servo boards stop answering
    now = [bench.t]

    def sleep(s):
        now[0] += s

    bench.c.shutdown(clock=lambda: now[0], sleep=sleep)     # must not raise: the program is on its way out
    assert bench.c.mode == "off" and "OSError" in bench.c.fault
    assert now[0] - bench.t < 0.1, "and it doesn't keep trying"
    if can_let_go:
        assert bench.hw.power is False


def test_shutdown_when_already_off_just_lets_go(bench):
    bench.c.shutdown(clock=lambda: 0.0, sleep=lambda s: pytest.fail("nothing to wait for"))
    assert bench.hw.power is False


# ---------------------------------------------------------------- what the app is told

def test_state_is_plain_json_with_what_the_app_draws(bench, model):
    bench.stand()
    bench.run(1.0, Intent(forward=0.5, pan=0.2))
    state = json.loads(json.dumps(bench.c.telemetry()))
    assert state["t"] == "state" and state["mode"] == "active" and state["driver"] == "test"
    assert len(state["feet"]) == 6 and all(len(f) == 4 for f in state["feet"])
    assert state["battery"] == {"servo": 7.9, "pi": 8.0, "servo_state": "ok", "pi_state": "ok"}
    assert state["head"][0] > 0
    assert state["gait"] == "tripod" and state["speed"] == 2 and state["camera_mode"] is False
    assert state["events"][-1][1] == "stood"
    numbers = [seq for seq, _ in state["events"]]
    assert numbers == sorted(numbers), "events are numbered so the app can tell new from old"

    shape = json.loads(json.dumps(bench.c.describe()))
    assert [leg["name"] for leg in shape["legs"]] == ["RF", "RM", "RR", "LR", "LM", "LF"]
    assert shape["gaits"] == ["tripod", "ripple", "wave"] and shape["speeds"] == 3
    assert shape["legs"][0]["rest"] == [189.3, -137.5]


def test_the_state_has_its_whole_shape_before_the_first_tick(bench):
    # A phone can connect in the moment before the control loop first runs. What it is told
    # then must have everything the app draws from, or the app trips over the missing parts.
    first = json.loads(json.dumps(bench.c.telemetry()))
    bench.run(DT)
    assert set(first) == set(bench.c.telemetry())
    assert first["mode"] == "off" and first["walk"] == [0.0, 0.0, 0.0] and first["battery"] is None
    assert len(first["feet"]) == 6 and first["events"] == [] and first["fault"] is None


def test_commands_from_other_threads_are_queued_not_run_there(bench):
    done = threading.Event()

    def press():
        bench.c.command("stand")
        bench.c.submit("thread", FORWARD, bench.t)
        done.set()

    threading.Thread(target=press).start()
    assert done.wait(2.0)
    assert bench.c.mode == "off", "nothing happens until the control loop's own tick"
    bench.run(DT)
    assert bench.c.mode == "standing_up"
