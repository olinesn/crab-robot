"""bench/ranger_bench.py, the ultrasonic sensor's bench checks: on the driver tests' stand-in, because a
mistake in it would let an unsafe sensor be plugged in, or spoil a recording that takes a person to make."""
import importlib.util
import json
import logging
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from crab.hardware.ranger import Ranger
from crab.model import DEFAULT_CONFIG
from test_ranger import HANGS, UNPLUGGED, Sonar, Ticking, different, updates
from test_sensors import timed

SCRIPT = Path(__file__).resolve().parents[1] / "bench" / "ranger_bench.py"
spec = importlib.util.spec_from_file_location("ranger_bench", SCRIPT)
ranger_bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ranger_bench)


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    """~/crab-sensors on a Pi whose robot program is stopped, with S2 off. Nothing is written elsewhere."""
    here = tmp_path / "crab-sensors"
    here.mkdir()
    monkeypatch.setattr(ranger_bench, "HERE", here)
    monkeypatch.setattr(ranger_bench, "LOCAL", here / "local.toml")
    monkeypatch.setattr(ranger_bench, "METER", tmp_path / "ranger-meter.json")
    monkeypatch.setattr(ranger_bench, "RECORDING", here / "ranger_on_a_pi.json")
    monkeypatch.setattr(ranger_bench.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=3))
    monkeypatch.setattr("builtins.input", lambda question: "yes")
    return here


# ---------------------------------------------------------------- nothing before it is safe

@pytest.mark.parametrize("r1, r2, safe", [
    (1000, 1800, True), (1000, 1900, True), (100, 100, True),
    (1000, 2200, False),            # 3.4 V
    (10000, 1000000, False),        # nothing to ground but the chip itself
    (0.3, 100000, False), (0.3, 0.3, False),        # a plain wire
    (5e6, 1e6, False),              # a chip in between, unpowered: with power it can put out 5 V
    (float("inf"), 1800, False),    # no connection found
    (0, 0, False), (1000, 0, False), (float("nan"), 1800, False)])
def test_only_a_divider_that_keeps_the_pin_under_3v3_is_safe(r1, r2, safe):
    assert ranger_bench.main(["meter", str(r1), str(r2)]) == (0 if safe else 1)
    assert (ranger_bench.ready() is None) is safe, "and the other commands go by it"


def test_the_stored_readings_are_judged_again_and_no_stored_verdict_is_believed():
    """The limits have changed once, so a file from an older script may call safe what isn't."""
    ranger_bench.METER.write_text('{"r1_ohm": 5e6, "r2_ohm": 1e6, "safe": true}')
    assert "multimeter" in ranger_bench.ready()
    ranger_bench.METER.write_text('{"r1_ohm": 1000, "r2_ohm": 1800, "safe": false}')
    assert ranger_bench.ready() is None


@pytest.mark.parametrize("words", [["hands-off"], ["distance", "50"], ["poorly", "118"], ["open"]])
@pytest.mark.parametrize("trouble", ["no meter", "robot's folder", "running", "S2 on"])
def test_no_ping_until_everything_is_as_it_should_be(words, trouble, monkeypatch, folder, capsys):
    for doing in ("hands_off", "report"):
        monkeypatch.setattr(ranger_bench, doing, lambda *a: pytest.fail("it went on"))
    if trouble != "no meter":
        ranger_bench.main(["meter", "1000", "1800"])
    if trouble == "robot's folder":
        monkeypatch.setattr(ranger_bench, "HERE", folder.parent / "crab-robot")
    if trouble == "running":
        monkeypatch.setattr(ranger_bench.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    if trouble == "S2 on":
        monkeypatch.setattr("builtins.input", lambda question: "")
    assert ranger_bench.main(words) == 1 and "Nothing was done" in capsys.readouterr().out


# ---------------------------------------------------------------- the recording

def record(kind, true_cm, *ahead, wanted=100):
    clock = Ticking()
    sonar = Sonar(clock, *ahead)
    ranger_bench.report(kind, true_cm, wanted, clock=clock, sleep=clock.sleep, pins=sonar)
    assert sonar.closed == 1 and not sonar.trigger_is_up
    return json.loads(ranger_bench.RECORDING.read_text())


class Replay:
    """The two pins, giving back a recording's edges: one reading's after each ping."""

    def __init__(self, clock, readings):
        self.clock, self.left, self.waiting = clock, [r["raw"] for r in readings], []

    def __call__(self, trigger, echo):
        return self

    def trigger(self, up):
        if up and self.left:
            ping, rise, fall = self.left.pop(0)
            now = round(self.clock.now * 1e9)
            self.waiting = [(True, now + rise - ping), (False, now + fall - ping)]

    def echo_is_high(self):
        past = [up for up, at in self.waiting if at <= self.clock.now * 1e9]
        return bool(past) and past[-1]

    def edges(self):
        now = [e for e in self.waiting if e[1] <= self.clock.now * 1e9]
        self.waiting = self.waiting[len(now):]
        return now

    def close(self):
        pass


def test_a_recording_put_through_the_driver_again_gives_the_same_readings():
    record("distance", 50.0, 50.0, 50.4, 49.7)
    data = record("open", None, 1100.0, 200.0, 640.0)
    assert [(r["kind"], r["true_cm"], r["pings"], len(r["readings"])) for r in data["runs"]] == [
        ("distance", 50.0, 100, 100), ("open", None, 100, 100)], "each run is added to the ones before"
    assert data["settings"]["enabled"] is True
    for run in data["runs"]:
        clock = Ticking()
        driver = Ranger(data["settings"], None, clock, Replay(clock, run["readings"]))
        again = different(updates(driver, clock, 12.0))
        assert [(r["state"], r["cm"]) for r in again] == [(r["state"], r["cm"]) for r in run["readings"]]
    assert {r["state"] for r in run["readings"]} == {"ok", "no_echo"}


@pytest.mark.parametrize("nothing", [UNPLUGGED, HANGS])
def test_pings_with_no_answer_are_counted_and_the_run_ends(nothing, capsys):
    [run] = record("distance", 50.0, 50.0, 50.0, nothing, wanted=20)["runs"]
    assert len(run["readings"]) == 2 < run["pings"] <= 20
    assert f"{run['pings'] - 2} with no answer at all" in capsys.readouterr().out


@pytest.mark.parametrize("true_cm, found, verdict", [
    (50.0, 51.4, "PASS"), (50.0, 51.6, "FAIL"), (10.0, 10.9, "PASS"), (10.0, 8.9, "FAIL")])
def test_the_tape_decides_by_1_cm_or_3_percent(true_cm, found, verdict, capsys):
    record("distance", true_cm, found)
    assert verdict in capsys.readouterr().out


# ---------------------------------------------------------------- the program it runs

def test_it_knows_the_loop_line_that_the_program_writes(model, caplog):
    _, loop = timed(model)
    with caplog.at_level(logging.INFO):
        loop.run(2.0)
    assert [r.getMessage()[:5] for r in caplog.records if ranger_bench.LOOP_LINE.search(r.getMessage())] == ["loop:"]


def test_the_settings_it_writes_are_read_back_as_they_were_meant():
    robot_file = tomllib.loads(Path(DEFAULT_CONFIG).read_text())
    assert tomllib.loads(ranger_bench.toml(robot_file)) == robot_file


@pytest.mark.parametrize("before", [None, '[server]\npin = "271828"   # mine\n[sensors.range]\nmax_cm = 250\n'])
def test_this_folders_own_settings_are_put_back_however_it_ends(before):
    if before:
        ranger_bench.LOCAL.write_text(before)
    with pytest.raises(KeyboardInterrupt), ranger_bench.settings(enabled=True):
        mine = tomllib.loads(ranger_bench.LOCAL.read_text())
        assert mine["sensors"]["range"]["enabled"] is True and mine["sensors"]["imu"]["enabled"] is False
        assert mine["control"]["time_loop"] is True
        assert before is None or (mine["server"]["pin"], mine["sensors"]["range"]["max_cm"]) == ("271828", 250)
        raise KeyboardInterrupt
    assert (ranger_bench.LOCAL.read_text() if ranger_bench.LOCAL.exists() else None) == before
