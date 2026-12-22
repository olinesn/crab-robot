"""No message from the network may fault the control loop, wake the robot by accident or cut the sender off.
Hypothesis makes up the messages (profiles: conftest.py) and they go through the real WebSocket."""
import json
import math

import pytest

pytest.importorskip("hypothesis")
from hypothesis import example, given
from hypothesis import strategies as st

from crab.intent import Intent
from crab.model import RobotModel
from crab.server import COMMANDS
from helpers import Bench
from test_server import settled, with_server

MODEL = RobotModel.load(local=None, calibration=None)
HUGE = 10 ** 400                                  # a whole number too big for a float: JSON allows it
WAKES = {"stand", "toggle"}                       # the only commands that may switch the servos on
LETS_GO = {"sit", "stop", "toggle"}               # ...and the only ones that may end standing

numbers = (st.integers(-3, 3) | st.floats() | st.sampled_from([HUGE, -HUGE, 1e308, -0.0, 0.5, -1.0]))
simple = st.none() | st.booleans() | numbers | st.text(max_size=5) | st.sampled_from(["up", "down", "next", "toggle", "wave"])
anything = st.recursive(simple, lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=3), inner, max_size=3),
                        max_leaves=5)
STICKS = ("forward", "left", "turn", "pan", "tilt")
intents = st.fixed_dictionaries({"t": st.just("intent")},
                                optional={k: simple | anything for k in (*STICKS, "pan_to", "tilt_to")})
commands = st.fixed_dictionaries({"t": st.just("cmd"), "name": st.sampled_from(sorted(COMMANDS)) | anything},
                                 optional={"value": simple | anything})
pings = st.fixed_dictionaries({"t": st.just("ping")}, optional={"id": anything})
strange = st.dictionaries(st.sampled_from(["t", "name", "value", "id", "forward"]), anything, max_size=4)
nested = st.integers(1, 4000).map(lambda n: "[" * n)
texts = (st.one_of(intents, commands, pings, strange, anything).map(json.dumps)
         | nested | nested.map(lambda s: '{"t": "ping", "id": ' + s + "]" * (len(s) // 2)) | st.text(max_size=20))
fits = texts.filter(lambda t: len(t.encode("utf-8", "replace")) <= 4096 and t.isprintable())


def usable(v):
    """The number the robot should act on, or None: true and false aren't numbers, and nor is one too big for a float."""
    if type(v) not in (int, float) or v != v or abs(v) > 1.7976931348623157e308:
        return None
    return v


@given(intents | strange)
@example({"forward": HUGE})
@example({"tilt_to": -HUGE})
@example({"forward": True, "pan_to": True})
@example({"forward": 0.25, "left": 0.5, "turn": -0.5, "pan": 0.75, "tilt": -1, "pan_to": 1, "tilt_to": -9})
def test_each_stick_gets_its_own_number_within_limits(msg):
    intent = Intent.from_message(msg)
    for keys, limit, nothing in ((STICKS, 1.0, 0.0), (("pan_to", "tilt_to"), math.pi, None)):
        for k in keys:
            v = usable(msg.get(k))
            assert getattr(intent, k) == (nothing if v is None else min(limit, max(-limit, v))), k


@given(st.lists(simple | anything, min_size=1, max_size=6))
@example([True, False, 1, 0.5, "toggle", HUGE, None, ["stop"], {"a": 1}])
def test_a_usable_value_arrives_unchanged_and_any_other_as_none(values):
    got = []

    async def scenario(client, server, controller):
        controller.command = lambda name, value=None: got.append((name, value))
        ws = await client.ws_connect("/ws")
        for v in values:
            await ws.send_str(json.dumps({"t": "cmd", "name": "camera_mode", "value": v}))
        await settled(ws)
        await ws.close()
    with_server(scenario, MODEL)
    want = [v if isinstance(v, (str, bool)) else usable(v) for v in values]
    # as JSON text: Python says True == 1
    assert [json.dumps(v) for name, v in got if name == "camera_mode"] == [json.dumps(v) for v in want]


@given(st.lists(fits | st.binary(max_size=20), min_size=1, max_size=6), st.booleans(), anything)
@example([b"\x00\xff"], True, None)
@example(['{"t": "cmd", "name": "speed", "value": %d}' % HUGE], True, None)
@example(['{"t": "cmd", "name": "height", "value": %d}' % HUGE], True, None)
@example(['{"t": "intent", "forward": %d}' % HUGE], True, None)
@example(['{"t": "cmd", "name": ["stop"]}'], True, None)
@example(["[" * 4000], False, [HUGE])
def test_no_message_faults_the_robot_or_cuts_the_sender_off(messages, standing, stop_value):
    bench = Bench(MODEL)
    if standing:
        bench.stand()
    sent = [m for m in map(_parsed, messages) if isinstance(m, dict) and m.get("t") == "cmd"]
    names = {m["name"] for m in sent if isinstance(m.get("name"), str)}

    async def scenario(client, server, _):
        server.controller, server.clock = bench.c, lambda: bench.t
        ws = await client.ws_connect("/ws")
        for text in messages:
            await (ws.send_bytes if isinstance(text, bytes) else ws.send_str)(text)
        await settled(ws)                         # it still answers, so the connection is still up
        bench.run(0.1)                            # raises if the control loop would fault
        json.dumps(bench.c.telemetry(), allow_nan=False)
        assert bench.c.fault is None
        assert bench.c.mode != "off" or not standing or names & LETS_GO
        assert bench.c.mode == "off" or standing or names & WAKES, "it woke by itself"
        await ws.send_str(json.dumps({"t": "cmd", "name": "stop", "value": stop_value}))
        await settled(ws)
        bench.run(0.02)
        assert bench.c.mode == "off", "STOP always counts"
        await ws.close()
    with_server(scenario, MODEL)


def _parsed(text):
    if isinstance(text, bytes):
        return None                               # the robot only reads text messages
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None
