"""The one message every input device sends, and the rule for who is driving."""
import math

from crab.intent import NEUTRAL, Intent, IntentMux


def test_neutral_asks_for_nothing():
    assert not NEUTRAL.active
    assert Intent(forward=0.0005).active is False        # stick noise
    assert Intent(forward=0.2).active
    assert Intent(pan_to=0.0).active, "aiming the head at an angle is asking for something"


def test_from_message_keeps_sane_numbers():
    intent = Intent.from_message({"t": "intent", "forward": 0.5, "left": -0.25, "turn": 1, "pan": 0, "tilt": -1})
    assert intent == Intent(0.5, -0.25, 1.0, 0.0, -1.0)
    assert Intent.from_message({}) == NEUTRAL


def test_from_message_limits_and_drops_nonsense():
    intent = Intent.from_message({
        "forward": 7, "left": -7, "turn": "1", "pan": float("nan"), "tilt": True,
        "pan_to": 99, "tilt_to": float("inf")})
    assert intent.forward == 1.0 and intent.left == -1.0
    assert intent.turn == 0.0, "a string is not a number"
    assert intent.pan == 0.0, "NaN must never reach the gait"
    assert intent.tilt == 0.0, "true is not a stick position"
    assert intent.pan_to == math.pi
    assert intent.tilt_to is None
    assert Intent.from_message({"forward": 10 ** 400, "pan_to": -10 ** 400}) == NEUTRAL, "too big for a float"
    assert Intent.from_message({"forward": None, "left": [1], "turn": {"a": 1}}) == NEUTRAL


def test_nobody_asking_means_neutral():
    mux = IntentMux(0.5)
    assert mux.current(0.0) == (NEUTRAL, None)
    mux.submit("app-1", NEUTRAL, 0.0)
    assert mux.current(0.1) == (NEUTRAL, None)


def test_whoever_holds_a_stick_keeps_control():
    mux = IntentMux(0.5)
    walk, spin = Intent(forward=1.0), Intent(turn=1.0)
    mux.submit("pad", walk, 0.0)
    assert mux.current(0.0) == (walk, "pad")
    for t in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7):         # a phone joins in and keeps asking
        mux.submit("pad", walk, t)
        mux.submit("app-1", spin, t)
        assert mux.current(t) == (walk, "pad")
    mux.submit("pad", NEUTRAL, 0.8)                        # the pad lets go
    mux.submit("app-1", spin, 0.8)
    assert mux.current(0.8) == (spin, "app-1")
    mux.submit("pad", walk, 0.9)                           # and can't snatch it back
    mux.submit("app-1", spin, 0.9)
    assert mux.current(0.9) == (spin, "app-1")


def test_first_to_ask_wins_when_both_are_waiting():
    mux = IntentMux(0.5)
    mux.submit("b", Intent(left=1.0), 0.00)
    mux.submit("a", Intent(forward=1.0), 0.05)
    mux.submit("b", Intent(left=1.0), 0.10)                # b keeps talking; it still asked first
    assert mux.current(0.1)[1] == "b"


def test_a_silent_driver_counts_as_having_let_go():
    mux = IntentMux(0.5)
    walk = Intent(forward=1.0)
    mux.submit("app-1", walk, 10.0)
    assert mux.current(10.49) == (walk, "app-1")
    assert mux.current(10.51) == (NEUTRAL, None), "Wi-Fi dropped: stop within the deadman time"
    mux.submit("app-1", walk, 11.0)                        # back in range
    assert mux.current(11.0) == (walk, "app-1")


def test_a_silent_driver_hands_over_to_one_who_is_asking():
    mux = IntentMux(0.5)
    mux.submit("app-1", Intent(forward=1.0), 0.0)
    mux.submit("pad", Intent(turn=1.0), 0.4)
    assert mux.current(0.45)[1] == "app-1"
    mux.submit("pad", Intent(turn=1.0), 0.6)
    assert mux.current(0.6)[1] == "pad"


def test_a_device_that_disconnects_is_forgotten():
    mux = IntentMux(0.5)
    mux.submit("app-1", Intent(forward=1.0), 0.0)
    assert mux.current(0.0)[1] == "app-1"
    mux.drop("app-1")
    assert mux.current(0.01) == (NEUTRAL, None)
    mux.drop("never-seen")                                 # harmless
