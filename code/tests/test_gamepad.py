"""A pad paired to the robot: raw Linux input events -> what the driver wants.

The two layouts below are how an Xbox Wireless Controller reports itself on Linux, taken from
the kernel's hid-microsoft driver (Bluetooth) and from xpadneo / USB (see crab/gamepad.py).
"""
import json
import sys
import types
from pathlib import Path

import pytest

from crab.gamepad import (ABS_BRAKE, ABS_GAS, ABS_HAT0X, ABS_HAT0Y, ABS_RX, ABS_RY, ABS_RZ, ABS_X, ABS_Y,
                          ABS_Z, BTN_EAST, BTN_MODE, BTN_NORTH, BTN_SELECT, BTN_SOUTH, BTN_START,
                          BTN_THUMBL, BTN_THUMBR, BTN_TL, BTN_TR, BTN_WEST, DEADZONE, EV_ABS, EV_KEY,
                          PadMap, stick)
from crab.intent import NEUTRAL
from crab.server import COMMANDS

EV_SYN = 0
KERNEL = {ABS_X: (0, 65535), ABS_Y: (0, 65535), ABS_Z: (0, 65535), ABS_RZ: (0, 65535),
          ABS_GAS: (0, 1023), ABS_BRAKE: (0, 1023), ABS_HAT0X: (-1, 1), ABS_HAT0Y: (-1, 1)}
XPADNEO = {ABS_X: (-32768, 32767), ABS_Y: (-32768, 32767), ABS_RX: (-32768, 32767), ABS_RY: (-32768, 32767),
           ABS_Z: (0, 1023), ABS_RZ: (0, 1023), ABS_HAT0X: (-1, 1), ABS_HAT0Y: (-1, 1)}
LAYOUTS = {
    "kernel": (KERNEL, dict(rx=ABS_Z, ry=ABS_RZ, lt=ABS_BRAKE, rt=ABS_GAS)),
    "xpadneo": (XPADNEO, dict(rx=ABS_RX, ry=ABS_RY, lt=ABS_Z, rt=ABS_RZ)),
}


@pytest.fixture(params=LAYOUTS)
def pad(request):
    axes, names = LAYOUTS[request.param]
    return PadMap(axes), axes, names


def push(pad_map, axes, code, share):
    """Move an axis to share (0-1) of the way from its lowest to its highest value."""
    lo, hi = axes[code]
    assert pad_map.event(EV_ABS, code, round(lo + (hi - lo) * share)) == []


def test_a_pad_at_rest_asks_for_nothing(pad):
    pad_map, axes, names = pad
    assert pad_map.intent() == NEUTRAL
    assert not pad_map.intent().active


def test_left_stick_walks(pad):
    pad_map, axes, names = pad
    push(pad_map, axes, ABS_Y, 0.0)                         # pads report "up" as the low end
    assert pad_map.intent().forward == pytest.approx(1.0, abs=1e-3)
    push(pad_map, axes, ABS_Y, 1.0)
    assert pad_map.intent().forward == pytest.approx(-1.0, abs=1e-3)
    push(pad_map, axes, ABS_Y, 0.5)
    push(pad_map, axes, ABS_X, 1.0)                         # to the right
    intent = pad_map.intent()
    assert intent.left == pytest.approx(-1.0, abs=1e-3) and intent.forward == pytest.approx(0, abs=1e-3)
    assert intent.pan == 0 and intent.tilt == 0 and intent.turn == 0


def test_right_stick_aims_the_head(pad):
    pad_map, axes, names = pad
    push(pad_map, axes, names["rx"], 0.0)                   # to the left
    assert pad_map.intent().pan == pytest.approx(1.0, abs=1e-3)
    push(pad_map, axes, names["rx"], 0.5)
    push(pad_map, axes, names["ry"], 0.0)                   # up
    intent = pad_map.intent()
    assert intent.tilt == pytest.approx(1.0, abs=1e-3) and intent.pan == pytest.approx(0, abs=1e-3)
    assert intent.forward == 0 and intent.left == 0


def test_triggers_turn_the_body(pad):
    pad_map, axes, names = pad
    push(pad_map, axes, names["lt"], 1.0)
    assert pad_map.intent().turn == pytest.approx(1.0), "LT turns left (counter-clockwise)"
    push(pad_map, axes, names["rt"], 1.0)
    assert pad_map.intent().turn == pytest.approx(0.0), "both together cancel"
    push(pad_map, axes, names["lt"], 0.0)
    push(pad_map, axes, names["rt"], 0.5)
    assert pad_map.intent().turn == pytest.approx(-0.5, abs=1e-3)
    assert pad_map.intent().forward == 0 and pad_map.intent().pan == 0, "a trigger is not a stick"


def test_a_worn_trigger_neither_turns_the_robot_by_itself_nor_turns_it_too_fast(pad):
    pad_map, axes, names = pad
    push(pad_map, axes, names["lt"], 0.04)                  # rests a little off zero
    assert pad_map.intent().turn == 0 and not pad_map.intent().active
    push(pad_map, axes, names["lt"], 1.1)                   # reads past its own highest value
    assert pad_map.intent().turn == 1.0


def test_slack_around_the_middle_is_ignored(pad):
    pad_map, axes, names = pad
    push(pad_map, axes, ABS_X, 0.5 + 0.9 * DEADZONE / 2)
    push(pad_map, axes, names["ry"], 0.5 - 0.9 * DEADZONE / 2)
    assert not pad_map.intent().active
    push(pad_map, axes, ABS_X, 0.5 + 1.5 * DEADZONE / 2)
    assert 0 < -pad_map.intent().left < 0.1, "just past the slack the walk starts gently, not with a jump"


def test_stick_scaling():
    assert stick(0, 0) == (0, 0)
    assert stick(DEADZONE, 0) == (0, 0)
    assert stick(1, 0) == pytest.approx((1, 0))
    assert stick(0, -1) == pytest.approx((0, -1))
    x, y = stick(1, 1)                                      # a corner of a square-ish stick
    assert (x * x + y * y) ** 0.5 == pytest.approx(1.0), "never more than a full push"
    halfway = stick(0.5 * (1 + DEADZONE), 0)[0]
    assert halfway == pytest.approx(0.5)


def test_buttons(pad):
    pad_map, axes, names = pad
    press = lambda code: pad_map.event(EV_KEY, code, 1)
    assert press(BTN_SOUTH) == [("toggle", None)]           # A
    assert press(BTN_START) == [("toggle", None)]           # Menu
    assert press(BTN_EAST) == [("stop", None)]              # B
    assert press(BTN_NORTH) == [("gait", "next")]           # X
    assert press(BTN_WEST) == [("camera_mode", "toggle")]   # Y
    assert press(BTN_TL) == [("speed", "down")]
    assert press(BTN_TR) == [("speed", "up")]
    assert press(BTN_THUMBR) == [("center", None)]
    for unused in (BTN_SELECT, BTN_MODE, BTN_THUMBL):
        assert press(unused) == []
    assert pad_map.event(EV_KEY, BTN_SOUTH, 0) == [], "letting go does nothing"
    assert pad_map.event(EV_KEY, BTN_SOUTH, 2) == [], "nor does a key repeat"


def test_every_button_command_is_one_the_robot_knows(pad):
    from crab.gamepad import BUTTONS
    assert {name for name, _ in BUTTONS.values()} <= COMMANDS


def test_dpad_sets_the_height(pad):
    pad_map, axes, names = pad
    assert pad_map.event(EV_ABS, ABS_HAT0Y, -1) == [("height", "up")]
    assert pad_map.event(EV_ABS, ABS_HAT0Y, -1) == [], "held, not pressed again"
    assert pad_map.event(EV_ABS, ABS_HAT0Y, 0) == []
    assert pad_map.event(EV_ABS, ABS_HAT0Y, 1) == [("height", "down")]
    assert pad_map.event(EV_ABS, ABS_HAT0X, 1) == [], "left and right are free for later"


def test_other_events_are_ignored(pad):
    pad_map, axes, names = pad
    assert pad_map.event(EV_SYN, 0, 0) == []
    assert pad_map.event(4, 4, 589825) == []                # EV_MSC scan codes
    assert pad_map.event(EV_ABS, 0x28, 7) == []             # an axis this pad never announced
    assert pad_map.intent() == NEUTRAL


def test_layout_is_told_apart_by_the_trigger_axes():
    assert PadMap(KERNEL).right == (ABS_Z, ABS_RZ)
    assert PadMap(XPADNEO).right == (ABS_RX, ABS_RY)


# ---------------------------------------------------------------- the reader thread, on a pretend pad

class Info:
    def __init__(self, lo, hi, value, fuzz=255):
        self.min, self.max, self.value, self.fuzz = lo, hi, value, fuzz


class Event:
    def __init__(self, kind, code, value):
        self.type, self.code, self.value = kind, code, value


GONE = "gone"       # in a script: the pad is switched off or out of range, and Linux has noticed
STEP_S = 0.0625     # each wake-up of the reader takes this long on the pretend clock


class FakePad:
    """Stands where evdev.InputDevice would. script: one item per wake-up of the reader: a
    list of Events, None for nothing to read, or GONE."""
    name = "Xbox Wireless Controller"
    fd = 99

    def __init__(self, script, keys=(BTN_SOUTH, BTN_EAST), axes=KERNEL, held=None):
        self.script, self.keys, self.axes = list(script), list(keys), axes
        self.held = held or {}          # {axis: where it is as the pad connects}, the rest being at rest
        self.closed = False
        self.fuzz_cleared = []
        self.pending = None
        self.shaken, self.erased, self.played = [], [], []       # rumble effects: loaded, removed, started

    def capabilities(self):
        return {EV_KEY: self.keys,
                EV_ABS: [(code, Info(lo, hi, self.held.get(code, lo if code in (ABS_GAS, ABS_BRAKE) else (lo + hi) // 2)))
                         for code, (lo, hi) in self.axes.items()]}

    def set_absinfo(self, code, fuzz=None):
        assert fuzz == 0
        self.fuzz_cleared.append(code)

    def read(self):
        if self.pending == GONE:
            raise OSError(19, "No such device")
        return self.pending

    def upload_effect(self, effect):
        self.shaken.append((effect.magnitude, effect.ms))
        return len(self.shaken)

    def erase_effect(self, number):
        self.erased.append(number)

    def write(self, kind, code, value):
        self.played.append((kind, code, value))

    def close(self):
        self.closed = True


class Quit:
    """Stands in for the reader's stop flag, so no test waits out a real pause."""

    def __init__(self):
        self.flag, self.waits = False, []

    def set(self):
        self.flag = True

    def is_set(self):
        return self.flag

    def wait(self, seconds):
        self.waits.append(seconds)
        return self.flag


class FakeLink:
    """Stands where padlink.PadLink would: a pad that answers at once, when it answers."""

    def __init__(self, clock, answers):
        self.clock, self.start, self.answers = clock, clock(), answers
        self.answered, self.asked, self.stopped = None, [], False

    def want(self):
        self.asked.append(self.clock() - self.start)
        if self.answers(self.asked[-1]):
            self.answered = self.clock()

    def stop(self):
        self.stopped = True


class ReaderRig:
    """A PadReader fed from scripts, on a clock that moves STEP_S per wake-up. answers, if given: a
    function (seconds since the start) -> does the pad answer when it is asked something then?"""

    def __init__(self, model, monkeypatch, *scripts, answers=None, **settings):
        from crab import gamepad
        from crab.controller import Controller
        from crab.hardware import SimHardware
        from helpers import changed

        self.now = 100.0
        self.pads = [FakePad(script) for script in scripts]
        self.offered = list(self.pads)
        self.controller = Controller(changed(model, safety=settings) if settings else model, SimHardware())
        self.sent = []                           # (time, intent) for everything the reader submitted
        real_submit = self.controller.submit

        def submit(source, intent, now):
            self.sent.append((now, intent))
            real_submit(source, intent, now)

        self.controller.submit = submit
        self.links = []
        self.reader = gamepad.PadReader(self.controller, clock=lambda: self.now,
                                        **({"link_to": self.link_to} if answers else {}))
        self.answers = answers
        self.reader._quit = Quit()
        monkeypatch.setattr(gamepad.select, "select", self.select)
        self.evdev = types.SimpleNamespace(
            list_devices=self.list_devices, InputDevice=self.open,
            ecodes=types.SimpleNamespace(FF_RUMBLE=0x50, EV_FF=0x15),
            ff=types.SimpleNamespace(
                Trigger=lambda button, interval: None, Replay=lambda length, delay: length,
                Rumble=lambda strong_magnitude, weak_magnitude: strong_magnitude,
                EffectType=lambda ff_rumble_effect: ff_rumble_effect,
                Effect=lambda kind, number, direction, trigger, replay, effect:
                    types.SimpleNamespace(magnitude=effect, ms=replay)))

    def link_to(self, dev, clock):
        self.links.append(FakeLink(clock, self.answers))
        return self.links[-1]

    def list_devices(self):
        if not self.offered:
            self.reader.stop()                   # nothing left to plug in: the test is over
            return []
        return ["/dev/input/event7"]

    def open(self, path):
        return self.offered.pop(0)

    def select(self, readable, w, x, timeout):
        pad = next(p for p in self.pads if p.fd == readable[0] and not p.closed)
        self.now += STEP_S
        if not pad.script:
            self.reader.stop()                   # script finished without the pad going away
            return [], [], []
        pad.pending = pad.script.pop(0)
        return (readable if pad.pending is not None else []), [], []

    def run(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "evdev", self.evdev)
        self.reader.run()                        # in this thread: it returns when the scripts run out
        return self


FORWARD_PUSH = [Event(EV_ABS, ABS_Y, 0)]
WOBBLE = [Event(EV_ABS, ABS_X, 32900)]           # the thumb shifts a hair: still inside the dead zone
LET_GO = [Event(EV_ABS, ABS_X, 32767), Event(EV_ABS, ABS_Y, 32767)]
A_MOMENT = [None] * 4                            # 0.25 s: with the wake-up before it, long enough to count as let go


def test_reader_passes_on_buttons_and_sticks(model, monkeypatch):
    rig = ReaderRig(model, monkeypatch, [[Event(EV_KEY, BTN_SOUTH, 1)], FORWARD_PUSH, None, None]).run(monkeypatch)
    assert list(rig.controller._commands) == [("toggle", None)], "A was pressed"
    assert [i.forward for _, i in rig.sent] == pytest.approx([0, 1, 1, 1, 1], abs=1e-3)
    assert all(b - a == STEP_S for (a, _), (b, _) in zip(rig.sent, rig.sent[1:]))
    assert sorted(rig.pads[0].fuzz_cleared) == sorted(KERNEL), "asked Linux for every small stick change"


def test_a_pad_that_leaves_is_dropped_at_once(model, monkeypatch):
    rig = ReaderRig(model, monkeypatch, [FORWARD_PUSH, None, GONE]).run(monkeypatch)
    assert rig.sent[-1][1].forward == pytest.approx(1.0, abs=1e-3), "it was walking when the pad vanished"
    assert rig.controller.mux.current(rig.now) == (NEUTRAL, None), "no waiting for the deadman time"
    assert rig.pads[0].closed and rig.reader.connected is None


REAL_PAD = json.loads((Path(__file__).parent / "data" / "xbox_pad_on_a_pi.json").read_text())


@pytest.mark.parametrize("answers", [lambda at: True, None], ids=["it is asked and answers", "it can't be asked"])
def test_a_real_pad_held_still_for_37_seconds_never_stops_the_walk(model, monkeypatch, answers):
    """It reports only changes: this one said nothing for 18 s. Taking that as let go stopped the robot
    for 26 of the 37 seconds (bench step 1b, 22 December 2026)."""
    events = REAL_PAD["held_forward"]
    pushed = next(at for at, kind, code, value in events if code == ABS_Y and value == 0)
    released = next(at for at, kind, code, value in events if at > pushed + 30 and code == ABS_Y and value > 20000)
    assert released - pushed > 35
    script = []
    for wake in range(int(events[-1][0] / STEP_S) + 1):
        due = [Event(*event) for at, *event in events if wake <= at / STEP_S < wake + 1]
        script.append(due or None)
    rig = ReaderRig(model, monkeypatch, script, answers=answers).run(monkeypatch)
    start = rig.sent[0][0] - STEP_S
    held = [i for t, i in rig.sent if pushed + 2 * STEP_S < t - start < released - 2 * STEP_S]
    assert len(held) > 500
    assert min(i.forward for i in held) > 0.9, "full speed all the way through"
    if answers:
        (link,) = rig.links
        assert sum(pushed < at < released for at in link.asked) > 50, "it was asked all through the silences"


def test_a_silent_pad_that_answers_drives_on_and_is_asked_only_while_a_stick_is_held(model, monkeypatch):
    at_rest, held = [None] * 80, [None] * 160                       # 5 s, then 10 s
    rig = ReaderRig(model, monkeypatch, at_rest + [FORWARD_PUSH] + held, answers=lambda at: True).run(monkeypatch)
    assert all(i.forward == pytest.approx(1.0, abs=1e-3) for _, i in rig.sent[80:])
    (link,) = rig.links
    pushed_at = 81 * STEP_S
    assert link.asked[0] == 0.0, "once at the start, to learn whether this pad answers"
    assert all(at > pushed_at for at in link.asked[1:]) and len(link.asked) > 10
    assert link.stopped, "nobody asks a pad that is no longer read"


def test_a_held_stick_with_no_news_and_no_answer_is_taken_as_let_go(model, monkeypatch):
    """Out of radio range, a pad says nothing and Linux keeps its last stick position for 3 seconds."""
    silence = [None] * 40                                           # 2.5 s
    rig = ReaderRig(model, monkeypatch, [FORWARD_PUSH] + silence + [WOBBLE, None, None, LET_GO] + A_MOMENT + [FORWARD_PUSH, None],
                    answers=lambda at: at < 0.05).run(monkeypatch)  # it answered once, then it was gone
    pushed_at = rig.sent[0][0]
    walking = [t - pushed_at for t, i in rig.sent[:41] if i.active]
    stopped = [t - pushed_at for t, i in rig.sent[:41] if not i.active]
    assert max(walking) == pytest.approx(1.5, abs=STEP_S), "keeps going for pad_quiet_s"
    assert min(stopped) > max(walking) and len(stopped) > 10, "then stops, and stays stopped"
    assert [i.active for _, i in rig.sent[41:]] == [False] * 8 + [True, True, True], \
        "back in range with the stick still held: it stands still until the stick is let go once"


def test_a_pad_that_only_answers_again_waits_for_its_stick_to_be_let_go_too(model, monkeypatch):
    """Lost for a moment at the edge of its range, and Linux never noticed. The stick was held all along."""
    held = [None] * 80                                              # 5 s
    rig = ReaderRig(model, monkeypatch, [FORWARD_PUSH] + held + [LET_GO] + A_MOMENT + [FORWARD_PUSH, None],
                    answers=lambda at: at < 0.05 or at > 2.5).run(monkeypatch)
    assert rig.sent[0][1].active and not any(i.active for _, i in rig.sent[30:86]), "answering is not letting go"
    assert [i.active for _, i in rig.sent[86:]] == [True, True, True]


def test_a_pad_lost_after_answering_for_a_while_stops_the_walk_just_as_soon(model, monkeypatch):
    lost_at = 6.0
    rig = ReaderRig(model, monkeypatch, [FORWARD_PUSH] + [None] * 150, answers=lambda at: at < lost_at)
    began = rig.now
    rig.run(monkeypatch)
    last_walk = max(t - began for t, i in rig.sent if i.active)
    assert lost_at + 1.0 < last_walk < lost_at + 1.5 + STEP_S


def test_a_pad_that_never_answers_is_left_to_linux(model, monkeypatch):
    """Old firmware has no Bluetooth LE. Its silence can't be told from a held stick, so it isn't judged."""
    rig = ReaderRig(model, monkeypatch, [FORWARD_PUSH] + [None] * 100 + [GONE],
                    answers=lambda at: False).run(monkeypatch)
    assert all(i.active for _, i in rig.sent), "walks on..."
    assert rig.controller.mux.current(rig.now) == (NEUTRAL, None), "...until Linux says it is gone"


def test_a_thumb_that_keeps_moving_never_trips_it(model, monkeypatch):
    steady_hold = [FORWARD_PUSH] + [None if n % 16 else WOBBLE for n in range(1, 160)]     # 10 s
    rig = ReaderRig(model, monkeypatch, steady_hold).run(monkeypatch)
    assert all(i.forward == pytest.approx(1.0, abs=1e-3) for _, i in rig.sent)


@pytest.mark.parametrize("axis,held,at_rest", [(ABS_Y, 0, 32767), (ABS_Z, 65535, 32767), (ABS_GAS, 1023, 0)],
                         ids=["left stick", "right stick", "trigger"])
@pytest.mark.parametrize("settings", [{}, {"pad_quiet_s": 0}], ids=["", "quiet rule off"])
def test_what_is_held_as_the_pad_connects_drives_only_after_it_was_let_go(model, monkeypatch, axis, held, at_rest, settings):
    """A robot that stopped because its pad was lost must not set off by itself when the pad is back."""
    script = [None, None, [Event(EV_ABS, axis, at_rest)]] + A_MOMENT + [[Event(EV_ABS, axis, held)], None]
    rig = ReaderRig(model, monkeypatch, script, **settings)
    rig.pads[0].held = {axis: held}
    rig.run(monkeypatch)
    assert [i.active for _, i in rig.sent] == [False] * 7 + [True, True, True]


@pytest.mark.parametrize("known", [True, False], ids=["its position is known at once", "it has yet to report"])
def test_a_real_pad_back_in_range_with_its_stick_rolling_waits_until_it_is_let_go(model, monkeypatch, known):
    """Until this rule, the pretend robot walked on 0.1 s after this pad was back (22 December 2026)."""
    events = REAL_PAD["back_in_range"]
    let_go = max(at for at, kind, code, value in events if abs(value - 32767.5) > DEADZONE * 32767.5)
    assert let_go > 30
    script = []
    for wake in range(int(events[-1][0] / STEP_S) + 1):
        due = [Event(*event) for at, *event in events if wake <= at / STEP_S < wake + 1]
        script.append(due or None)
    if not known:                                    # then its first report brings every axis that isn't at 0
        first = next(n for n, due in enumerate(script) if due)
        script[first] = script[first] + [Event(EV_ABS, ABS_Z, 32735), Event(EV_ABS, ABS_RZ, 31997)]
    rig = ReaderRig(model, monkeypatch, [FORWARD_PUSH, None, GONE], script + [FORWARD_PUSH, None])
    rig.pads[1].held = {ABS_X: events[0][3], ABS_Y: events[1][3]} if known else dict.fromkeys(KERNEL, 0)
    rig.run(monkeypatch)
    before, back = [i for _, i in rig.sent[:2]], [i for _, i in rig.sent[2:]]
    assert all(i.active for i in before)
    assert len(back) == len(script) + 3 and not any(i.active for i in back[:-3]), "however long it rolls"
    assert all(i.forward == pytest.approx(1.0, abs=1e-2) for i in back[-3:]), "let go, then pushed: it drives"


@pytest.mark.parametrize("axes", [KERNEL, XPADNEO], ids=LAYOUTS)
def test_a_position_the_pad_has_not_reported_is_not_taken_for_let_go(model, monkeypatch, axes):
    """Linux has 0 for every axis until the pad's first report. In one layout that is a full push, in the
    other the middle: neither says where the stick is."""
    lo, hi = axes[ABS_Y]
    held, middle = [Event(EV_ABS, ABS_Y, lo)], [Event(EV_ABS, code, (lo + hi) // 2) for code in (ABS_X, ABS_Y)]
    others = [Event(EV_ABS, code, 0 if code in (ABS_GAS, ABS_BRAKE) or (axes is XPADNEO and code in (ABS_Z, ABS_RZ))
                    else sum(axes[code]) // 2) for code in axes if code not in (ABS_X, ABS_Y)]
    script = [None] * 20 + [held + middle[:1] + others, None, middle] + A_MOMENT + [held, None]
    rig = ReaderRig(model, monkeypatch, script)
    rig.pads[0].axes, rig.pads[0].held = axes, dict.fromkeys(axes, 0)
    rig.run(monkeypatch)
    assert [i.active for _, i in rig.sent] == [False] * 27 + [True, True, True]


def test_a_held_stick_rolled_through_its_middle_is_not_let_go(model, monkeypatch):
    """Rolled in circles by hand, a real stick was in its middle for up to 0.03 s at a time. Really let go,
    it stayed there for 1.6 s or more (22 December 2026)."""
    through = [LET_GO, None, FORWARD_PUSH, None]                    # in its middle for 0.125 s each time
    rig = ReaderRig(model, monkeypatch, [None] + through * 5 + [LET_GO] + A_MOMENT + [FORWARD_PUSH, None])
    rig.pads[0].held = {ABS_Y: 0}
    rig.run(monkeypatch)
    assert [i.active for _, i in rig.sent] == [False] * 26 + [True, True, True]


def test_buttons_already_down_as_the_pad_connects_are_no_presses_except_stop(model, monkeypatch):
    """As on the phone's page: a pocket that presses A must not stand the robot up."""
    down = [Event(EV_KEY, code, 1) for code in (BTN_SOUTH, BTN_TR, BTN_EAST)]
    rig = ReaderRig(model, monkeypatch, [None, down, [Event(EV_KEY, BTN_SOUTH, 0)], [Event(EV_KEY, BTN_SOUTH, 1)]])
    rig.pads[0].held = dict.fromkeys(KERNEL, 0)                     # it has yet to report
    rig.run(monkeypatch)
    assert list(rig.controller._commands) == [("stop", None), ("toggle", None)], "STOP at once, A from its next press"


def test_buttons_work_while_a_held_stick_is_waited_for(model, monkeypatch):
    rig = ReaderRig(model, monkeypatch, [[Event(EV_KEY, BTN_SOUTH, 1)], [Event(EV_KEY, BTN_EAST, 1)]])
    rig.pads[0].held = {ABS_Y: 0}
    rig.run(monkeypatch)
    assert list(rig.controller._commands) == [("toggle", None), ("stop", None)]
    assert not any(i.active for _, i in rig.sent)


def test_the_log_says_why_a_held_stick_does_nothing_and_when_it_works_again(model, monkeypatch, caplog):
    caplog.set_level("INFO", "crab.gamepad")
    rig = ReaderRig(model, monkeypatch, [None, None, LET_GO] + A_MOMENT + [FORWARD_PUSH, None, LET_GO, None])
    rig.pads[0].held = {ABS_Y: 0}
    rig.run(monkeypatch)
    assert caplog.text.count("ignored until it is let go") == 1 and caplog.text.count("let go: they drive again") == 1
    caplog.clear()
    ReaderRig(model, monkeypatch, [None, FORWARD_PUSH, None, LET_GO]).run(monkeypatch)
    assert "let go" not in caplog.text, "nothing to say about a pad that connects at rest"


def test_with_two_pads_connected_the_second_is_let_go(model, monkeypatch):
    rig = ReaderRig(model, monkeypatch, [None, FORWARD_PUSH, None])
    spare = FakePad([])
    rig.offered.append(spare)
    rig.evdev.list_devices = lambda: [f"/dev/input/event{n}" for n in range(len(rig.offered))]
    rig.run(monkeypatch)
    assert spare.closed, "or it stays taken for as long as the program runs"
    assert rig.sent[-1][1].forward == pytest.approx(1.0, abs=1e-3)


def test_a_pad_at_rest_can_stay_silent_for_ever(model, monkeypatch, caplog):
    rig = ReaderRig(model, monkeypatch, [None] * 100 + [FORWARD_PUSH, None]).run(monkeypatch)
    assert [i.active for _, i in rig.sent[-2:]] == [True, True], "and still answers the moment it is used"
    assert "nothing from the pad" not in caplog.text, "bench step 12 looks for this line to see whether the rule misfires"


def test_the_quiet_rule_can_be_switched_off(model, monkeypatch):
    rig = ReaderRig(model, monkeypatch, [FORWARD_PUSH] + [None] * 60, answers=lambda at: at < 0.05,
                    pad_quiet_s=0).run(monkeypatch)
    assert all(i.active for _, i in rig.sent)
    assert rig.pads[0].fuzz_cleared == []


def test_reader_survives_a_pad_it_cannot_make_sense_of(model, monkeypatch):
    odd = [[Event(EV_ABS, ABS_Y, "not a number")], None]            # makes the stick sums fail
    rig = ReaderRig(model, monkeypatch, odd, [FORWARD_PUSH, None]).run(monkeypatch)
    assert rig.pads[0].closed, "the confusing pad is let go of"
    assert rig.sent[-1][1].forward == pytest.approx(1.0, abs=1e-3), "and the next one works"
    assert 2.0 in rig.reader._quit.waits, "after a pause, not in a tight loop"


def test_a_lost_battery_reading_shakes_the_pad_when_it_warns_and_harder_when_it_sits(model):
    from types import SimpleNamespace

    from crab.gamepad import PadReader
    from helpers import Bench
    shakes = []
    evdev = SimpleNamespace(
        ecodes=SimpleNamespace(FF_RUMBLE=80, EV_FF=21),
        ff=SimpleNamespace(Trigger=lambda button, interval: None, Replay=lambda ms, delay: ms,
                           Rumble=lambda strong_magnitude, weak_magnitude: strong_magnitude / 0xFFFF,
                           EffectType=lambda ff_rumble_effect: ff_rumble_effect,
                           Effect=lambda kind, number, direction, trigger, ms, strength: (strength, ms)))
    pad = SimpleNamespace(erase_effect=lambda number: None, write=lambda *event: None,
                          upload_effect=lambda effect: shakes.append(effect) or 1)
    bench = Bench(model)
    bench.stand()
    reader = PadReader(bench.c)

    def shaken(until):
        """Run on until this event, let the pad hear of it, and -> how it was shaken meanwhile."""
        shakes.clear()
        bench.until(lambda: until in bench.events())
        bench.run(0.2)
        reader._rumble(evdev, pad)              # reads the events out of the robot's real state message
        return list(shakes)

    shaken("stood")
    bench.hw.volts = None
    (warned,) = shaken("battery_unread")
    (sitting,) = shaken("battery_lost")
    assert warned[0] >= 0.5 and warned[1] >= 200
    assert sitting[0] > warned[0] and sitting[1] > warned[1]


def with_events(rig, *batches):
    """The controller reports these events, one more batch each time it is asked."""
    said, batches = [], list(batches)

    def telemetry():
        if batches:
            said.extend(batches.pop(0))
        return {"events": list(said)}

    rig.controller.telemetry = telemetry
    return rig


def test_the_pad_shakes_once_for_each_thing_that_happened(model, monkeypatch):
    rig = with_events(ReaderRig(model, monkeypatch, [None] * 6), [], [[1, "stood"]], [],
                      [[2, "battery_flat"], [3, "idle"]]).run(monkeypatch)
    pad = rig.pads[0]
    assert pad.shaken == [(int(0xFFFF * 0.3), 120), (0xFFFF, 800)], "once each, and nothing for \"idle\""
    assert pad.played == [(0x15, 1, 1), (0x15, 2, 1)]
    assert pad.erased == [1], "the old effect makes room for the new one"


def test_a_pad_that_cannot_rumble_still_drives(model, monkeypatch):
    rig = with_events(ReaderRig(model, monkeypatch, [None, FORWARD_PUSH, None, None]), [[1, "stood"]], [[2, "fault"]])

    def refuse(effect):
        raise OSError(28, "No space left on device")

    rig.pads[0].upload_effect = refuse
    rig.run(monkeypatch)
    assert rig.reader._quit.waits == [], "it never let go of the pad to look for another"
    assert [i.forward for _, i in rig.sent[-3:]] == pytest.approx([1, 1, 1], abs=1e-3)


def test_finding_a_pad_skips_things_that_are_not_pads():
    keyboard = FakePad([], keys=[30, 31, 32], axes={})
    mouse_like = FakePad([], keys=[0x110], axes={ABS_X: (0, 1023), ABS_Y: (0, 1023)})
    pad = FakePad([])
    devices = {"/dev/input/event0": keyboard, "/dev/input/event1": mouse_like,
               "/dev/input/event2": None, "/dev/input/event3": pad}

    def open_device(path):
        if devices[path] is None:
            raise PermissionError(13, "Permission denied")
        return devices[path]

    from crab.gamepad import find_pads
    found = find_pads(types.SimpleNamespace(list_devices=lambda: list(devices), InputDevice=open_device))
    assert found == [pad]
    assert keyboard.closed and mouse_like.closed and not pad.closed
