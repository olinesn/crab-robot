"""`python3 -m crab ...`: the bench commands with --sim, and one run of the whole program.

Everything here runs without a robot. The last test starts the real program as its own
process and drives it over the network, so it is the one test that takes real seconds.
"""
import asyncio
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
from pathlib import Path

import aiohttp
import pytest

from crab import __main__ as cli
from crab import watchdog
from crab.model import CODE_DIR, RobotModel, save_calibration
from helpers import read_head

DATA = json.loads((Path(__file__).parent / "data" / "stock_servo_angles.json").read_text())


def run(capsys, *argv):
    code = cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


# ---------------------------------------------------------------- bench commands

def test_pose_assembly_lists_the_angle_for_every_servo(capsys, model):
    code, out, err = run(capsys, "pose", "assembly", "--sim")
    assert code == 0 and err == ""
    lines = [line.split() for line in out.splitlines() if "channel" in line]
    told = {int(parts[2]): float(parts[5]) for parts in lines}
    assert told == {channel: pytest.approx(angle) for channel, angle in model.assembly_servos().items()}
    assert len(told) == 20
    assert "RF.tibia" in out and "head.pan" in out


def test_pose_stand_and_calibration_print_what_would_be_sent(capsys, model):
    code, out, _ = run(capsys, "--sim", "pose", "stand")
    assert code == 0 and f"{model.stance['height_mm']} mm" in out
    leg = model.legs[0]
    expected, _ = model.leg_servos(leg, (*model.rest_xy(leg), -model.stance["height_mm"]))
    for joint in leg.joints:
        assert f"{joint.name:<10} channel {joint.channel:>2}   servo angle {expected[joint.channel]:6.1f}" in out

    code, out, _ = run(capsys, "pose", "calibration", "--sim")
    assert code == 0 and "calibration sheet" in out and "Warning" not in out


def test_joint_moves_one_joint_and_names_its_limits(capsys):
    code, out, _ = run(capsys, "joint", "RF.femur", "20", "--sim")
    assert code == 0 and "servo angle  110.0" in out
    assert out.count("channel") == 1, "every other servo stays limp"

    code, out, _ = run(capsys, "joint", "lf.tibia", "-20", "--sim")           # any letter case
    assert code == 0 and "Limited: this joint's range is 0 to 170 degrees" in out


def test_mistakes_get_a_plain_message_not_a_traceback(capsys):
    code, out, err = run(capsys, "joint", "nope", "3", "--sim")
    assert code == 2 and "RF.coxa" in err and "head.tilt" in err
    for not_an_angle in ("lots", "nan", "inf"):
        code, out, err = run(capsys, "joint", "RF.femur", not_an_angle, "--sim")
        assert code == 2 and f"'{not_an_angle}' is not an angle" in err and "joint RF.femur 20" in err
        assert out == "", "and nothing is sent to a servo"
    code, out, err = run(capsys, "pose", "--sim")
    assert code == 2 and "assembly, calibration, stand" in err
    code, out, err = run(capsys, "pose", "handstand", "--sim")
    assert code == 2
    code, out, err = run(capsys, "check", "--sim", "--config", "no-such-robot.toml")
    assert code == 2 and "no-such-robot.toml" in err
    with pytest.raises(SystemExit):
        cli.main(["dance"])
    capsys.readouterr()


def test_check_and_release_say_there_is_nothing_to_do_without_a_robot(capsys, model):
    code, out, _ = run(capsys, "check", "--sim")
    assert code == 0 and model.name in out
    code, out, _ = run(capsys, "release", "--sim")
    assert code == 0


def test_a_broken_robot_file_is_explained(capsys, tmp_path):
    from crab.model import DEFAULT_CONFIG
    bad = tmp_path / "bad.toml"
    bad.write_text(DEFAULT_CONFIG.read_text().replace("coxa = 12, femur = 11", "coxa = 15, femur = 11"))
    code, out, err = run(capsys, "pose", "stand", "--sim", "--config", str(bad))
    assert code == 2 and "used twice" in err


# ---------------------------------------------------------------- taking over the kit's calibration

def test_import_calibration_reads_the_kits_file_and_the_robot_then_uses_it(capsys, tmp_path, monkeypatch):
    points = tmp_path / "point.txt"
    points.write_text("".join("\t".join(str(v) for v in p) + "\n" for p in DATA["calibration_points"]))
    ours = tmp_path / "calibration.json"
    monkeypatch.setattr(cli, "CALIBRATION", ours)
    ours.write_text('{"offsets_deg": {"not.a.joint": 1}}')        # an old, broken file must not block a new import

    code, out, err = run(capsys, "import-calibration", str(points))
    assert code == 0 and err == "" and "RF.coxa" in out and "pose calibration" in out

    calibrated = RobotModel.load(local=None, calibration=ours)
    assert json.loads(ours.read_text())["source"] == str(points)
    for case in DATA["calibrated"]:                                # what the stock server would send
        leg = calibrated.legs[case["leg"] - 1]
        servos, fits = calibrated.leg_servos(leg, leg.to_body(case["foot"]))
        assert fits
        for channel, expected in zip(case["channels"], case["servo_deg"]):
            assert servos[channel] == pytest.approx(expected, abs=2e-3)

    code, out, _ = run(capsys, "pose", "calibration", "--sim")     # and the bench command now uses it
    assert code == 0
    leg = calibrated.legs[0]
    expected, _ = calibrated.leg_servos(leg, leg.to_body((140.0, 0.0, 0.0)))
    assert f"servo angle {expected[leg.joints[1].channel]:6.1f}" in out


def test_import_calibration_refuses_a_file_that_is_not_one(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "CALIBRATION", tmp_path / "calibration.json")
    wrong = tmp_path / "point.txt"
    wrong.write_text("140 0 0\n140 0 0\n")
    code, out, err = run(capsys, "import-calibration", str(wrong))
    assert code == 2 and "6 lines" in err
    assert not (tmp_path / "calibration.json").exists()
    code, out, err = run(capsys, "import-calibration")
    assert code == 2 and "point.txt" in err
    code, out, err = run(capsys, "import-calibration", str(tmp_path / "missing.txt"))
    assert code == 2


# ---------------------------------------------------------------- the app's PIN

def pin_in(local):
    """The PIN the program itself will read from this robot's own settings file."""
    return RobotModel.load(local=local, calibration=None).cfg["server"]["pin"]


def test_pin_gives_a_robot_without_one_a_pin_and_then_keeps_it(capsys, tmp_path, monkeypatch):
    local = tmp_path / "local.toml"
    monkeypatch.setattr(cli, "LOCAL_CONFIG", local)
    code, out, err = run(capsys, "pin")
    assert code == 0 and err == ""
    pin = pin_in(local)
    assert re.fullmatch(r"[0-9]{6}", pin) and pin in out, "six digits, and shown to whoever ran setup"

    code, again, _ = run(capsys, "pin")                 # asking again shows the same PIN and changes nothing
    assert code == 0 and pin in again and pin_in(local) == pin

    local.unlink()
    run(capsys, "pin")
    assert pin_in(local) != pin, "every robot gets its own PIN (one chance in a million of the same)"


@pytest.mark.parametrize("before", [
    '[stance]\nrest_height_mm = 28\n',                                    # no [server] table yet
    '[stance]\nrest_height_mm = 28',                                      # ... and no line end after the last line
    '[server]   # the web app\nport = 8081\n\n[stance]\nrest_height_mm = 28\n',      # [server] without a PIN
])
def test_pin_leaves_the_robots_other_settings_as_they_are(capsys, tmp_path, monkeypatch, before):
    local = tmp_path / "local.toml"
    local.write_text(before)
    monkeypatch.setattr(cli, "LOCAL_CONFIG", local)
    code, out, err = run(capsys, "pin")
    assert code == 0 and err == ""
    cfg = RobotModel.load(local=local, calibration=None).cfg
    assert re.fullmatch(r"[0-9]{6}", cfg["server"]["pin"]) and cfg["server"]["pin"] in out
    assert cfg["stance"]["rest_height_mm"] == 28
    assert cfg["server"]["port"] == (8081 if "8081" in before else 8080)
    assert local.read_text().startswith(before.split("\n")[0]), "what was there is still there, in place"


def test_pin_respects_an_owner_who_chose_to_have_none(capsys, tmp_path, monkeypatch):
    local = tmp_path / "local.toml"
    local.write_text('[server]\npin = ""\n')
    monkeypatch.setattr(cli, "LOCAL_CONFIG", local)
    code, out, err = run(capsys, "pin")
    assert code == 0 and "open" in out, "it says the app is open rather than overruling the owner"
    assert local.read_text() == '[server]\npin = ""\n'


def test_pin_does_not_touch_a_settings_file_it_cannot_safely_edit(capsys, tmp_path, monkeypatch):
    local = tmp_path / "local.toml"
    odd = 'server = { port = 8081 }\n'            # valid, but not a table this command knows how to add a line to
    local.write_text(odd)
    monkeypatch.setattr(cli, "LOCAL_CONFIG", local)
    code, out, err = run(capsys, "pin")
    assert code == 1 and "pin = " in err, "it names the line to add by hand"
    assert local.read_text() == odd


def test_the_robot_started_with_this_settings_file_asks_for_that_pin(capsys, tmp_path, monkeypatch):
    local = tmp_path / "local.toml"
    monkeypatch.setattr(cli, "LOCAL_CONFIG", local)
    run(capsys, "pin")
    seen = {}

    def fake_run(a, model):
        seen["pin"] = model.cfg["server"]["pin"]
        return 0

    monkeypatch.setattr(cli, "run", fake_run)
    assert cli.main(["--sim"]) == 0
    assert seen["pin"] == pin_in(local) != ""


# ---------------------------------------------------------------- where the app is

def test_urls_name_the_address_to_type_into_the_phone(monkeypatch):
    assert cli._urls("192.168.1.20", 8080, None) == ["http://192.168.1.20:8080"]
    assert cli._urls("192.168.1.20", 80, None) == ["http://192.168.1.20"]
    assert cli._urls("crab.local", 443, object()) == ["https://crab.local"]
    monkeypatch.setattr(cli.socket, "gethostname", lambda: "crab.lan")
    urls = cli._urls(None, 8080, None)
    assert urls[0] == "http://crab.local:8080"
    assert all(url.startswith("http://") and url.endswith(":8080") for url in urls)


# ---------------------------------------------------------------- systemd's watchdog

def test_no_watchdog_when_not_started_by_systemd():
    assert watchdog.notifier({}) is None
    assert watchdog.notifier({"NOTIFY_SOCKET": ""}) is None


def test_watchdog_messages_reach_systemds_socket(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                 # a short relative path: socket paths have a length limit
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    listener.bind("notify.sock")
    listener.settimeout(5)
    try:
        notify = watchdog.notifier({"NOTIFY_SOCKET": "notify.sock"})
        notify("WATCHDOG=1")
        assert listener.recv(64) == b"WATCHDOG=1"
    finally:
        listener.close()
    notify("WATCHDOG=1")                        # systemd gone: no error, nothing to do


def test_watchdog_understands_abstract_socket_names(monkeypatch):
    sent = []

    class Recorder:
        def __init__(self, *kind):
            pass

        def sendto(self, data, address):
            sent.append((data, address))

    monkeypatch.setattr(watchdog.socket, "socket", Recorder)
    watchdog.notifier({"NOTIFY_SOCKET": "@/org/freedesktop/systemd1/notify"})("WATCHDOG=1")
    assert sent == [(b"WATCHDOG=1", "\0/org/freedesktop/systemd1/notify")]


# ---------------------------------------------------------------- the whole program

def installed(folder):
    """The program in a folder of its own, as it is on the robot's Pi. It reads local.toml and
    calibration.json from there, never this computer's (or this robot's) own."""
    for part in ("crab", "config", "web"):
        shutil.copytree(CODE_DIR / part, folder / part, ignore=shutil.ignore_patterns("__pycache__"))
    return folder


def test_the_program_uses_the_settings_and_the_calibration_next_to_it(tmp_path):
    here = installed(tmp_path / "crab-robot")
    (here / "local.toml").write_text('[server]\npin = "271828"\n\n[stance]\nheight_mm = 60\n')
    save_calibration({"RF.femur": 4.0}, here / "calibration.json")

    def crab(*words):
        done = subprocess.run([sys.executable, "-m", "crab", *words], cwd=here, capture_output=True, text=True,
                              timeout=60)
        assert done.returncode == 0, done.stderr
        return done.stdout

    assert "The app's PIN is 271828" in crab("pin")
    stand = crab("pose", "stand", "--sim")
    assert "hips 60 mm above" in stand
    mine = RobotModel.load(local=here / "local.toml", calibration=here / "calibration.json")
    leg = mine.legs[0]
    expected, _ = mine.leg_servos(leg, (*mine.rest_xy(leg), -60.0))
    assert f"RF.femur   channel {leg.joints[1].channel}   servo angle {expected[leg.joints[1].channel]:6.1f}" in stand

    points = tmp_path / "point.txt"
    points.write_text("".join("\t".join(str(v) for v in p) + "\n" for p in DATA["calibration_points"]))
    crab("import-calibration", str(points))
    assert json.loads((here / "calibration.json").read_text())["source"] == str(points)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def drive(base):
    """What a phone does: load the app, stand the robot up, walk it, watch the camera."""
    seen = {}
    async with aiohttp.ClientSession() as session:
        for _ in range(200):                                  # wait for the program to come up
            try:
                async with session.get(f"{base}/api/info") as reply:
                    seen["info"] = await reply.json()
                    break
            except aiohttp.ClientError:
                await asyncio.sleep(0.1)
        async with session.get(f"{base}/") as page:
            seen["page"] = await page.text()

        async with session.ws_connect(f"{base}/ws") as ws:
            hello = await ws.receive_json(timeout=10)
            seen["you"] = hello["you"]
            await ws.send_json({"t": "cmd", "name": "stand"})
            state = {}
            for _ in range(200):                              # up to 20 s; it takes about 2.3
                state = await ws.receive_json(timeout=10)
                if state.get("mode") == "active":
                    break
            seen["stood"] = state.get("mode")

            fastest, driver = 0.0, None
            for _ in range(15):                               # push the stick forward for 1.5 s
                await ws.send_json({"t": "intent", "forward": 1, "left": 0, "turn": 0, "pan": 0.5, "tilt": 0})
                state = await ws.receive_json(timeout=10)
                if state.get("t") == "state":
                    fastest = max(fastest, state["walk"][0])
                    driver = state["driver"] or driver
            seen.update(fastest=fastest, driver=driver, head=state["head"][0], top=state["top"][0],
                        camera=state["camera"])

            async with session.get(f"{base}/video.mjpg") as video:
                head = await asyncio.wait_for(read_head(video.content), 10)
                seen["picture"] = await asyncio.wait_for(video.content.readexactly(2), 10)
                seen["part"] = head
    return seen


def test_the_whole_program_stands_walks_streams_and_sits_down_when_told_to_stop(tmp_path):
    port = free_port()
    env = {k: v for k, v in os.environ.items() if k != "NOTIFY_SOCKET"}
    program = subprocess.Popen(
        [sys.executable, "-m", "crab", "--sim", "--no-pad", "--host", "127.0.0.1", "--port", str(port)],
        cwd=installed(tmp_path / "crab-robot"), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        seen = asyncio.run(asyncio.wait_for(drive(f"http://127.0.0.1:{port}"), 60))
        program.send_signal(signal.SIGTERM)                   # what systemd sends to stop the service
        out, log = program.communicate(timeout=30)
    finally:
        if program.poll() is None:
            program.kill()
            program.communicate()

    assert seen["info"]["pin"] is False and "app.js" in seen["page"]
    assert seen["stood"] == "active" and seen["driver"] == seen["you"]
    assert seen["fastest"] > 0.8 * seen["top"], "it got up to walking speed"
    assert seen["head"] > 10, "and the head turned"
    assert seen["camera"] == "ok" and seen["picture"] == b"\xff\xd8", "the video is JPEG pictures"
    assert program.returncode == 0, log
    assert f"http://127.0.0.1:{port}" in log, "it says where the app is"
    for event in ("stood", "sat"):
        assert f"event: {event}" in log, f"{event}: told to stop, it sits down before letting go\n{log}"
    assert "Traceback" not in log, log
