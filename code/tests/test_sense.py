"""The sensors from the command line (`sense`, `check`, the --sim flags) and on the real board driver, with
stand-ins for the sensors: test_sensors.py has the container itself. Nothing here moves or waits."""
import json
import os
import signal

import pytest

from crab import __main__ as cli
from crab.camera import PiCamera, SimCamera
from crab.hardware import SimHardware, pi, sensors
from crab.hardware.pi import NO_SIGNAL, PiHardware
from crab.hardware.sensors import Sensors
from crab.intent import Intent
from helpers import DT, Bench, Clock
from test_hardware_pi import FakeBus, fake_pins
from test_sensors import Driver, echo, no_answer, pull


def run(capsys, *argv):
    code = cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.fixture
def clock(monkeypatch):
    """The commands' own clock: a sleep moves it, nothing waits."""
    clock = Clock()
    monkeypatch.setattr(cli._sense_until_told, "__defaults__", (clock, clock.sleep))
    monkeypatch.setattr(cli, "_typed", lambda: None)
    return clock


@pytest.fixture
def board(monkeypatch, tmp_path, clock):
    """A Pi whose two sensors are these stand-ins, switched on in local.toml. -> the drivers and the bus."""
    class Board:
        bus = FakeBus()
        imu, range = Driver(clock, pull(3, -2)), Driver(clock, echo(43.0))
    (tmp_path / "local.toml").write_text("[sensors.imu]\nenabled = true\n[sensors.range]\nenabled = true\n")
    monkeypatch.setattr(cli, "LOCAL_CONFIG", tmp_path / "local.toml")
    monkeypatch.setattr(pi, "LinuxI2C", lambda number: Board.bus)
    monkeypatch.setattr(sensors, "SLOTS", {"imu": Board.imu, "range": Board.range})
    return Board


# ---------------------------------------------------------------- the flags that go with --sim

@pytest.mark.parametrize("flags", [["--sim-tilt", "3,-2"], ["--sim-range", "43"], ["--real-sensors"], ["--real-camera"]])
@pytest.mark.parametrize("command", ["run", "sense", "check", "release"])
def test_a_flag_for_the_pretend_body_never_starts_the_real_one(monkeypatch, capsys, flags, command):
    """The bench runs these with --sim, on a Pi whose servo pins must stay untouched. A forgotten --sim must
    not start the robot itself."""
    monkeypatch.setattr(cli, "_real_body", lambda model: pytest.fail("it started the real body"))
    code, out, err = run(capsys, command, *flags)
    assert code == 2 and f"{flags[0]} only goes with --sim" in err and "Nothing was started" in err


def test_pretend_and_real_sensors_do_not_mix(capsys):
    code, out, err = run(capsys, "--sim", "--real-sensors", "--sim-range", "43")
    assert code == 2 and "--sim-range" in err


@pytest.mark.parametrize("flags", [["--sim-tilt", "3"], ["--sim-tilt", "3,x"], ["--sim-tilt", "nan,1"], ["--sim-tilt", "1,2,3"],
                                   ["--sim-range", "far"], ["--sim-range", "-4"], ["--sim-range", "inf"]])
def test_a_pretend_reading_that_is_none_is_explained(capsys, flags):
    with pytest.raises(SystemExit):
        cli.main(["--sim", *flags])
    assert flags[1] in capsys.readouterr().err


def started(monkeypatch, *argv):
    """Start the whole program with these arguments, without its web server. -> the body and the camera it had."""
    seen = {}

    async def no_server(server, *_):
        seen.update(hw=server.controller.hw, camera=server.camera)
    monkeypatch.setattr(cli, "_serve", no_server)
    assert cli.main([*argv, "--no-pad"]) == 0
    return seen["hw"], seen["camera"]


def test_the_pretend_readings_reach_the_pretend_body(monkeypatch):
    hw, camera = started(monkeypatch, "--sim", "--sim-tilt", "3,-2", "--sim-range", "43", "--no-camera")
    assert isinstance(hw, SimHardware) and hw.tilt == (3.0, -2.0) and hw.range_cm == 43.0 and hw.sensors is None
    hw, camera = started(monkeypatch, "--sim", "--sim-tilt=-3,2", "--no-camera")
    assert hw.tilt == (-3.0, 2.0) and hw.range_cm is None
    hw, camera = started(monkeypatch, "--sim", "--no-camera")
    assert hw.read_feedback() is None


def test_a_pretend_body_can_read_the_boards_own_sensors(monkeypatch, board):
    hw, camera = started(monkeypatch, "--sim", "--real-sensors", "--no-camera")
    assert isinstance(hw, SimHardware) and hw.sensors.on == ["imu", "range"]
    assert board.imu.bus is board.bus and board.imu.tries, "read by the control loop while it ran"
    assert board.bus.writes == [], "and no servo board heard a thing"
    assert board.imu.closed == board.range.closed == 1


def test_real_sensors_that_are_switched_off_stay_off(monkeypatch, caplog):
    hw, camera = started(monkeypatch, "--sim", "--real-sensors", "--no-camera")
    assert hw.read_feedback() is None
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **_: None)
    with caplog.at_level("INFO"):
        started(monkeypatch, "--sim", "--real-sensors", "--no-camera")
    assert any("switched off" in r.getMessage() for r in caplog.records), "it says why the screen shows no line"


def test_a_pretend_body_can_have_the_real_camera(monkeypatch):
    assert isinstance(started(monkeypatch, "--sim", "--real-camera")[1], PiCamera)
    pytest.importorskip("PIL")
    assert isinstance(started(monkeypatch, "--sim")[1], SimCamera)


# ---------------------------------------------------------------- sense

def test_sense_shows_each_sensor_twice_a_second_and_reads_it_as_often_as_the_loop_does(capsys, board):
    code, out, err = run(capsys, "sense", "--seconds", "2")
    assert code == 0 and err == ""
    rows = [line for line in out.splitlines() if " s   " in line]
    assert [row.split()[0] for row in rows] == ["0.0", "0.0", "0.5", "0.5", "1.0", "1.0", "1.5", "1.5"]
    assert "motion sensor" in rows[0] and "ultrasonic sensor" in rows[1] and rows[0].endswith("a reading")
    assert len(board.imu.tries) == len(board.range.tries) == 100
    assert board.imu.closed == 1 and board.bus.closed and board.bus.writes == []


def test_sense_says_what_is_wrong_with_a_sensor(capsys, board):
    board.imu.script = [no_answer()]
    code, out, _ = run(capsys, "sense", "--seconds", "1")
    assert code == 0 and "no reading (OSError" in out and "Remote I/O error" in out


def test_sense_with_everything_switched_off_says_how_to_switch_it_on(capsys, monkeypatch):
    monkeypatch.setattr(pi, "LinuxI2C", lambda number: FakeBus())
    code, out, _ = run(capsys, "sense")
    assert code == 1 and "enabled = true" in out and "local.toml" in out
    code, out, _ = run(capsys, "sense", "--sim")
    assert code == 1 and "--sim-tilt" in out


def test_sense_shows_pretend_readings_too(capsys, clock):
    code, out, _ = run(capsys, "sense", "--sim", "--sim-tilt", "0,0", "--sim-range", "43", "--seconds", "0.1")
    assert code == 0 and "+9.81 m/s2" in out and "43.0 cm" in out
    code, out, _ = run(capsys, "sense", "--sim", "--sim-range", "400", "--seconds", "0.1")
    assert "no echo" in out


def test_a_recording_keeps_every_reading_whole_and_the_notes_beside_them(capsys, board, clock, monkeypatch, tmp_path):
    same = dict(echo(50.0), t=1.0)
    board.range.read = lambda: same                         # a slower sensor: the same reading again and again
    notes = {1000.5: "10 degrees nose down", 1001.0: "20"}
    monkeypatch.setattr(cli, "_typed", lambda: notes.pop(round(clock.now, 2), None))
    file = tmp_path / "run.json"
    code, out, _ = run(capsys, "sense", "--seconds", "2", "--record", str(file))
    assert code == 0 and "100 of the motion sensor, 1 of the ultrasonic sensor; 2 notes" in out
    kept = json.loads(file.read_text())
    assert len(kept["readings"]["imu"]) == 100 and kept["readings"]["range"] == [same]
    assert set(kept["readings"]["imu"][0]) == {"t", "accel", "gyro", "temp_c", "raw"}
    assert [text for _, text in kept["notes"]] == ["10 degrees nose down", "20"]
    assert kept["notes"][0][0] == pytest.approx(kept["readings"]["imu"][25]["t"], abs=0.021), "on the readings' own clock"
    assert kept["settings"]["imu"]["enabled"] is True and kept["settings"]["imu"]["accel_range_g"] == 4


def test_a_reading_that_json_does_not_know_does_not_cost_the_recording(capsys, board, tmp_path):
    board.imu.script = [dict(pull(), raw=b"\x01\x02")]
    code, out, _ = run(capsys, "sense", "--seconds", "1", "--record", str(tmp_path / "run.json"))
    assert code == 0 and len(json.loads((tmp_path / "run.json").read_text())["readings"]["imu"]) == 50


def test_a_recording_never_writes_over_another_and_says_so_before_it_starts(capsys, board, tmp_path):
    file = tmp_path / "run.json"
    file.write_text("the last one")
    code, out, err = run(capsys, "sense", "--seconds", "1", "--record", str(file))
    assert code == 2 and "run.json" in err and file.read_text() == "the last one" and board.imu.tries == []


@pytest.mark.parametrize("sig", cli.ENDINGS, ids=["Ctrl+C", "systemd", "ssh lost"])
def test_a_recording_is_kept_however_the_command_is_ended(capsys, board, monkeypatch, tmp_path, sig):
    monkeypatch.chdir(tmp_path)

    def typed():
        if len(board.imu.tries) == 30:
            os.kill(os.getpid(), sig)
    monkeypatch.setattr(cli, "_typed", typed)
    before = {s: signal.getsignal(s) for s in cli.ENDINGS}
    code, out, _ = run(capsys, "sense", "--record", "--seconds", "5")      # were it not ended: 250 readings
    [file] = tmp_path.glob("sense-*.json")
    assert code == 0 and file.name in out
    assert 28 <= len(json.loads(file.read_text())["readings"]["imu"]) <= 30
    assert board.imu.closed == 1 and {s: signal.getsignal(s) for s in cli.ENDINGS} == before


# ---------------------------------------------------------------- check

def test_check_tries_a_sensor_that_is_switched_on_and_leaves_the_other_alone(capsys, board, monkeypatch, tmp_path):
    (tmp_path / "local.toml").write_text("[sensors.imu]\nenabled = true\n")
    board.range.check = lambda *_: pytest.fail("it is switched off: perhaps its wiring isn't safe yet")
    there = cli.Path.exists
    monkeypatch.setattr(cli.Path, "exists", lambda self: str(self).startswith("/dev/i2c-") or there(self))
    monkeypatch.setattr(pi, "probe", lambda model: {"servo board 0x41": True})
    code, out, _ = run(capsys, "check")
    assert code == 0
    assert "  motion sensor: found\n      at 104\n" in out
    assert "  ultrasonic sensor: switched off, so not tried (enabled = true under [sensors.range]" in out
    assert board.bus.writes == [] and board.imu.tries == [], "it moved nothing, and used only the check"


def test_a_sensor_that_check_cannot_try_does_not_end_the_check():
    class Broken:
        @staticmethod
        def check(settings, bus):
            raise no_answer()
    lines = Sensors({"imu": {"enabled": True}}, slots={"imu": Broken, "range": None}).check()
    assert lines[0].startswith("motion sensor: could not ask (OSError") and "Remote I/O error" in lines[0]
    assert lines[1].startswith("ultrasonic sensor: this version can't read it yet") and len(lines) == 2


# ---------------------------------------------------------------- on the real board driver

def real_body(model, clock, **slots):
    bus, pins = FakeBus(), {}
    bus.chips[0x48].counts = {model.battery["servo_adc_channel"]: 134, model.battery["pi_adc_channel"]: 136}
    hw = PiHardware(model, bus=bus, pins=fake_pins(pins), sleep=lambda s: None, clock=clock)
    hw.sensors = Sensors({name: {"enabled": True} for name in slots}, bus, clock, slots)
    return hw, bus, pins


def test_the_real_driver_reads_no_sensor_in_an_update_that_lost_a_servo_message(model):
    clock = Clock()
    driver = Driver(clock, pull())
    hw, bus, pins = real_body(model, clock, imu=driver)
    bench = Bench(model, hw, clock)
    bench.stand()
    bench.run(1.0, Intent(forward=1.0))
    tries, updates = len(driver.tries), 0
    bus.fail = 1
    while bus.fail:
        updates += 1
        tries = len(driver.tries)
        bench.run(DT, Intent(forward=1.0))
    assert hw.bad_writes == 1 and len(driver.tries) == tries and updates < 5
    bench.run(DT, Intent(forward=1.0))
    assert len(driver.tries) == tries + 1 and bench.c.mode == "active"


def test_the_real_driver_has_its_own_sensors_and_puts_them_away_without_a_word_on_the_bus(model):
    hw, bus, pins = real_body(model, Clock())
    assert PiHardware(model, bus=bus, pins=fake_pins({}), sleep=lambda s: None).sensors.on == [], "switched off as shipped"
    driver = Driver(Clock(), pull())
    hw, bus, pins = real_body(model, Clock(), imu=driver)
    assert hw.read_feedback()["imu"] and driver.bus is bus
    order = []
    driver.close = lambda: order.append(("sensor", pins["power"].high, bus.closed))
    hw.close()
    assert order == [("sensor", True, False)], "after servo power is off, before the bus goes"
    assert bus.writes[-1][1][1:5] == NO_SIGNAL


def test_a_sensor_that_will_not_close_does_not_keep_the_servos_powered(model):
    driver = Driver(Clock(), pull())
    hw, bus, pins = real_body(model, Clock(), imu=driver)
    hw.read_feedback()
    hw.set_servo_power(True)
    driver.close = lambda: 1 / 0
    hw.close()
    assert pins["power"].high and pins["power"].closed and bus.closed
