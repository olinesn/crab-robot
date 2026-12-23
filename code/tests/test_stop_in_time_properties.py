"""The stop rule for a bus in trouble, against made-up patterns of trouble that comes and goes.

Two promises at once, because either alone is easy to keep: power is off in time once trouble lasts, and a
robot whose trouble keeps passing is never dropped. See test_stop_in_time.py for the stand-in.
"""
import pytest

pytest.importorskip("hypothesis")

from hypothesis import example, given
from hypothesis import strategies as st

from test_stop_in_time import FREEING, HUNG, LOST, PROMISE_S, RARE_S, REFUSED, Drive, all_of, only, the_pi

KINDS = {"hung": all_of(HUNG), "data line": all_of(LOST), "being freed": all_of(FREEING), "refused": all_of(REFUSED),
         "0x40": only(REFUSED, 0x40), "0x41": only(REFUSED, 0x41)}
SLOW = (0.015, None)                # it takes ten times as long, and works

stretches = st.lists(st.tuples(
    st.sampled_from(sorted(KINDS)),
    st.floats(0.0, 1.6),            # how long the trouble lasts...
    st.floats(0.0, 0.6),            # ...and how long the bus is well after it
    st.booleans()), min_size=1, max_size=6)     # ...or only slow


# It got to the end of sitting down while a board was silent: found by Debian Trixie's Hypothesis, in CI.
@example(phase="sitting down", into=1.0625, pattern=[("0x40", 0.0, 0.5, False), ("0x40", 1.0, 0.0, False)])
# A board fell silent while a 0.3 s message was still running: found by 5000 new patterns.
@example(phase="sitting down", into=1.09375, pattern=[("being freed", 0.03125, 0.0, False), ("0x40", 1.0, 0.0, False)])
@given(phase=st.sampled_from(sorted(Drive.PHASES)), into=st.floats(0.02, 1.1), pattern=stretches)
def test_power_goes_off_when_trouble_lasts_and_only_then(phase, into, pattern):
    with the_pi() as (hw, kernel, power, clock):
        drive = Drive(hw, clock, phase)
        drive.to(into)
        now, plan = clock.now, []
        for kind, bad_s, good_s, slow in pattern:
            plan.append((now, now + bad_s, now + bad_s + good_s, kind, slow))
            now += bad_s + good_s

        def trouble(address):
            for start, bad_until, until, kind, slow in plan:
                if start <= clock.now < bad_until:
                    return KINDS[kind](address)
                if bad_until <= clock.now < until:
                    return SLOW if slow else None
            return None

        updates, write = [], hw.write_servos        # (began, whether every message of it went through)
        gave_up = []                                # the rule cut the power, not the end of sitting down

        def noted(angles):
            began, before = clock.now, len(kernel.log)
            try:
                write(angles)
            except Exception:
                gave_up.append(clock.now)
                raise
            finally:
                updates.append((began, all(through for *_, through in kernel.log[before:])))

        hw.write_servos = noted
        kernel.trouble = trouble
        drive.run(now - clock.now + 0.1)
        cut = power.cut_at[0] if power.cut_at else None

        for start, bad_until, _, kind, _ in plan:
            # A 0.3 s message that began in the trouble before this one may still be running: the rare case.
            running_on = any(other == "being freed" and began <= start < ended + FREEING[0]
                             for began, ended, _, other, _ in plan if began < ended)
            limit = RARE_S if running_on else PROMISE_S
            if bad_until - start > limit:
                assert cut is not None and cut <= start + limit, f"{kind} from {start:.2f}: off at {cut}"
                break
        if cut is not None and not gave_up:
            assert phase == "sitting down", "nothing else switches it off here"
        if gave_up:
            in_a_row = []
            for began, went_through in reversed(updates):
                if went_through:
                    break
                in_a_row.append(began)
            assert len(in_a_row) >= 2, "one lost message never drops it"
            assert gave_up[0] - in_a_row[-1] >= 0.25, "trouble shorter than that has to be ridden out"
