"""The phone app (web/*.js) against the robot's own code.

The app is JavaScript and the robot is Python, and they only meet over the WebSocket. These
tests run the real app under Node.js in a stand-in browser (tests/js/fake_page.js) and check
both directions: the screen makes sense of messages the real server sent, and the robot makes
sense of everything the app sends. They are skipped where Node.js isn't installed.
"""
import asyncio
import json
import re
import shutil
import subprocess
import types

import pytest
from aiohttp.test_utils import TestClient, TestServer

from crab import gamepad
from crab import server as server_module
from crab.gamepad import PadMap
from crab.hardware import SimHardware
from crab.intent import Intent
from crab.model import CODE_DIR
from crab.server import COMMANDS, Server
from helpers import DT, Bench, Loop

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node.js is not installed: the phone app's tests need it")

# Where a stick and the triggers are, for the pad tests: x right, y down as pads count, -1..1.
PAD_CASES = [dict(lx=lx, ly=ly, rx=rx, ry=ry, lt=lt, rt=rt) for lx, ly, rx, ry, lt, rt in (
    (0, 0, 0, 0, 0, 0), (0, -1, 0, 0, 0, 0), (0, 1, 0, 0, 0, 0), (1, 0, 0, 0, 0, 0), (-1, 0, 0, 0, 0, 0),
    (0.7, -0.7, 0, 0, 0, 0), (1, -1, 0, 0, 0, 0), (0.1, 0.05, 0, 0, 0, 0), (0.13, 0, 0, 0, 0, 0),
    (0.3, -0.2, 0, 0, 0, 0), (0, 0, 1, 0, 0, 0), (0, 0, -1, 0, 0, 0), (0, 0, 0, -1, 0, 0),
    (0, 0, 0.5, 0.5, 0, 0), (0, 0, 0, 0, 1, 0), (0, 0, 0, 0, 0, 1), (0, 0, 0, 0, 1, 1), (0, 0, 0, 0, 0.5, 0),
    (0, 0, 0, 0, 0.03, 0), (0, 0, 0, 0, 0, 0.06), (0.4, -0.9, -0.6, 0.2, 0.25, 0.75))]

# An Xbox pad's buttons as the browsers' standard layout numbers them and as Linux names them.
SAME_BUTTON = {"A": (0, gamepad.BTN_SOUTH), "B": (1, gamepad.BTN_EAST), "X": (2, gamepad.BTN_NORTH),
               "Y": (3, gamepad.BTN_WEST), "LB": (4, gamepad.BTN_TL), "RB": (5, gamepad.BTN_TR),
               "View": (8, gamepad.BTN_SELECT), "Menu": (9, gamepad.BTN_START),
               "left stick press": (10, gamepad.BTN_THUMBL), "right stick press": (11, gamepad.BTN_THUMBR),
               "Xbox": (16, gamepad.BTN_MODE)}


def test_the_apps_own_tests_pass():
    result = subprocess.run([NODE, "--test", "tests/js/"], cwd=CODE_DIR, capture_output=True, text=True,
                            timeout=120)
    assert result.returncode == 0, result.stdout[-6000:] + result.stderr[-2000:]
    passed = re.search(r"^. pass (\d+)$", result.stdout, re.MULTILINE)
    assert passed and int(passed.group(1)) >= 40, "they did run"


class Flaky(SimHardware):
    """A body whose servo boards can be made to stop answering."""
    broken = False

    def write_servos(self, angles):
        if self.broken:
            raise OSError(121, "Remote I/O error")
        super().write_servos(angles)


def real_messages(model, monkeypatch):
    """-> the hello and a labelled run of state messages, read off a real WebSocket to the real
    server. Behind it a simulated robot stands up, is walked from the app, is turned from its
    own pad, can't read its cells for a while, runs them low and finally loses its servo boards."""
    monkeypatch.setattr(server_module, "STATE_EVERY_S", 0.001)

    class Pad:
        connected = None

    async def scenario():
        bench = Bench(model, Flaky())
        pad = Pad()
        server = Server(bench.c, pad=pad, clock=lambda: bench.t)
        async with TestClient(TestServer(server.app())) as client:
            ws = await client.ws_connect("/ws")
            hello = await ws.receive_json(timeout=5)
            me = hello["you"]
            states = {}

            async def keep(label, intent=None, source=None, wanted=lambda state: True):
                """Run the robot on until its newest state is one that is `wanted`, then take
                the message that carries that state from the socket."""
                for _ in range(500):
                    bench.run(DT, intent, source or me)
                    newest = bench.c.telemetry()
                    if newest["time"] == round(bench.t - DT, 3) and wanted(newest):
                        break
                else:
                    raise AssertionError(f"the robot never got to: {label}")
                while True:
                    state = await ws.receive_json(timeout=5)
                    if state["t"] == "state" and state["time"] == newest["time"] and state["pad"] == pad.connected:
                        states[label] = state
                        return

            states["just started"] = await ws.receive_json(timeout=5)      # before the loop's first tick
            await keep("resting")
            bench.c.command("stand")
            await keep("standing up")
            bench.until(lambda: bench.c.mode == "active")
            await keep("standing")
            bench.run(2.0, Intent(forward=1.0), me)
            await keep("walking", Intent(forward=1.0), me, lambda state: not all(f[3] for f in state["feet"]))
            bench.run(3.0, Intent(), me)                        # let go, come to rest
            pad.connected = "Xbox Wireless Controller"
            bench.run(2.0, Intent(turn=1.0), "pad")
            await keep("pad turning", Intent(turn=1.0), "pad")
            bench.c.drop("pad")

            bench.hw.volts = None                               # the battery reader stops answering
            await keep("cells unread", wanted=lambda state: state["unread"])
            bench.until(lambda: bench.c.mode == "off")
            await keep("cells lost")
            bench.hw.volts = (7.9, 8.0)
            await keep("cells read again", wanted=lambda state: state["battery"])
            bench.stand()
            bench.hw.volts = (6.7, 8.0)
            bench.run(20.0)                                     # the reading is smoothed over a few seconds
            await keep("low cells", wanted=lambda state: state["battery"]["servo"] == 6.7)

            bench.hw.broken = True                              # the boards stop answering
            Loop(bench.c, start=bench.t).run(0.1)               # the real loop: it must catch this itself
            while True:
                state = await ws.receive_json(timeout=5)
                if state["t"] == "state" and state["fault"]:
                    states["fault"] = state
                    break
            await ws.close()
            return hello, states
    return asyncio.run(scenario())


def real_sense_messages(model, monkeypatch):
    """-> the hello and a labelled run of state messages from the real server, as above, while the pretend
    body leans and something moves in front of it."""
    monkeypatch.setattr(server_module, "STATE_EVERY_S", 0.001)

    async def scenario():
        bench = Bench(model)
        server = Server(bench.c, camera=types.SimpleNamespace(error=None), clock=lambda: bench.t)     # a picture to mark
        async with TestClient(TestServer(server.app())) as client:
            ws = await client.ws_connect("/ws")
            hello = await ws.receive_json(timeout=5)
            states = {}
            for label, tilt, range_cm, pan in (
                    ("both off", None, None, 0), ("level", (0.3, -0.4), 43.2, 0), ("nose down, left down", (2.1, -0.8), 118.0, 0),
                    ("nose up, right down", (-2.1, 0.8), 400.0, 0), ("only the tilt", (0.0, 20.0), None, 0),
                    ("head turned", (0.0, 0.0), 43.2, 0.5)):
                bench.hw.tilt, bench.hw.range_cm = tilt, range_cm
                if pan:
                    bench.stand()
                bench.run(1.5, Intent(pan_to=pan) if pan else None)
                newest = bench.c.telemetry()
                while label not in states:
                    state = await ws.receive_json(timeout=5)
                    if state["time"] == newest["time"]:
                        states[label] = state
            bench.hw.read_feedback = lambda: {"imu": None, "range": None}       # both sensors stop answering
            bench.run(1.5)
            while states.get("no reading", {}).get("time") != bench.c.telemetry()["time"]:
                states["no reading"] = await ws.receive_json(timeout=5)
            await ws.close()
            return hello, states
    return asyncio.run(scenario())


def run_app(tmp_path, hello, states, pads):
    script = tmp_path / "script.json"
    script.write_text(json.dumps({"hello": hello, "states": list(states.values()), "pads": pads}))
    result = subprocess.run([NODE, "tests/js/drive_app.mjs", str(script)], cwd=CODE_DIR, capture_output=True,
                            text=True, timeout=120)
    assert result.returncode == 0, result.stderr[-4000:]
    out = json.loads(result.stdout)
    return out, dict(zip(states, out["screens"]))


@pytest.fixture(scope="module")
def both_sides(tmp_path_factory):
    """One run of the app against one run of the robot, shared by the tests below."""
    from _pytest.monkeypatch import MonkeyPatch
    from crab.model import RobotModel
    model = RobotModel.load(local=None, calibration=None)
    patch = MonkeyPatch()
    try:
        hello, states = real_messages(model, patch)
    finally:
        patch.undo()
    out, screens = run_app(tmp_path_factory.mktemp("app"), hello, states, quantised(PAD_CASES))
    return model, hello, states, out, screens


def quantised(cases):
    """The same positions as a pad's 16-bit sticks and 10-bit triggers can report them, so the
    phone's reading and the robot's reading below are of exactly the same thing."""
    out = []
    for c in cases:
        q = {k: (round((c[k] + 1) / 2 * 65535) / 65535) * 2 - 1 for k in ("lx", "ly", "rx", "ry")}
        q.update({k: round(c[k] * 1023) / 1023 for k in ("lt", "rt")})
        out.append(q)
    return out


# ---------------------------------------------------------------- robot -> app

def test_the_screen_makes_sense_of_what_the_robot_really_sends(both_sides):
    model, hello, states, out, screens = both_sides
    assert list(states) == ["just started", "resting", "standing up", "standing", "walking", "pad turning",
                            "cells unread", "cells lost", "cells read again", "low cells", "fault"]
    assert all(screen["link"].startswith("connected") for screen in screens.values())

    started = screens["just started"]           # the battery hasn't been read yet, and that is all that differs
    assert (started["mode"], started["power"], started["servoV"]) == ("resting", "Stand up", "battery unread")

    resting = screens["resting"]
    assert (resting["mode"], resting["power"]) == ("resting", "Stand up")
    assert (resting["servoV"], resting["piV"]) == ("servos 7.9 V", "Pi 8.0 V")
    assert (resting["speed"], resting["height"], resting["gait"]) == ("2", "45", "gait: tripod")
    assert resting["banner"] is None and resting["driver"] is None and resting["padchip"] is None

    assert (screens["standing up"]["mode"], screens["standing up"]["power"]) == ("standing up", "Standing up")
    assert (screens["standing"]["mode"], screens["standing"]["power"]) == ("standing", "Sit down")

    assert states["walking"]["walk"][0] == pytest.approx(states["walking"]["top"][0], abs=1), "at full speed"
    assert screens["walking"]["mode"] == f"walking {round(states['walking']['walk'][0] / 10)} cm/s"
    assert screens["walking"]["driver"] == "you are driving"

    assert screens["pad turning"]["mode"] == "turning"
    assert screens["pad turning"]["driver"] == "the robot's pad is driving"
    assert screens["pad turning"]["padchip"] == "pad on the robot"

    unread, lost, back = screens["cells unread"], screens["cells lost"], screens["cells read again"]
    assert (unread["mode"], unread["servoV"], unread["piV"]) == ("standing", "battery unread", None)
    assert unread["banner"] == "Can't read the cells' voltage, or the servos' cells came unplugged. The robot sits down if this goes on."
    assert unread["toast"] == "Can't read the cells' voltage."
    assert (lost["mode"], lost["servoV"]) == ("resting", "battery unread")
    assert lost["banner"] == "Can't read the cells' voltage. The robot won't stand up until it can."
    assert lost["toast"] == "Still can't read the cells' voltage. Sitting down."
    assert (back["mode"], back["servoV"], back["banner"]) == ("resting", "servos 7.9 V", None)

    assert states["low cells"]["battery"]["servo_state"] == "low"
    assert screens["low cells"]["banner"] == "Servo cells are getting low."
    assert screens["low cells"]["servoV"] == "servos 6.7 V"

    assert states["fault"]["mode"] == "off"
    assert screens["fault"]["banner"].startswith("Fault: OSError(121, 'Remote I/O error'). Servos are off.")
    assert screens["fault"]["power"] == "Stand up"


def test_the_screen_shows_what_the_robots_sensors_really_say(model, monkeypatch, tmp_path):
    hello, states = real_sense_messages(model, monkeypatch)
    out, screens = run_app(tmp_path, hello, states, [])
    assert {label: (screen["tiltline"], screen["rangeline"]) for label, screen in screens.items()} == {
        "both off": (None, None),
        "level": ("tilt level", "ahead 43 cm"),
        "nose down, left down": ("tilt ↓2° ←1°", "ahead 1.2 m"),
        "nose up, right down": ("tilt ↑2° →1°", "ahead no echo"),
        "only the tilt": ("tilt →20°", None),
        "head turned": ("tilt level", "head sees 43 cm"),
        "no reading": ("tilt –", "head sees –")}
    pictures = {label: (screen["horizon"], screen["bracket"]) for label, screen in screens.items()}
    assert pictures["both off"] == pictures["no reading"] == (None, None)
    assert pictures["nose down, left down"] == ("rotate(0.8deg) translate(0px, -4.2px)", "translate(48.9px, 0px)")
    assert pictures["nose up, right down"] == ("rotate(-0.8deg) translate(0px, 4.2px)", None), "no echo, no bracket"


def test_a_robot_with_its_sensors_off_shows_no_line_for_them(both_sides):
    model, hello, states, out, screens = both_sides
    assert all(state["sense"] is None for state in states.values())
    assert all(screen["tiltline"] is None and screen["rangeline"] is None for screen in screens.values())


def test_the_app_draws_the_robot_it_is_told_about(both_sides):
    model, hello, states, out, screens = both_sides
    assert len(hello["robot"]["legs"]) == len(states["walking"]["feet"]) == 6
    assert any(not foot[3] for foot in states["walking"]["feet"]), "caught with feet in the air"


# ---------------------------------------------------------------- app -> robot

def test_the_robot_makes_sense_of_the_apps_stick_messages(both_sides):
    model, hello, states, out, screens = both_sides
    assert len(out["keys"]) == 1
    held = Intent.from_message(out["keys"][0])
    assert held == Intent(forward=1.0, pan=1.0)
    assert set(out["keys"][0]) == {"t", "forward", "left", "turn", "pan", "tilt"}
    assert [Intent.from_message(m).active for m in out["released"]] == [False]


def test_every_command_the_app_can_send_is_one_the_robot_acts_on(both_sides, bench):
    model, hello, states, out, screens = both_sides
    sent = {(m["name"], m.get("value")) for m in out["commands"]}
    assert {name for name, _ in sent} <= COMMANDS
    assert sent == {("speed", "up"), ("speed", "down"), ("height", "up"), ("height", "down"), ("gait", "next"),
                    ("camera_mode", "toggle"), ("center", None), ("stop", None), ("stand", None), ("toggle", None)}

    c = bench.c
    probes = {                      # what each one should change on a standing robot
        ("speed", "up"): lambda: c.gait.speed, ("speed", "down"): lambda: c.gait.speed,
        ("height", "up"): lambda: c.stand_height, ("height", "down"): lambda: c.stand_height,
        ("gait", "next"): lambda: c.gait.pattern_name, ("camera_mode", "toggle"): lambda: c.camera_mode,
        ("center", None): lambda: round(c.pan_goal, 6), ("stop", None): lambda: c.mode,
        ("stand", None): lambda: c.mode, ("toggle", None): lambda: c.mode,
    }
    for command in [("speed", "up"), ("speed", "down"), ("height", "up"), ("height", "down"), ("gait", "next"),
                    ("camera_mode", "toggle"), ("center", None), ("stop", None), ("stand", None), ("toggle", None)]:
        if c.mode == "off" and command[0] not in ("stand", "toggle"):
            bench.stand()
        if command[0] == "center":
            bench.run(0.3, Intent(pan=1.0))
            bench.run(DT, Intent())
        if command[0] == "toggle":
            bench.until(lambda: c.mode == "active")
        before = probes[command]()
        c.command(*command)
        bench.run(DT)
        assert probes[command]() != before, f"{command} did nothing"


# ---------------------------------------------------------------- a pad on the phone and on the robot agree

def as_linux_reports(case, layout):
    """The same stick and trigger positions as Linux reports them, in either of the two layouts."""
    if layout == "kernel":
        axes = {gamepad.ABS_X: (0, 65535), gamepad.ABS_Y: (0, 65535), gamepad.ABS_Z: (0, 65535),
                gamepad.ABS_RZ: (0, 65535), gamepad.ABS_BRAKE: (0, 1023), gamepad.ABS_GAS: (0, 1023)}
        names = dict(lx=gamepad.ABS_X, ly=gamepad.ABS_Y, rx=gamepad.ABS_Z, ry=gamepad.ABS_RZ,
                     lt=gamepad.ABS_BRAKE, rt=gamepad.ABS_GAS)
    else:
        axes = {gamepad.ABS_X: (-32768, 32767), gamepad.ABS_Y: (-32768, 32767), gamepad.ABS_RX: (-32768, 32767),
                gamepad.ABS_RY: (-32768, 32767), gamepad.ABS_Z: (0, 1023), gamepad.ABS_RZ: (0, 1023)}
        names = dict(lx=gamepad.ABS_X, ly=gamepad.ABS_Y, rx=gamepad.ABS_RX, ry=gamepad.ABS_RY,
                     lt=gamepad.ABS_Z, rt=gamepad.ABS_RZ)
    pad = PadMap(axes)
    for key, code in names.items():
        lo, hi = axes[code]
        share = case[key] if key in ("lt", "rt") else (case[key] + 1) / 2
        pad.event(gamepad.EV_ABS, code, round(lo + share * (hi - lo)))
    return pad.intent()


@pytest.mark.parametrize("layout", ["kernel", "xpadneo"])
def test_a_pad_means_the_same_on_the_phone_as_on_the_robot(both_sides, layout):
    model, hello, states, out, screens = both_sides
    assert out["deadzone"] == gamepad.DEADZONE and out["slack"] == gamepad.TRIGGER_SLACK
    for case, on_phone, message in zip(quantised(PAD_CASES), out["pads"], out["sent"]):
        on_robot = as_linux_reports(case, layout)
        for field in ("forward", "left", "turn", "pan", "tilt"):
            assert on_phone[field] == pytest.approx(getattr(on_robot, field), abs=1e-9), (case, field)
        if on_robot.active:
            through_the_socket = Intent.from_message(message)       # as sent: rounded to three decimals
            for field in ("forward", "left", "turn", "pan", "tilt"):
                assert getattr(through_the_socket, field) == pytest.approx(getattr(on_robot, field), abs=6e-4)


def test_pad_buttons_do_the_same_on_the_phone_as_on_the_robot(both_sides):
    model, hello, states, out, screens = both_sides
    on_phone = {int(index): tuple(command) for index, command in out["buttons"].items()}
    for button, (index, code) in SAME_BUTTON.items():
        phone = on_phone.get(index)
        robot = gamepad.BUTTONS.get(code)
        robot = None if robot is None else tuple(v for v in robot if v is not None)
        assert phone == robot, button
    # the D-pad is two buttons to a browser and one axis to Linux
    pad = PadMap({gamepad.ABS_HAT0Y: (-1, 1)})
    assert on_phone[12] == pad.event(gamepad.EV_ABS, gamepad.ABS_HAT0Y, -1)[0]
    pad.event(gamepad.EV_ABS, gamepad.ABS_HAT0Y, 0)
    assert on_phone[13] == pad.event(gamepad.EV_ABS, gamepad.ABS_HAT0Y, 1)[0]
    assert set(on_phone) == {index for index, _ in SAME_BUTTON.values() if index in on_phone} | {12, 13}
