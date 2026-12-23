"""The Pi's board driver, against chips that behave as their datasheets say.

No Raspberry Pi is needed: FakeBus stands where /dev/i2c-1 would be and keeps each chip's
registers, with the rules that matter (a PCA9685 only takes a new divider while asleep, and
only steps through its registers when told to). What the servos would see is then read back
out of those registers as pulse widths.
"""
import sys
import types

import pytest

from crab import __main__ as cli
from crab.controller import Controller
from crab.hardware import pi
from crab.hardware.pi import ADS7830, CHECK_S, PCA9685, REFRESH_S, BoardReset, PiHardware
from crab.intent import Intent
from helpers import DT, Bench, Clock, Loop

MODE1, PRESCALE, LED0_ON_L = 0x00, 0xFE, 0x06
SLEEP, AUTO_INCREMENT, FULL_OFF = 0x10, 0x20, 0x10
OSCILLATOR_HZ = 25_000_000


class FakePCA9685:
    def __init__(self):
        self.ignored_prescale_writes = 0
        self.power_on()

    def power_on(self):
        """As the chip is when it powers up, and again after it resets itself."""
        self.reg = [0] * 256
        self.reg[MODE1] = 0x11                          # asleep, and not stepping through its registers
        self.reg[PRESCALE] = 0x1E                       # 200 Hz
        for channel in range(16):
            self.reg[LED0_ON_L + 4 * channel + 3] = FULL_OFF
        self.pointer = 0

    def _step(self):
        if self.reg[MODE1] & AUTO_INCREMENT:
            self.pointer = (self.pointer + 1) % 256

    def write(self, data):
        self.pointer = data[0]
        for value in data[1:]:
            if self.pointer == PRESCALE and not self.reg[MODE1] & SLEEP:
                self.ignored_prescale_writes += 1       # the real chip ignores it while running
            else:
                self.reg[self.pointer] = value
            self._step()

    def read(self, n):
        out = bytearray()
        for _ in range(n):
            out.append(self.reg[self.pointer])
            self._step()
        return bytes(out)

    @property
    def hz(self):
        return OSCILLATOR_HZ / (4096 * (self.reg[PRESCALE] + 1))

    def pulse_us(self, channel):
        """The pulse this channel is putting out, or None if it gives no signal."""
        on_l, on_h, off_l, off_h = self.reg[LED0_ON_L + 4 * channel: LED0_ON_L + 4 * channel + 4]
        if self.reg[MODE1] & SLEEP or off_h & FULL_OFF:
            return None
        counts = ((off_h & 0x0F) << 8 | off_l) - ((on_h & 0x0F) << 8 | on_l)
        return counts * 1e6 / (self.hz * 4096)


class FakeADS7830:
    def __init__(self):
        self.counts = {0: 0, 4: 0}      # input number -> reading
        self.noise = []                 # readings to hand out first, as a bouncing input would
        self.selected = None
        self.commands = []

    def write(self, data):
        self.commands.append(data[0])
        assert data[0] & 0x8C == 0x84, "single-ended, converter and reference left on, as the stock code asks"
        select = (data[0] >> 4) & 0x07
        self.selected = ((select << 1) | (select >> 2)) & 0x07      # the chip's odd numbering, undone

    def read(self, n):
        assert n == 1
        return bytes([self.noise.pop(0) if self.noise else self.counts[self.selected]])


class FakeBus:
    def __init__(self):
        self.chips = {0x40: FakePCA9685(), 0x41: FakePCA9685(), 0x48: FakeADS7830()}
        self.writes = []
        self.fail = 0                   # this many of the next messages fail, as a glitch would
        self.dead = set()               # addresses that never answer
        self.garbled = []               # values handed back by the next reads instead of the real ones
        self.clock = Clock()            # what the board driver on this bus goes by
        self.closed = False

    def _glitch(self, address):
        if address in self.dead:
            raise OSError(121, "Remote I/O error")
        if self.fail:
            self.fail -= 1
            raise OSError(121, "Remote I/O error")

    def write(self, address, data):
        self._glitch(address)
        self.writes.append((address, bytes(data)))
        self.chips[address].write(bytes(data))

    def read(self, address, n):
        self._glitch(address)
        real = self.chips[address].read(n)
        return bytes([self.garbled.pop(0)] * n) if self.garbled else real

    def write_read(self, address, data, n):
        self._glitch(address)                   # one transfer: it goes through or fails as a whole
        self.chips[address].write(bytes(data))
        return self.chips[address].read(n)

    def close(self):
        self.closed = True


class FakePin:
    def __init__(self, high):
        self.high = high
        self.closed = self.stays = False

    def on(self):
        self.high = True

    def off(self):
        self.high = False

    def stay(self):
        self.stays = True

    def close(self):
        self.closed = True


def fake_pins(made):
    def make(power_pin, buzzer_pin):
        made["numbers"] = (power_pin, buzzer_pin)
        made["power"], made["buzzer"] = FakePin(high=True), FakePin(high=False)
        return made["power"], made["buzzer"]
    return make


@pytest.fixture
def rig(model):
    bus, pins = FakeBus(), {}
    hw = PiHardware(model, bus=bus, pins=fake_pins(pins), sleep=lambda s: None, clock=bus.clock)
    return hw, bus, pins


def updates(hw, bus, angles, seconds):
    """Send these angles 50 times a second for this long, as the control loop does while standing still."""
    for _ in range(round(seconds / DT)):
        hw.write_servos(angles)
        bus.clock.sleep(DT)


# ---------------------------------------------------------------- one servo board

def test_board_is_set_to_50_hz_and_starts_with_every_servo_limp():
    bus = FakeBus()
    PCA9685(bus, 0x40, sleep=lambda s: None)
    chip = bus.chips[0x40]
    assert chip.reg[PRESCALE] == 121, "the stock code's divider"
    assert chip.hz == pytest.approx(50, abs=0.05)
    assert chip.ignored_prescale_writes == 0, "the divider was written while the chip was asleep"
    assert not chip.reg[MODE1] & SLEEP and chip.reg[MODE1] & AUTO_INCREMENT
    assert all(chip.pulse_us(c) is None for c in range(16))


def test_angles_become_the_stock_pulse_widths():
    bus = FakeBus()
    board = PCA9685(bus, 0x40, sleep=lambda s: None)
    board.set({0: 0, 1: 90, 2: 180, 15: 45})
    chip = bus.chips[0x40]
    half_a_count = 0.5e6 / (chip.hz * 4096) + 1e-9
    for channel, expected in ((0, 500), (1, 1500), (2, 2500), (15, 1000)):
        assert chip.pulse_us(channel) == pytest.approx(expected, abs=half_a_count)
    assert all(chip.pulse_us(c) is None for c in range(3, 15)), "channels not named get no signal"


def test_every_degree_is_within_half_a_count_of_ideal():
    bus = FakeBus()
    board = PCA9685(bus, 0x40, sleep=lambda s: None)
    chip = bus.chips[0x40]
    for tenth in range(0, 1801, 7):
        angle = tenth / 10
        board.set({5: angle})
        assert chip.pulse_us(5) == pytest.approx(500 + 2000 * angle / 180, abs=2.45)


def test_all_sixteen_channels_go_in_one_message():
    bus = FakeBus()
    board = PCA9685(bus, 0x40, sleep=lambda s: None)
    before = len(bus.writes)
    board.set({c: 10 * c for c in range(16)})
    assert len(bus.writes) == before + 1
    address, data = bus.writes[-1]
    assert address == 0x40 and data[0] == LED0_ON_L and len(data) == 1 + 16 * 4


def test_unchanged_angles_are_not_sent_again_unless_forced():
    bus = FakeBus()
    board = PCA9685(bus, 0x40, sleep=lambda s: None)
    board.set({3: 90})
    count = len(bus.writes)
    board.set({3: 90})
    assert len(bus.writes) == count
    board.set({3: 90}, force=True)
    assert len(bus.writes) == count + 1
    board.set({3: 91})
    assert len(bus.writes) == count + 2


def test_a_lost_message_is_sent_again_next_time():
    bus = FakeBus()
    board = PCA9685(bus, 0x40, sleep=lambda s: None)
    bus.fail = 1
    with pytest.raises(OSError):
        board.set({3: 90})
    assert bus.chips[0x40].pulse_us(3) is None
    board.set({3: 90})                  # the same angles: must not be skipped as "unchanged"
    assert bus.chips[0x40].pulse_us(3) == pytest.approx(1500, abs=2.45)


def test_a_board_left_driving_servos_is_quieted_when_the_program_starts():
    # the program was killed while the robot stood; the chip never lost its power or its settings
    bus = FakeBus()
    PCA9685(bus, 0x40, sleep=lambda s: None).set({3: 90, 4: 45})
    chip = bus.chips[0x40]
    assert chip.pulse_us(3) is not None
    PCA9685(bus, 0x40, sleep=lambda s: None)
    assert all(chip.pulse_us(c) is None for c in range(16))


def test_going_back_to_the_angles_before_a_lost_message_sends_them_again():
    bus = FakeBus()
    board = PCA9685(bus, 0x40, sleep=lambda s: None)
    board.set({3: 90})
    bus.fail = 1
    with pytest.raises(OSError):
        board.set({3: 120})             # how much of this arrived, nobody knows
    count = len(bus.writes)
    board.set({3: 90})
    assert len(bus.writes) == count + 1


def test_a_board_is_running_only_if_awake_and_stepping_through_its_registers():
    bus = FakeBus()
    board = PCA9685(bus, 0x40, sleep=lambda s: None)
    chip = bus.chips[0x40]
    for mode, running in ((AUTO_INCREMENT, True), (AUTO_INCREMENT | SLEEP, False), (0, False), (SLEEP, False)):
        chip.reg[MODE1] = mode
        assert board.running() is running, hex(mode)


# ---------------------------------------------------------------- the battery reader

def test_battery_reader_asks_for_the_right_inputs():
    bus = FakeBus()
    adc = ADS7830(bus, 0x48, 15 / 255)
    chip = bus.chips[0x48]
    chip.counts = {0: 134, 4: 136}
    assert adc.read(0) == pytest.approx(134 / 255 * 15)
    assert adc.read(4) == pytest.approx(8.0)
    assert chip.commands == [0x84, 0xA4], "the command bytes the stock code sends for inputs 0 and 4"


def test_battery_reader_waits_for_two_readings_that_agree():
    bus = FakeBus()
    adc = ADS7830(bus, 0x48, 15 / 255)
    chip = bus.chips[0x48]
    chip.counts = {0: 130, 4: 0}
    chip.noise = [90, 140]              # a stale value, then a bounce
    assert adc.read(0) == pytest.approx(130 / 255 * 15)


# ---------------------------------------------------------------- the whole board

def test_startup_leaves_the_servo_supply_off(rig, model):
    hw, bus, pins = rig
    assert pins["numbers"] == (model.hardware["servo_power_pin"], model.hardware["buzzer_pin"])
    assert pins["power"].high is True, "high = servo supply off"
    assert pins["buzzer"].high is False
    for address in model.hardware["pca9685"]:
        assert all(bus.chips[address].pulse_us(c) is None for c in range(16))


def test_the_real_pins_start_with_the_servo_supply_off(model, monkeypatch):
    """Without this the servos would have power, and nobody in charge of them, from the moment the
    program starts. gpiozero's OutputDevice sets the pin to initial_value as it is made."""
    made = []

    class OutputDevice(FakePin):
        def __init__(self, pin, initial_value=False):
            super().__init__(high=initial_value)
            made.append((pin, self))

    monkeypatch.setitem(sys.modules, "gpiozero", types.SimpleNamespace(OutputDevice=OutputDevice))
    PiHardware(model, bus=FakeBus(), sleep=lambda s: None)
    (power_pin, power), (buzzer_pin, buzzer) = made
    assert (power_pin, power.high) == (model.hardware["servo_power_pin"], True), "high = servo supply off"
    assert (buzzer_pin, buzzer.high) == (model.hardware["buzzer_pin"], False)


def test_servo_power_pin_is_low_for_on(rig):
    hw, bus, pins = rig
    hw.set_servo_power(True)
    assert pins["power"].high is False
    hw.set_servo_power(False)
    assert pins["power"].high is True


def test_channels_reach_the_right_board(rig):
    """Stock wiring: servo channels 0-15 are on the board at 0x41, 16-31 on the one at 0x40."""
    hw, bus, pins = rig
    hw.write_servos({15: 90, 0: 0, 16: 180, 31: 45})
    first, second = bus.chips[0x41], bus.chips[0x40]
    assert first.pulse_us(15) == pytest.approx(1500, abs=2.45)
    assert first.pulse_us(0) == pytest.approx(500, abs=2.45)
    assert second.pulse_us(0) == pytest.approx(2500, abs=2.45)        # channel 16
    assert second.pulse_us(15) == pytest.approx(1000, abs=2.45)       # channel 31
    assert first.pulse_us(1) is None and second.pulse_us(1) is None


def test_a_full_stand_pose_reaches_all_twenty_servos(rig, model):
    hw, bus, pins = rig
    angles = dict(model.head_servos(0.0, 0.0))
    for leg in model.legs:
        angles.update(model.leg_servos(leg, (*model.rest_xy(leg), -45.0))[0])
    writes = len(bus.writes)
    hw.write_servos(angles)
    assert len(bus.writes) == writes + 2, "one message per board"
    driven = sum(bus.chips[a].pulse_us(c) is not None for a in (0x40, 0x41) for c in range(16))
    assert driven == 20
    for channel, angle in angles.items():
        chip = bus.chips[model.hardware["pca9685"][channel // 16]]
        assert chip.pulse_us(channel % 16) == pytest.approx(500 + 2000 * angle / 180, abs=2.45)


def test_release_stops_every_signal_and_cuts_the_supply(rig):
    hw, bus, pins = rig
    hw.set_servo_power(True)
    hw.write_servos({c: 90 for c in range(32)})
    hw.release()
    assert pins["power"].high is True
    assert all(bus.chips[a].pulse_us(c) is None for a in (0x40, 0x41) for c in range(16))


def test_release_cuts_the_supply_even_if_the_bus_is_dead(rig):
    hw, bus, pins = rig
    hw.set_servo_power(True)
    hw.write_servos({15: 90})
    bus.fail = 99
    with pytest.raises(OSError):
        hw.release()
    assert pins["power"].high is True, "the power switch does not depend on I2C"


def test_release_with_one_board_dead_still_quiets_the_other(rig):
    hw, bus, pins = rig
    hw.set_servo_power(True)
    hw.write_servos({15: 90, 16: 90})
    bus.dead = {0x41}                           # the first board in the list stops answering
    with pytest.raises(OSError):
        hw.release()
    assert pins["power"].high is True
    assert bus.chips[0x40].pulse_us(0) is None, "the board that still answers was told to stop"


def test_the_supply_stays_off_if_a_board_cannot_be_set_up(rig):
    hw, bus, pins = rig
    bus.dead = {0x40}
    with pytest.raises(OSError):
        hw.set_servo_power(True)
    assert pins["power"].high is True, "no power to servos whose signals nobody controls"


def test_switching_on_sets_up_a_board_that_reset_while_resting(rig):
    hw, bus, pins = rig
    chip = bus.chips[0x41]
    chip.power_on()                             # lost everything while the robot sat unpowered
    assert chip.hz == pytest.approx(200, abs=5) and chip.reg[MODE1] & SLEEP
    hw.set_servo_power(True)
    assert pins["power"].high is False
    assert chip.hz == pytest.approx(50, abs=0.05) and not chip.reg[MODE1] & SLEEP
    assert all(chip.pulse_us(c) is None for c in range(16)), "and no servo is driven until it is told an angle"
    hw.write_servos({15: 90})
    assert chip.pulse_us(15) == pytest.approx(1500, abs=2.45)


def test_an_angle_outside_the_servos_range_is_held_at_the_end(rig):
    hw, bus, pins = rig
    hw.write_servos({15: 200, 14: -30})
    assert bus.chips[0x41].pulse_us(15) == pytest.approx(2500, abs=2.45)
    assert bus.chips[0x41].pulse_us(14) == pytest.approx(500, abs=2.45)


def test_a_glitch_or_two_is_ridden_out_but_a_dead_bus_is_an_error(rig):
    hw, bus, pins = rig
    hw.write_servos({15: 90})
    bus.fail = 3
    for angle in (91, 92, 93):
        updates(hw, bus, {15: angle}, DT)       # lost, and not fatal
    assert hw.bad_writes == 3
    hw.write_servos({15: 94})
    assert bus.chips[0x41].pulse_us(15) == pytest.approx(500 + 2000 * 94 / 180, abs=2.45)

    bus.fail = 10_000
    began = bus.clock.now
    with pytest.raises(OSError):
        for n in range(100):
            updates(hw, bus, {15: 90 + n % 2}, DT)
    assert 0.2 <= bus.clock.now - began <= 0.3, "a quarter of a second of failures before giving up"
    assert hw.bad_writes - 3 > 10


def test_failures_before_standing_up_do_not_count_against_the_new_stand(rig):
    hw, bus, pins = rig
    hw.set_servo_power(True)
    updates(hw, bus, {15: 90}, CHECK_S)
    bus.fail = 10
    updates(hw, bus, {15: 90}, 10 * DT)
    assert hw.bad_writes == 10 and bus.fail == 0
    hw.release()
    hw.set_servo_power(True)
    bus.fail = 10                               # 0.4 s of failures in all, but only 0.2 s since it stood up
    updates(hw, bus, {15: 91}, 10 * DT)
    assert hw.bad_writes == 20
    hw.write_servos({15: 90})
    assert bus.chips[0x41].pulse_us(15) == pytest.approx(1500, abs=2.45)


def test_release_is_sent_even_to_a_board_that_should_be_quiet_already(rig):
    hw, bus, pins = rig
    hw.release()
    chip = bus.chips[0x41]
    chip.reg[LED0_ON_L + 4 * 15 + 3] = 0x01     # one channel switched on by a glitch
    assert chip.pulse_us(15) is not None
    hw.release()
    assert chip.pulse_us(15) is None


def test_unchanged_angles_are_sent_again_every_second(rig):
    """A setting the chip lost to a glitch comes back, even though the angle asked for never changed."""
    hw, bus, pins = rig
    hw.set_servo_power(True)
    hw.write_servos({15: 90})
    chip = bus.chips[0x41]
    chip.reg[LED0_ON_L + 4 * 15 + 2] = 0        # one channel's pulse length, corrupted
    assert chip.pulse_us(15) != pytest.approx(1500, abs=2.45)
    updates(hw, bus, {15: 90}, REFRESH_S + DT)
    assert chip.pulse_us(15) == pytest.approx(1500, abs=2.45)


def test_a_board_that_reset_itself_is_noticed_at_once(rig):
    """After a dip in its supply the chip wakes up asleep with every output off: the legs go limp
    while the servos still have power. That has to stop the robot and say why, not carry on
    sending angles to a board that ignores them."""
    hw, bus, pins = rig
    hw.set_servo_power(True)
    hw.write_servos({15: 90, 16: 90})
    bus.chips[0x41].power_on()
    with pytest.raises(BoardReset, match="0x41"):
        updates(hw, bus, {15: 90, 16: 90}, CHECK_S + DT)
    assert not isinstance(BoardReset("x"), OSError), "or it would be ridden out as a bus glitch"

    hw.release()                                # what the controller does on any fault
    assert pins["power"].high is True
    hw.set_servo_power(True)                    # and standing up again sets the board up afresh
    hw.write_servos({15: 90})
    assert bus.chips[0x41].pulse_us(15) == pytest.approx(1500, abs=2.45)


def test_one_misread_of_a_boards_state_is_not_believed(rig):
    hw, bus, pins = rig
    hw.set_servo_power(True)
    updates(hw, bus, {15: 90}, 0.5)
    bus.garbled = [0xFF]                        # the next read comes back as nonsense
    updates(hw, bus, {15: 90}, CHECK_S + DT)
    assert bus.garbled == [], "the check did run"
    assert bus.chips[0x41].pulse_us(15) == pytest.approx(1500, abs=2.45)


# ---------------------------------------------------------------- with the control loop on top

def pi_rig(model):
    bus, pins = FakeBus(), {}
    bus.chips[0x48].counts = {model.battery["servo_adc_channel"]: 134, model.battery["pi_adc_channel"]: 136}
    return PiHardware(model, bus=bus, pins=fake_pins(pins), sleep=lambda s: None, clock=bus.clock), bus, pins


def test_a_stick_push_reaches_the_servos_as_the_right_pulses(model):
    """The whole chain with the real driver in it: intent -> gait -> joint angles -> the pulse
    each of the twenty channels puts out, read back from the chips' registers."""
    hw, bus, pins = pi_rig(model)
    bench = Bench(model, hw, bus.clock)
    assert pins["power"].high is True
    bench.stand()
    assert pins["power"].high is False
    bench.run(2.3, Intent(forward=1.0, pan=0.4))
    c = bench.c
    assert c.telemetry()["battery"]["servo"] == pytest.approx(7.88, abs=0.01)
    assert any(not f.down for f in c.gait.feet), "caught mid-step"

    expected = dict(model.head_servos(c.pan, c.tilt))
    for leg, foot in zip(model.legs, c.gait.feet):
        expected.update(model.leg_servos(leg, (foot.x, foot.y, foot.lift - c.height))[0])
    assert len(expected) == 20
    for channel, angle in expected.items():
        chip = bus.chips[model.hardware["pca9685"][channel // 16]]
        assert chip.pulse_us(channel % 16) == pytest.approx(500 + 2000 * angle / 180, abs=2.45), channel
    unused = [(a, ch) for a in (0x40, 0x41) for ch in range(16)
              if bus.chips[a].pulse_us(ch) is not None]
    assert len(unused) == 20, "and the twelve spare channels stay silent"

    bench.c.command("stop")
    bench.run(DT)
    assert pins["power"].high is True
    assert all(bus.chips[a].pulse_us(ch) is None for a in (0x40, 0x41) for ch in range(16))


def test_a_board_reset_mid_walk_stops_the_robot_and_says_why(model):
    hw, bus, pins = pi_rig(model)
    controller = Controller(model, hw)
    controller.command("stand")
    loop = Loop(controller, clock=bus.clock)

    def drive(elapsed):
        controller.submit("test", Intent(forward=1.0), loop.now)
        if 4.0 <= elapsed < 4.0 + DT:
            bus.chips[0x40].power_on()

    loop.run(4.0 - DT, drive)
    assert controller.mode == "active" and pins["power"].high is False
    loop.run(1.5, lambda elapsed: drive(elapsed + 4.0 - DT))
    assert controller.mode == "off" and pins["power"].high is True
    assert "0x40" in controller.fault and "reset itself" in controller.fault
    assert controller.telemetry()["fault"] == controller.fault

    controller.command("stand")                 # the driver presses Stand again
    loop.run(3.0)
    assert controller.mode == "active" and controller.fault is None and pins["power"].high is False


def test_a_dead_bus_mid_walk_cuts_the_servo_supply(model):
    hw, bus, pins = pi_rig(model)
    controller = Controller(model, hw)
    controller.command("stand")
    loop = Loop(controller, clock=bus.clock)
    loop.run(3.0)
    assert controller.mode == "active"
    bus.dead = {0x40, 0x41, 0x48}               # the board stops answering, with the robot standing still
    loop.run(0.2)
    assert controller.mode == "active" and hw.bad_writes > 0, "noticed within 0.1 s, then given a quarter of a second"
    loop.run(0.3)
    assert controller.mode == "off" and "OSError" in controller.fault
    assert pins["power"].high is True, "the one thing still within reach"
    loop.run(2.5)
    assert controller.telemetry()["battery"] is None


def test_a_battery_reader_that_dies_alone_sits_the_robot_down(model):
    """The servo boards still answer, so nothing else notices: the real driver only says "unknown"."""
    hw, bus, pins = pi_rig(model)
    bench = Bench(model, hw, bus.clock)
    bench.stand()
    bench.run(1.0, Intent(forward=1.0))
    bus.dead = {0x48}
    bench.until(lambda: "battery_unread" in bench.events(), limit_s=5, intent=Intent(forward=1.0))
    assert pins["buzzer"].high is True and bench.c.mode == "active"
    bench.until(lambda: bench.c.mode == "off", limit_s=20, intent=Intent(forward=1.0))
    assert bench.events()[-2:] == ["battery_lost", "sat"] and bench.c.fault is None, "it sat down, it did not drop"
    assert pins["power"].high is True
    bus.dead = set()
    bench.run(1.0)
    bench.stand()


@pytest.mark.parametrize("counts, servo, pi_set", [
    ((2, 68), "0.1 V  (absent)", "4.0 V  (absent)"),            # no cells, USB power: this robot, 22 December 2026
    ((72, 72), "4.2 V  (flat)", "4.2 V  (absent)")])            # each pair by its own limit
def test_check_grades_each_pair_of_cells(model, monkeypatch, capsys, counts, servo, pi_set):
    bus = FakeBus()
    bus.chips[0x48].counts = {model.battery["servo_adc_channel"]: counts[0], model.battery["pi_adc_channel"]: counts[1]}
    there = cli.Path.exists
    monkeypatch.setattr(cli.Path, "exists", lambda self: str(self).startswith("/dev/i2c-") or there(self))
    monkeypatch.setattr(pi, "LinuxI2C", lambda number: bus)
    monkeypatch.setattr(pi, "probe", lambda model: {"battery reader 0x48": True})
    assert cli.main(["check"]) == 0
    out = capsys.readouterr().out
    assert f"servo cells  {servo}" in out and f"Pi cells     {pi_set}" in out
    assert bus.closed


def test_a_servo_pair_that_reads_nothing_on_a_live_reader_sits_the_robot_down(model):
    """The reader still answers, with next to nothing for the servo pair: a wire off, or the holder unplugged."""
    hw, bus, pins = pi_rig(model)
    bench = Bench(model, hw, bus.clock)
    bench.stand()
    bench.run(1.0, Intent(forward=1.0))
    bus.chips[0x48].counts[model.battery["servo_adc_channel"]] = 2
    bench.until(lambda: "battery_unread" in bench.events(), limit_s=5, intent=Intent(forward=1.0))
    assert pins["buzzer"].high is True and bench.c.mode == "active"
    bench.until(lambda: bench.c.mode == "off", limit_s=20, intent=Intent(forward=1.0))
    assert bench.events()[-2:] == ["battery_lost", "sat"] and pins["power"].high is True


def test_a_pi_on_usb_power_with_no_cells_raises_no_alarm(model):
    """The counts behind the readings of the real board: 2 and 68, through the real driver."""
    hw, bus, pins = pi_rig(model)
    bus.chips[0x48].counts = {model.battery["servo_adc_channel"]: 2, model.battery["pi_adc_channel"]: 68}
    bench = Bench(model, hw, bus.clock)
    buzzed = False
    for _ in range(round(16 / DT)):
        bench.run(DT)
        buzzed = buzzed or pins["buzzer"].high
    battery = bench.c.telemetry()["battery"]
    assert (battery["servo"], battery["pi"]) == (0.12, 4.0), "what `check` showed on the robot"
    assert (battery["servo_state"], battery["pi_state"]) == ("absent", "absent")
    assert not buzzed and bench.events() == []
    bench.c.command("stand")
    bench.run(0.5)
    assert bench.c.mode == "off" and bench.events() == ["servo_power_off"], "and it still won't stand without cells"


def test_one_lost_message_while_standing_still_is_put_right_on_the_next_update(rig):
    hw, bus, pins = rig
    hw.set_servo_power(True)
    updates(hw, bus, {15: 90, 16: 45}, 0.5)
    bus.fail = 1                                # the next check of the boards hits a glitch
    for _ in range(10):
        if not hw.bad_writes:
            updates(hw, bus, {15: 90, 16: 45}, DT)
    assert hw.bad_writes == 1
    sent = len(bus.writes)
    hw.write_servos({15: 90, 16: 45})           # nothing changed, but both boards get everything again
    assert {address for address, data in bus.writes[sent:] if len(data) == 1 + 16 * 4} == {0x40, 0x41}
    sent = len(bus.writes)
    hw.write_servos({15: 90, 16: 45})           # and after that it is quiet again
    assert len(bus.writes) == sent


def test_battery_is_read_as_servo_set_then_pi_set(rig, model):
    hw, bus, pins = rig
    bus.chips[0x48].counts = {model.battery["servo_adc_channel"]: 126, model.battery["pi_adc_channel"]: 139}
    servo, pi = hw.read_battery()
    assert servo == pytest.approx(7.41, abs=0.01) and pi == pytest.approx(8.18, abs=0.01)
    bus.fail = 5
    assert hw.read_battery() is None, "an unreadable battery is reported as unknown, not as an error"


def test_servos_report_nothing_yet(rig):
    assert rig[0].read_feedback() is None


def test_buzzer_and_close(rig):
    hw, bus, pins = rig
    hw.buzzer(True)
    assert pins["buzzer"].high is True
    hw.set_servo_power(True)
    hw.write_servos({15: 90})
    hw.close()
    assert pins["buzzer"].high is False and pins["power"].high is True
    assert bus.chips[0x41].pulse_us(15) is None
    assert pins["power"].closed and pins["buzzer"].closed and bus.closed
