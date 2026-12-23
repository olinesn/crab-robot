"""After the program has ended with a servo board it could not reach, servo power stays off.

That board still sends its last position. If the power pin is let go of, servo power comes back by itself
some seconds later (measured on the robot's board on 23 December 2026) and the servos pull again, with no
program running. So these tests look at what is left after the program has gone: the pin and the boards.

The stand-in for gpiozero does what the real one (2.0.1) does as a program ends: it turns every pin into an
input. The kernel then leaves each pin as it was last set.
"""
import sys
import types
from contextlib import contextmanager

import pytest

from crab import __main__ as cli
from crab.controller import Controller
from crab.hardware.pi import PiHardware
from helpers import Loop
from test_stop_in_time import HUNG, MODEL, REFUSED, SERVO_BOARDS, TROUBLE, all_of, only, the_pi

POWER_PIN = MODEL.hardware["servo_power_pin"]


class Gpiozero(types.ModuleType):
    """`gpiozero` with one program using it at a time. pins: {number: "high", "low" or "input"}, as the kernel
    and the board have them; they outlive the program."""

    def __init__(self, pins):
        super().__init__("gpiozero")
        self.pins, self._mine = pins, {}
        module = self

        class Pin:
            def __init__(self, number):
                self.number = number

            def close(self):
                module.pins[self.number] = "input"

        class OutputDevice:
            def __init__(self, number, initial_value=False):
                self.pin = module._mine.setdefault(number, Pin(number))
                self._set(initial_value)

            def _set(self, high):
                module.pins[self.pin.number] = "high" if high else "low"

            def on(self):
                self._set(True)

            def off(self):
                self._set(False)

            def close(self):
                self.pin.close()

        self.OutputDevice = OutputDevice

    def end_of_program(self):
        """What gpiozero does when Python exits, whether or not the program closed its pins."""
        for pin in self._mine.values():
            pin.close()
        self._mine = {}


class Robot:
    """The board and what outlives a program on it."""

    def __init__(self, kernel, clock, patch):
        self.kernel, self.clock, self.pins = kernel, clock, {POWER_PIN: "input"}
        self._patch = patch
        self.started()

    def started(self):
        self.gpiozero = Gpiozero(self.pins)
        self._patch.setitem(sys.modules, "gpiozero", self.gpiozero)

    def run(self, *command):
        """One command of the program, from start to exit."""
        self.started()
        try:
            return cli.main(list(command))
        finally:
            self.gpiozero.end_of_program()

    @property
    def pulling(self):
        """Would servos with S2 on pull now, or in half a minute, with nobody in charge?"""
        power = self.pins[POWER_PIN] != "high"      # an input lets the supply drift back on
        signal = any(self.kernel.chips[a].pulse_us(c) is not None for a in SERVO_BOARDS for c in range(16))
        return power and signal


@contextmanager
def the_robot():
    with the_pi() as (_, kernel, _, clock), pytest.MonkeyPatch.context() as patch:
        yield Robot(kernel, clock, patch)


UNREACHABLE = {name: wrong for name, (wrong, _) in TROUBLE.items()}


@pytest.mark.parametrize("trouble", UNREACHABLE)
@pytest.mark.parametrize("command", [["pose", "stand"], ["joint", "head.pan", "20"]], ids=["pose", "joint"])
def test_no_servo_pulls_after_pose_or_joint_had_to_let_go(trouble, command, capsys):
    with the_robot() as robot:
        def sleep(s):
            robot.clock.sleep(s)
            if robot.clock.now > 5003:
                robot.kernel.trouble = UNREACHABLE[trouble]
        robot._patch.setattr(cli, "time", types.SimpleNamespace(monotonic=robot.clock, sleep=sleep))
        assert robot.run(*command) == 1
        assert not robot.pulling, robot.pins
        said = capsys.readouterr().err
        assert "stays off" in said and "crab release" in said and "S2" in said and "restart" in said


def test_nor_after_ctrl_c_on_a_hung_bus(capsys):
    with the_robot() as robot:
        def sleep(s):
            robot.clock.sleep(s)
            if robot.clock.now > 5003:
                robot.kernel.trouble = all_of(HUNG)
                raise KeyboardInterrupt
        robot._patch.setattr(cli, "time", types.SimpleNamespace(monotonic=robot.clock, sleep=sleep))
        assert robot.run("pose", "stand") == 1
        assert robot.pins[POWER_PIN] == "high" and not robot.pulling
        assert "stays off" in capsys.readouterr().err


def test_a_normal_end_leaves_the_pin_as_before(capsys):
    """Freenove's servo.py never switches servo power on, so it needs the pin let go of."""
    with the_robot() as robot:
        def sleep(s):
            robot.clock.sleep(s)
            if robot.clock.now > 5003:
                raise KeyboardInterrupt
        robot._patch.setattr(cli, "time", types.SimpleNamespace(monotonic=robot.clock, sleep=sleep))
        assert robot.run("pose", "stand") == 0
        assert robot.pins[POWER_PIN] == "input" and not robot.pulling, "the boards were told to stop"
        assert "stays off" not in capsys.readouterr().err


@pytest.mark.parametrize("trouble", UNREACHABLE)
def test_release_keeps_the_power_off_until_it_has_reached_both_boards(trouble, capsys):
    """What systemd runs after the watchdog has ended the program, and what clears the lock."""
    with the_robot() as robot:
        PiHardware(MODEL).set_servo_power(True)         # a program that was then killed: nothing closed
        for board in SERVO_BOARDS:
            robot.kernel.chips[board].write(bytes((0x06 + 4 * 1, 0, 0, 0x33, 0x01)))
        robot.gpiozero._mine = {}
        assert robot.pins[POWER_PIN] == "low" and robot.pulling
        robot.kernel.trouble = UNREACHABLE[trouble]
        for _ in range(2):
            assert robot.run("release") == 1
            assert robot.pins[POWER_PIN] == "high" and not robot.pulling
            said = capsys.readouterr()
            assert "Servos released" not in said.out and "stays off" in said.err
        robot.kernel.trouble = all_of(None)
        assert robot.run("release") == 0
        assert "Servos released." in capsys.readouterr().out
        assert robot.pins[POWER_PIN] == "input" and not robot.pulling, "the lock is gone, and the boards are quiet"


def test_the_program_started_on_a_hung_bus_keeps_servo_power_off_as_it_gives_up(capsys):
    """systemd starts it again every few seconds. Nothing may pull in between."""
    with the_robot() as robot:
        robot.kernel.chips[0x40].reg[0x00] = 0x20       # the boards still drive the pose of an earlier run
        robot.kernel.chips[0x40].write(bytes((0x06, 0, 0, 0x33, 0x01)))
        assert robot.pulling
        robot.kernel.trouble = all_of(HUNG)
        for command in (["--no-pad", "--no-camera"],) * 3 + (["pose", "stand"], ["joint", "head.pan", "20"]):
            assert robot.run(*command) == 1
            assert not robot.pulling
            said = capsys.readouterr().err
            assert "could not reach the robot's board" in said
            assert "stays off" in said and "crab release" in said and "S2" in said and "restart" in said


def test_a_board_in_use_by_another_program_is_not_called_locked(monkeypatch, capsys):
    """The pins are taken: nothing was cut, and nothing stays off."""
    class Busy(Exception):
        pass

    def taken(model):
        raise Busy("GPIO busy")

    monkeypatch.setattr("crab.hardware.pi.PiHardware", taken)
    for command in (["pose", "stand"], ["release"]):
        assert cli.main(command) == 1
        said = capsys.readouterr().err
        assert "systemctl stop crab-robot" in said and "stays off" not in said


def test_the_robot_program_ended_with_a_board_silent_keeps_servo_power_off():
    for wrong in (all_of(HUNG), only(REFUSED, 0x40), only(REFUSED, 0x41)):
        with the_robot() as robot:
            hw = PiHardware(MODEL)
            c = Controller(MODEL, hw)
            c.command("stand")
            loop = Loop(c, clock=robot.clock)
            loop.run(3.0)
            robot.kernel.trouble = wrong
            loop.run(1.0)
            assert c.mode == "off" and robot.pins[POWER_PIN] == "high"
            c.shutdown(clock=robot.clock, sleep=robot.clock.sleep)
            assert cli._let_go(hw) is False
            robot.gpiozero.end_of_program()
            assert robot.pins[POWER_PIN] == "high" and not robot.pulling


def test_a_board_that_comes_back_before_the_end_is_told_to_stop_and_nothing_is_locked():
    with the_robot() as robot:
        hw = PiHardware(MODEL)
        hw.set_servo_power(True)
        hw.write_servos({c: 90 for c in range(32)})
        robot.kernel.trouble = all_of(HUNG)
        with pytest.raises(OSError):
            hw.release()
        robot.kernel.trouble = all_of(None)
        assert cli._let_go(hw) is True
        robot.gpiozero.end_of_program()
        assert robot.pins[POWER_PIN] == "input" and not robot.pulling
