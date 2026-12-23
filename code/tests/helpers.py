"""Shared pieces for the tests. Nothing here needs a robot: the body is crab.hardware.SimHardware
and time is a number the test moves forward itself, so no test waits on a real clock."""
import copy
import math
import types

from crab.controller import Controller
from crab.gait import Gait
from crab.hardware import SimHardware
from crab.model import RobotModel

DT = 0.02      # one control tick at 50 Hz


def changed(model, **tables):
    """The same robot with some settings replaced, e.g. changed(model, safety={"idle_sit_s": 5})."""
    cfg = copy.deepcopy(model.cfg)
    for table, values in tables.items():
        cfg[table].update(values)
    return RobotModel(cfg, model.offsets)


def new_gait(model, pattern="tripod", speed=2):
    gait = Gait([model.rest_xy(leg) for leg in model.legs], [leg.name for leg in model.legs], model.gait)
    gait.set_pattern(pattern)
    gait.step(DT, 0.0, 0.0, 0.0)       # a new pattern is taken up on the next tick while standing still
    gait.set_speed(speed)
    assert gait.pattern_name == pattern
    return gait


class Clock:
    """Time as a number. Whatever takes time moves it forward; nothing waits. Hand the same one to
    everything that asks for the time: the control loop, the board driver and the stand-in for the bus."""

    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def sleep(self, s):
        self.now += max(0.0, s)


class Bench:
    """A controller on a simulated body, with a clock the test moves by hand."""

    def __init__(self, model, hw=None, clock=None):
        self.model = model
        self.hw = hw or SimHardware()
        self.c = Controller(model, self.hw)
        self.clock = clock or Clock()

    @property
    def t(self):
        return self.clock.now

    @t.setter
    def t(self, now):
        self.clock.now = now

    def run(self, seconds, intent=None, source="test"):
        """Tick for this long. If an intent is given it is sent before every tick, as a live driver would."""
        for _ in range(round(seconds / DT)):
            if intent is not None:
                self.c.submit(source, intent, self.t)
            self.c.tick(self.t)
            self.t += DT

    def until(self, done, limit_s=30.0, intent=None, source="test"):
        """Tick until done() is true. -> seconds it took. Fails the test if it never happens."""
        start = self.t
        while not done():
            assert self.t - start < limit_s, f"still waiting after {limit_s} s"
            self.run(DT, intent, source)
        return self.t - start

    def stand(self):
        self.c.command("stand")
        self.until(lambda: self.c.mode == "active")

    def events(self):
        return [name for _, name in self.c._events]


class Loop:
    """Controller.run() itself on a pretend clock: a "sleep" moves the clock, nothing waits."""

    def __init__(self, controller, start=5000.0, clock=None):
        self.c, self.clock = controller, clock or Clock(start)
        self.sleeps, self.beats = [], []

    @property
    def now(self):
        return self.clock.now

    @now.setter
    def now(self, now):
        self.clock.now = now

    def run(self, seconds, each_tick=None):
        """Let the loop run for this long. each_tick(seconds since this call) runs between ticks."""
        began, looked = self.now, [True]

        def look():
            looked[0] = True
            if each_tick:
                each_tick(self.now - began)

        def sleep(s):
            self.sleeps.append(s)
            self.now += s
            look()

        def over():
            if not looked[0]:           # that tick took longer than its turn, so the loop didn't sleep
                look()
            looked[0] = False
            return self.now - began >= seconds - 1e-9

        self.c.run(types.SimpleNamespace(is_set=over), clock=lambda: self.now, sleep=sleep,
                   beat=lambda: self.beats.append(self.now))


def support_margin(points):
    """How far inside the feet's outline the middle of the body is, in mm (negative = outside).

    points: (x, y) of every foot on the floor. The outline is their convex hull.
    """
    pts = sorted(set(points))
    if len(pts) < 3:
        return -math.inf

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    return min(cross(a, b, (0.0, 0.0)) / math.dist(a, b) for a, b in zip(hull, hull[1:] + hull[:1]))


async def read_head(stream):
    """The headers of one part of a stream, up to and including the blank line.

    Line by line: aiohttp 3.8, which Debian Bookworm packages, ends readuntil() at the first
    byte of a separator longer than one byte, so readuntil(b"\\r\\n\\r\\n") stops after one "\\r"."""
    head = b""
    while not head.endswith(b"\r\n\r\n"):
        line = await stream.readline()
        assert line, f"the stream ended in the headers: {head}"
        head += line
    return head
