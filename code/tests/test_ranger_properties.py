"""The ultrasonic sensor's driver, whatever is in front of the sensor and however late the loop looks."""
import pytest

pytest.importorskip("hypothesis")
from hypothesis import given, settings, strategies as st       # noqa: E402

from helpers import DT       # noqa: E402
from test_ranger import HANGS, UNPLUGGED, different, made       # noqa: E402

AHEAD = st.lists(st.one_of(st.floats(2, 20_000), st.sampled_from([UNPLUGGED, HANGS])), min_size=1, max_size=12)
LATE = st.lists(st.sampled_from([0.0, 0.0, 0.0, 0.004, 0.03, 0.3]), min_size=100, max_size=250)


@settings(max_examples=60, deadline=None)
@given(AHEAD, LATE, st.integers(1, 9))
def test_the_sensor_is_pinged_as_it_asks_and_only_true_distances_are_given(ahead, late, every):
    driver, sonar, clock = made(*ahead, every_updates=every)
    true = [cm for cm in ahead if type(cm) is float]
    given = []
    for wait in late:
        clock.now += DT + wait
        was_high = sonar.echo_is_high()
        high_for = clock.now - max([at for up, at in sonar.level_edges if up and at <= clock.now], default=0)
        before = len(sonar.pings)
        given.append(driver.read())
        if len(sonar.pings) > before and was_high:
            assert high_for > 1.0, "a ping while the echo was still under way"
    for reading in different(given):
        near = min(true, key=lambda cm: abs(cm - (reading["raw"][2] - reading["raw"][1]) / 58000))
        assert reading["state"] == ("ok" if near <= 300 else "no_echo") or abs(near - 300) < 0.01
        assert reading["state"] == "no_echo" or reading["cm"] == pytest.approx(near, abs=0.01)
    assert all(pulse >= 10e-6 for pulse in sonar.pulses)
    assert all(b - a >= 0.06 - 1e-9 for a, b in zip(sonar.pings, sonar.pings[1:]))
