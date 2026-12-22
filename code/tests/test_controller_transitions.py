"""The controller at its awkward moments: standing up again after a cut-short sit, stopping half
way up, a loop that paused. test_controller.py has the ordinary course of things.

Time is a number the test moves forward, as there."""
import math

import pytest

from crab.controller import LOWER_S, SIT_SETTLE_MAX_S
from crab.intent import Intent
from helpers import DT, Bench, changed

FORWARD = Intent(forward=1.0)


def heights_until(bench, done, limit_s=10.0):
    heights = [bench.c.height]
    bench.until(lambda: heights.append(bench.c.height) or done(), limit_s=limit_s)
    return heights


def biggest_jump(heights):
    return max(abs(b - a) for a, b in zip(heights, heights[1:]))


def rising(bench):
    """Start standing up, and stop looking when the body is about half way."""
    bench.c.command("stand")
    bench.until(lambda: bench.c.height > 32)
    assert bench.c.mode == "standing_up"


# ---------------------------------------------------------------- standing up again

def test_after_a_stop_in_mid_stride_it_stands_up_from_its_belly_with_every_foot_down(bench, model):
    bench.stand()
    bench.until(lambda: sum(foot.lift > 10 for foot in bench.c.gait.feet) == 3,
                intent=Intent(forward=1.0, pan=1.0, tilt=1.0))
    bench.run(0.5, Intent(forward=1.0, pan=1.0, tilt=1.0))
    assert bench.c.pan > 0.2 and bench.c.tilt > 0.2
    bench.until(lambda: any(foot.lift > 10 for foot in bench.c.gait.feet), intent=FORWARD)
    bench.c.command("stop")
    bench.run(1.0)
    assert bench.c.mode == "off"

    bench.c.command("stand")
    bench.run(DT)
    assert bench.c.height == pytest.approx(model.stance["rest_height_mm"], abs=0.5), "the body lies on the floor"
    heights = []
    while bench.c.mode == "standing_up":
        heights.append(bench.c.height)
        assert all(foot.down and foot.lift == 0 for foot in bench.c.gait.feet)
        assert [(foot.x, foot.y) for foot in bench.c.gait.feet] == [model.rest_xy(leg) for leg in model.legs]
        bench.run(DT)
    assert biggest_jump(heights) < 0.8
    assert bench.hw.angles[model.pan.channel] == 90 and bench.hw.angles[model.tilt.channel] == 90, "looking ahead"


def test_stand_and_sit_pressed_together_after_a_stop_move_nothing_up(bench, model):
    bench.stand()
    bench.c.command("stop")
    bench.run(0.5)
    bench.c.command("stand")
    bench.c.command("sit")                 # both arrive within one tick
    bench.run(DT)
    assert bench.c.mode == "sitting_down"
    heights = heights_until(bench, lambda: bench.c.mode == "off")
    assert max(heights) == pytest.approx(model.stance["rest_height_mm"], abs=0.5), "it was lying down all along"


# ---------------------------------------------------------------- sitting down

def test_sitting_down_from_half_way_up_starts_from_there(bench, model):
    rising(bench)
    bench.c.command("sit")
    heights = heights_until(bench, lambda: bench.c.mode == "off")
    assert biggest_jump(heights) < 1.0, "no jump up to standing height first"
    assert heights[-1] == pytest.approx(model.stance["rest_height_mm"], abs=0.5)


def test_a_sit_after_one_that_was_cut_short_is_a_whole_one(bench, model):
    bench.stand()
    bench.c.command("sit")
    bench.until(lambda: bench.c.height < 40)           # already on its way down
    bench.c.command("stop")
    bench.run(0.5)
    bench.stand()
    bench.run(2.1, FORWARD)
    assert not bench.c.gait.idle
    bench.c.command("sit")
    heights = heights_until(bench, lambda: bench.c.mode == "off")
    assert bench.c.gait.idle, "the feet came home"
    assert biggest_jump(heights) < 1.0 and heights[-1] == pytest.approx(model.stance["rest_height_mm"], abs=0.5)


def test_it_still_sits_down_when_the_feet_never_come_home(bench, model):
    bench.stand()
    bench.run(1.0, FORWARD)
    bench.c.gait.step = lambda dt, vx, vy, wz: (0.0, 0.0, 0.0)      # the walk is stuck in mid-step
    assert not bench.c.gait.idle
    bench.c.command("sit")
    heights = heights_until(bench, lambda: bench.c.mode == "off", limit_s=SIT_SETTLE_MAX_S + LOWER_S + 0.2)
    assert heights[-1] == pytest.approx(model.stance["rest_height_mm"], abs=0.5)
    assert bench.hw.power is False


def test_flat_cells_while_standing_up_sit_it_down(model):
    bench = Bench(changed(model, battery={"smooth_s": 0.1}))
    rising(bench)
    bench.hw.volts = (6.0, 8.0)
    bench.until(lambda: bench.c.mode == "sitting_down", limit_s=0.6)
    bench.until(lambda: bench.c.mode == "off")
    assert "stood" not in bench.events() and "battery_flat" in bench.events()


# ---------------------------------------------------------------- the idle time

def test_the_idle_time_counts_from_having_stood_up_and_from_each_button(model):
    bench = Bench(changed(model, safety={"idle_sit_s": 1.5}))      # shorter than standing up takes
    bench.stand()
    bench.run(1.4)
    assert bench.c.mode == "active", "it counts from when it stood"
    for button in (("beep", None), ("speed", "up"), ("camera_mode", "toggle")):
        bench.c.command(*button)
        bench.run(1.4)
        assert bench.c.mode == "active", f"{button} counts as being there"
    bench.run(0.2)
    assert bench.c.mode == "sitting_down"


# ---------------------------------------------------------------- walking

def test_a_pause_in_the_loop_does_not_make_the_walk_leap(bench):
    bench.stand()
    bench.run(2.0, FORWARD)
    x, _, _ = bench.c.odom
    bench.t += 0.4                          # the program was held up: shorter than a silent driver's 0.5 s
    bench.run(DT, FORWARD)
    assert 0 < bench.c.odom[0] - x <= bench.c.gait.top_speed * 0.1 + 1e-6


def test_a_push_into_the_corner_turns_as_much_as_one_to_the_edge(model):
    def walking(forward, left):
        bench = Bench(model)
        bench.stand()
        bench.run(3.0, Intent(forward=forward, left=left, turn=0.5))
        return bench.c.gait.twist

    edge = math.sqrt(0.5)
    assert walking(1.0, 1.0) == pytest.approx(walking(edge, edge))


# ---------------------------------------------------------------- ending the program

def shut_down(bench, **options):
    """End the program. -> the body's height at every tick meanwhile."""
    now, heights = [bench.t], [bench.c.height]

    def sleep(s):
        now[0] += s
        heights.append(bench.c.height)

    bench.c.shutdown(clock=lambda: now[0], sleep=sleep, **options)
    assert bench.c.mode == "off" and bench.hw.power is False and bench.hw.angles == {}
    return heights


def test_ending_the_program_half_way_up_sits_it_down(bench, model):
    rising(bench)
    heights = shut_down(bench)
    assert heights[-1] == pytest.approx(model.stance["rest_height_mm"], abs=0.5), "lowered, not dropped"
    assert biggest_jump(heights) < 1.0


def test_ending_the_program_lets_go_even_if_sitting_down_takes_too_long(bench):
    bench.stand()
    shut_down(bench, limit_s=0.5)
