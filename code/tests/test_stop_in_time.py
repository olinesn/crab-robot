"""Servo power goes off in time when the I2C bus is in trouble: the promise in ../../design.md, "What stops
the robot".

The stand-in here is the kernel's side of /dev/i2c-1, one level below the FakeBus of test_hardware_pi.py. So
everything of ours runs for real on top of it: LinuxI2C, the board driver, the controller with its loop, and
`pose` and `joint`. It keeps what matters about the Pi's own bus (the kernel's i2c-dev.c, i2c-core-base.c and
i2c-designware-master.c, 6.18): one time-out for the whole bus, 1 s until a program sets it, that a message
on a hung bus waits out in full.

A time in the table is the worst case over the moment the trouble starts, so every test tries many moments.
Time is a number that messages and sleeps move forward: nothing waits.
"""
import ctypes
import types
from contextlib import contextmanager

import pytest

from crab import __main__ as cli
from crab.controller import Controller
from crab.hardware import pi
from crab.hardware.pi import PiHardware
from crab.intent import Intent
from crab.model import RobotModel
from helpers import DT, Clock, Loop
from test_hardware_pi import FakeADS7830, FakePCA9685, FakePin

PROMISE_S = 0.5             # design.md: servo power is off this long after the trouble starts...
RARE_S = 1.3                # ...and this long in the one case where a message can take 0.3 s
SERVO_BOARDS, READER = (0x41, 0x40), 0x48
I2C_SLAVE, I2C_TIMEOUT, I2C_RDWR, I2C_M_RD = 0x0703, 0x0702, 0x0707, 0x0001
EAGAIN, ENOTTY, ETIMEDOUT, EREMOTEIO = 11, 25, 110, 121     # Linux's numbers, whatever runs the tests
MODEL = RobotModel.load(local=None, calibration=None)


class Kernel:
    """What `os` and `fcntl` do with /dev/i2c-1 on the Pi. trouble(address) -> None for a message that goes
    through, or (seconds it takes, error number); the time "hung" stands for the bus's own time-out."""

    O_RDWR = 2
    RESET_S = 0.025             # the controller is set up again after a time-out: up to about this long

    def __init__(self, clock):
        self.clock = clock
        self.time_out = 1.0     # the kernel's default
        self.chips = {a: FakePCA9685() for a in SERVO_BOARDS} | {READER: FakeADS7830()}
        self.chips[READER].counts = {MODEL.battery["servo_adc_channel"]: 134, MODEL.battery["pi_adc_channel"]: 136}
        self.trouble = lambda address: None
        self.log = []           # (address, when it started, when it ended, whether it went through)
        self._files = {}

    def open(self, path, flags):
        assert path == "/dev/i2c-1"
        self._files[len(self._files) + 3] = None
        return len(self._files) + 2

    def close(self, fd):
        del self._files[fd]

    def ioctl(self, fd, request, value):
        if request == I2C_SLAVE:
            self._files[fd] = value
        elif request == I2C_TIMEOUT:
            self.time_out = value * 0.010       # for the whole bus, whichever file it was set through
        elif request == I2C_RDWR:
            self._transfer(bytes(value))
        else:
            raise OSError(ENOTTY, "not something /dev/i2c-1 does")

    def _transfer(self, request):
        """Several messages with nothing in between: read out of memory as the kernel does it on a 64-bit
        machine, from the numbers of its own i2c.h and i2c-dev.h, not with the program's structures."""
        assert len(request) == 16
        at, count = (int.from_bytes(part, "little") for part in (request[:8], request[8:12]))
        parts = []
        for i in range(count):
            message = ctypes.string_at(at + 16 * i, 16)
            address, flags, n = (int.from_bytes(message[j:j + 2], "little") for j in (0, 2, 4))
            parts.append((address, flags, n, int.from_bytes(message[8:], "little")))
        assert len({address for address, *_ in parts}) == 1, "the Pi's bus driver takes one address per transfer"
        chip = self._to(parts[0][0], sum(n + 1 for _, _, n, _ in parts) - 1)
        for _, flags, n, data in parts:
            if flags & I2C_M_RD:
                ctypes.memmove(data, chip.read(n), n)
            else:
                chip.write(ctypes.string_at(data, n))

    def _message(self, fd, n):
        return self._to(self._files[fd], n)

    def _to(self, address, n):
        started, wrong = self.clock.now, self.trouble(address)
        if wrong is None:
            self.clock.sleep((n + 1) * 9 / 400_000)
        else:
            seconds, number = wrong
            self.clock.sleep(self.time_out + self.RESET_S if seconds == "hung" else seconds)
            if number:
                self.log.append((address, started, self.clock.now, False))
                raise OSError(number, "stand-in")
        self.log.append((address, started, self.clock.now, True))
        return self.chips[address]

    def write(self, fd, data):
        self._message(fd, len(data)).write(bytes(data))
        return len(data)

    def read(self, fd, n):
        return self._message(fd, n).read(n)


class PowerPin(FakePin):
    """GPIO4, high = servo supply off. Notes when the supply was cut."""

    def __init__(self, clock):
        super().__init__(high=True)
        self.clock, self.cut_at = clock, []

    def on(self):
        if not self.high:
            self.cut_at.append(self.clock.now)
        super().on()


# What can be wrong, as the driver's code has it: (seconds a message takes, error it ends with).
HUNG = ("hung", ETIMEDOUT)                    # the clock line is held low
REFUSED = (0.0002, EREMOTEIO)                 # nobody answers at that address
LOST = (0.001, EAGAIN)                        # the data line is held low, the usual way it shows
FREEING = (0.3, EREMOTEIO)                    # ...and the controller trying to free it: rare


def all_of(wrong):
    return lambda address: wrong


def only(wrong, *addresses):
    return lambda address: wrong if address in addresses else None


TROUBLE = {
    "bus hung": (all_of(HUNG), PROMISE_S),
    "data line low": (all_of(LOST), PROMISE_S),
    "data line low, being freed": (all_of(FREEING), RARE_S),
    "nobody answers": (all_of(REFUSED), PROMISE_S),
    "board 0x40 silent": (only(REFUSED, 0x40), PROMISE_S),
    "board 0x41 silent": (only(REFUSED, 0x41), PROMISE_S),
}


@contextmanager
def the_pi():
    """The board driver on the stand-in kernel. -> (hw, kernel, power pin, clock)"""
    clock = Clock(5000.0)
    kernel, power = Kernel(clock), PowerPin(clock)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pi, "os", kernel)
        patch.setattr(pi, "fcntl", types.SimpleNamespace(ioctl=kernel.ioctl))
        patch.setattr(pi, "time", types.SimpleNamespace(monotonic=clock, sleep=clock.sleep))
        patch.setattr(cli, "time", types.SimpleNamespace(monotonic=clock, sleep=clock.sleep))
        yield (PiHardware(MODEL, pins=lambda *numbers: (power, FakePin(high=False))), kernel, power, clock)


def moments(first, last, n=24):
    """n moments spread over this stretch, so that they fall differently on the rhythms of 0.02, 0.1, 0.5
    and 1 s that the loop, the checks, the battery reader and the resending have."""
    return [first + (last - first) * i / (n - 1) for i in range(n)]


# ---------------------------------------------------------------- the robot program

class Drive:
    """The control loop, brought into one of its modes."""

    #          seconds from Stand to the start of this phase, and how long to spread the moments over
    PHASES = {"getting up": (0.0, 2.1), "standing": (2.4, 1.1), "walking": (2.4, 1.1), "sitting down": (2.4, 1.3)}

    def __init__(self, hw, clock, phase):
        self.c, self.phase, self.clock = Controller(MODEL, hw), phase, clock
        self.loop = Loop(self.c, clock=clock)
        self.c.command("stand")

    def _hold_stick(self, elapsed):
        if self.phase in ("walking", "sitting down") and self.c.mode != "sitting_down":
            self.c.submit("test", Intent(forward=1.0), self.clock.now)

    def run(self, seconds):
        self.loop.run(seconds, self._hold_stick)

    def to(self, moment):
        start, _ = self.PHASES[self.phase]
        if start:
            self.run(start)
        if self.phase == "sitting down":
            self.c.command("sit")
        self.run(moment)
        assert self.c.mode == {"getting up": "standing_up", "standing": "active", "walking": "active",
                               "sitting down": "sitting_down"}[self.phase], "the test's own timing"


@pytest.mark.parametrize("phase", Drive.PHASES)
@pytest.mark.parametrize("trouble", TROUBLE)
def test_servo_power_is_off_in_time_whenever_the_trouble_starts(trouble, phase):
    wrong, limit = TROUBLE[trouble]
    took = []
    for moment in moments(0.02, Drive.PHASES[phase][1]):
        with the_pi() as (hw, kernel, power, clock):
            drive = Drive(hw, clock, phase)
            drive.to(moment)
            assert power.high is False and not power.cut_at
            began, kernel.trouble = clock.now, wrong
            drive.run(1.5)
            assert power.cut_at, f"after 1.5 s of it servo power is still on ({moment:.2f} s into {phase})"
            took.append(power.cut_at[0] - began)
            assert drive.c.mode == "off" and drive.c.fault, "and the screen says why"
    assert max(took) <= limit, f"{max(took):.2f} s"


@pytest.mark.parametrize("trouble", TROUBLE)
def test_stop_does_not_wait_for_a_bus_in_trouble(trouble):
    """STOP is carried out between two messages: at most one update's worth of them is in its way."""
    wrong, _ = TROUBLE[trouble]
    for after in moments(0.0, 0.2, 5):
        with the_pi() as (hw, kernel, power, clock):
            drive = Drive(hw, clock, "walking")
            drive.to(0.5)
            began, pressed = clock.now, []

            def press():                    # from another thread, so also in the middle of a message
                if not pressed and clock.now - began >= after:
                    pressed.append(clock.now)
                    drive.c.command("stop")

            kernel.trouble = lambda address: (press(), wrong(address))[1]
            drive.run(1.5)
            assert power.cut_at[0] - (pressed or [began])[0] <= (0.65 if trouble.endswith("freed") else 0.12)


def test_a_resting_robot_on_a_hung_bus_keeps_its_loop_going_and_will_not_stand():
    """It used to take 25 s between two signs of life, so systemd ended the program every 5 s, for ever."""
    with the_pi() as (hw, kernel, power, clock):
        c = Controller(MODEL, hw)
        loop = Loop(c, clock=clock)
        loop.run(2.0)
        kernel.trouble = all_of(HUNG)
        loop.run(20.0)
        gaps = [b - a for a, b in zip(loop.beats, loop.beats[1:])]
        assert max(gaps) < 1.0, "systemd ends the program after 5 s without one"
        assert c.telemetry()["unread"] and c.mode == "off"
        c.command("stand")
        loop.run(1.0)
        assert c.mode == "off" and power.high is True
        kernel.trouble = all_of(None)
        loop.run(1.0)
        c.command("stand")
        loop.run(3.0)
        assert c.mode == "active" and c.fault is None, "and it stands again once the bus is well"


def test_a_board_that_resets_itself_is_noticed_within_a_fifth_of_a_second():
    for phase in Drive.PHASES:
        for moment in moments(0.02, Drive.PHASES[phase][1]):
            with the_pi() as (hw, kernel, power, clock):
                drive = Drive(hw, clock, phase)
                drive.to(moment)
                began = clock.now
                kernel.chips[0x40].power_on()
                drive.run(1.1)
                assert power.cut_at[0] - began <= 0.2 and "reset itself" in drive.c.fault


# ---------------------------------------------------------------- what must not stop it

@pytest.mark.parametrize("trouble", TROUBLE)
def test_trouble_that_passes_is_ridden_out(trouble):
    """A fifth of a second of any of it, ending in a good update: it stands on, and the boards have
    everything again."""
    wrong, limit = TROUBLE[trouble]
    lasts = 0.2 if limit == PROMISE_S else 0.0      # one of the 0.3 s ones is all there is room for
    for phase in ("standing", "walking"):
        for moment in moments(0.02, 1.1, 5):
            with the_pi() as (hw, kernel, power, clock):
                drive = Drive(hw, clock, phase)
                drive.to(moment)
                began = clock.now
                kernel.trouble = lambda address: wrong(address) if clock.now - began <= lasts else None
                drive.run(1.0)
                assert drive.c.mode == "active" and not power.cut_at, drive.c.fault


def test_one_lost_message_and_then_a_stalled_pi_do_not_drop_the_robot():
    """Only failures count, and only in a row. The time that passes while the Pi is busy with something else
    is no sign of a sick bus."""
    with the_pi() as (hw, kernel, power, clock):
        drive = Drive(hw, clock, "walking")
        drive.to(0.5)
        failed = []
        kernel.trouble = lambda address: failed.append(address) or REFUSED if not failed else None
        drive.run(DT)
        clock.sleep(0.6)
        drive.run(1.0)
        assert failed and drive.c.mode == "active" and not power.cut_at
        clock.sleep(0.6)                            # and the other way round: first the stall
        failed.clear()
        drive.run(1.0)
        assert failed and drive.c.mode == "active" and not power.cut_at


def test_a_silent_battery_reader_does_not_cut_servo_power():
    """It warns, then sits the robot down: a rule of its own."""
    with the_pi() as (hw, kernel, power, clock):
        drive = Drive(hw, clock, "standing")
        drive.to(0.5)
        kernel.trouble = only(REFUSED, READER)
        drive.run(8.0)
        assert drive.c.mode == "active" and drive.c.unread and not power.cut_at
        drive.run(8.0)
        assert drive.c.mode == "off" and drive.c.fault is None, "it sat down, it did not drop"


def test_a_slow_bus_that_works_is_not_a_fault():
    with the_pi() as (hw, kernel, power, clock):
        drive = Drive(hw, clock, "walking")
        drive.to(0.5)
        kernel.trouble = all_of((0.015, None))      # 15 ms a message instead of 1.5
        drive.run(5.0)
        assert drive.c.mode == "active" and not power.cut_at


# ---------------------------------------------------------------- pose and joint, which no watchdog looks after

@pytest.mark.parametrize("when", ["moving there", "holding"])
@pytest.mark.parametrize("command", [["pose", "stand"], ["joint", "head.pan", "20"]], ids=["pose", "joint"])
@pytest.mark.parametrize("trouble", [*TROUBLE, "board resets itself"])
def test_pose_and_joint_let_go_in_time_and_say_why(trouble, command, when, capsys):
    if when == "moving there":
        spread = moments(0.01, 0.9 if command[0] == "pose" else 0.05)
    else:
        spread = moments(2.0, 3.2)
    wrong, limit = TROUBLE.get(trouble, (None, 0.2))
    took = []
    for moment in spread:
        with the_pi() as (hw, kernel, power, clock), pytest.MonkeyPatch.context() as patch:
            patch.setattr(cli, "_real_body", lambda model: hw)
            powered, began = [], []

            def sleep(s):
                clock.sleep(s)
                if power.high is False:
                    powered.append(clock.now)
                    if not began and clock.now - powered[0] >= moment:
                        began.append(clock.now)
                        if wrong:
                            kernel.trouble = wrong
                        else:
                            kernel.chips[0x41 if command[0] == "joint" else 0x40].power_on()
                if began and clock.now - began[0] > 5:
                    raise KeyboardInterrupt

            patch.setattr(cli, "time", types.SimpleNamespace(monotonic=clock, sleep=sleep))
            code = cli.main(command)
            took.append(power.cut_at[0] - began[0])
            said = capsys.readouterr()
            assert code == 1 and "servo power is off" in said.err.lower(), said.err
            assert "Traceback" not in said.err
    assert max(took) <= limit, f"{max(took):.2f} s"


# ---------------------------------------------------------------- the time-out itself

def test_every_program_that_opens_the_bus_gives_it_the_short_time_out():
    with the_pi() as (hw, kernel, power, clock):
        assert kernel.time_out == pytest.approx(0.020)
        kernel.time_out = 1.0                       # as after a restart
        bus = pi.LinuxI2C(1)
        kernel.trouble = all_of(HUNG)
        with pytest.raises(OSError):
            bus.write(0x40, b"\0")
        _, started, ended, _ = kernel.log[-1]
        assert ended - started < 0.05, "already the first message has it"


def test_the_time_out_leaves_room_for_the_longest_message_at_the_slow_speed():
    """100 kHz is the fallback if a chip can't keep up with 400 (software.md, open question 9)."""
    longest = (1 + 16 * 4 + 1) * 9 / 100_000
    assert pi.BUS_TIME_OUT * 0.010 > 3 * longest
