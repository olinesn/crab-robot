"""The camera stream's plumbing: newest-picture hand-off, and the camera only running while
somebody watches. No camera needed. The Pi's own camera library is replaced by a stand-in
that records what it was asked to do."""
import io
import sys
import threading
import types

import pytest

from crab import camera
from crab.camera import Camera, FrameHub, PiCamera, SimCamera


class Timers:
    """Stands in for threading.Timer: nothing fires until the test says so."""

    def __init__(self):
        self.made = []

    def __call__(self, seconds, action):
        timer = types.SimpleNamespace(seconds=seconds, action=action, cancelled=False, started=False,
                                      daemon=False)
        timer.cancel = lambda: setattr(timer, "cancelled", True)
        timer.start = lambda: setattr(timer, "started", True)
        self.made.append(timer)
        return timer

    def fire(self):
        timer = self.made[-1]
        assert timer.started and not timer.cancelled
        timer.action()


@pytest.fixture
def timers(monkeypatch):
    fake = Timers()
    monkeypatch.setattr(camera.threading, "Timer", fake)
    return fake


class Counted(Camera):
    def __init__(self, broken=False):
        super().__init__()
        self.starts = self.stops = 0
        self.broken = broken

    def _start(self):
        if self.broken:
            raise RuntimeError("no cameras available")
        self.starts += 1

    def _stop(self):
        self.stops += 1


# ---------------------------------------------------------------- the newest picture

def test_hub_hands_out_the_newest_picture_only():
    hub = FrameHub()
    assert hub.wait(0, timeout=0) == (0, None), "nothing yet"
    hub.publish(b"one")
    hub.publish(b"two")
    assert hub.wait(0, timeout=0) == (2, b"two"), "a slow viewer skips to the newest, it never queues"
    assert hub.wait(2, timeout=0) == (2, None)
    hub.publish(b"three")
    assert hub.wait(2, timeout=0) == (3, b"three")


def test_hub_wakes_a_waiting_viewer():
    hub = FrameHub()
    got = []
    viewer = threading.Thread(target=lambda: got.append(hub.wait(0, timeout=5.0)))
    viewer.start()
    hub.publish(b"picture")
    viewer.join(timeout=5.0)
    assert got == [(1, b"picture")]


# ---------------------------------------------------------------- on only while watched

def test_camera_runs_only_while_somebody_watches(timers):
    cam = Counted()
    assert cam.starts == 0, "not at start-up"
    cam.add_viewer()
    cam.add_viewer()
    assert (cam.starts, cam.viewers) == (1, 2), "one camera however many viewers"
    cam.remove_viewer()
    assert timers.made == [] and cam.stops == 0
    cam.remove_viewer()
    assert cam.stops == 0, "kept warm for a moment after the last viewer leaves"
    assert timers.made[-1].seconds == camera.LINGER_S
    timers.fire()
    assert cam.stops == 1
    cam.add_viewer()
    assert cam.starts == 2


def test_a_viewer_coming_back_in_time_keeps_it_running(timers):
    cam = Counted()
    cam.add_viewer()
    cam.remove_viewer()                     # the phone's screen locked...
    cam.add_viewer()                        # ...and came straight back
    assert timers.made[-1].cancelled
    assert (cam.starts, cam.stops) == (1, 0)


def test_a_camera_that_will_not_start_says_why_and_can_be_tried_again(timers):
    cam = Counted(broken=True)
    cam.add_viewer()
    assert cam.error == "RuntimeError: no cameras available"
    cam.remove_viewer()
    assert timers.made == [] and cam.stops == 0, "nothing to switch off"
    cam.broken = False                      # the ribbon cable is pushed home
    cam.add_viewer()
    assert cam.error is None and cam.starts == 1


def test_close_stops_it_now(timers):
    cam = Counted()
    cam.add_viewer()
    cam.remove_viewer()
    cam.close()
    assert cam.stops == 1 and timers.made[-1].cancelled
    cam.close()
    assert cam.stops == 1, "closing twice is harmless"


def test_more_leaving_than_came_does_not_go_negative(timers):
    cam = Counted()
    cam.remove_viewer()
    assert cam.viewers == 0
    cam.add_viewer()
    assert cam.viewers == 1


# ---------------------------------------------------------------- the Pi's camera

CFG = {"width": 640, "height": 480, "fps": 20, "quality": 70, "hflip": False, "vflip": True}


@pytest.fixture
def picamera2(monkeypatch):
    """A stand-in for the picamera2 and libcamera libraries that records how they are used."""
    log = types.SimpleNamespace(made=[], fail_at=None)

    class Picamera2:
        def __init__(self):
            self.calls, self.closed = [], False
            log.made.append(self)

        def create_video_configuration(self, main, controls, transform):
            return {"main": main, "controls": controls, "transform": transform}

        def configure(self, config):
            self.config = config
            if log.fail_at == "configure":
                raise RuntimeError("Camera in use")

        def start_recording(self, encoder, output):
            if log.fail_at == "start":
                raise RuntimeError("Failed to start")
            self.encoder, self.output = encoder, output
            self.calls.append("start")

        def stop_recording(self):
            self.calls.append("stop")

        def close(self):
            self.closed = True

    modules = {
        "picamera2": types.SimpleNamespace(Picamera2=Picamera2),
        "picamera2.encoders": types.SimpleNamespace(JpegEncoder=lambda q: ("jpeg", q)),
        "picamera2.outputs": types.SimpleNamespace(FileOutput=lambda writer: writer),
        "libcamera": types.SimpleNamespace(Transform=lambda hflip, vflip: ("transform", hflip, vflip)),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    return log


def test_pi_camera_is_set_up_from_the_robot_file_and_feeds_the_hub(picamera2, timers):
    cam = PiCamera(CFG)
    assert picamera2.made == [], "the camera is not opened until somebody watches"
    cam.add_viewer()
    real = picamera2.made[0]
    assert real.config == {"main": {"size": (640, 480)}, "controls": {"FrameRate": 20},
                           "transform": ("transform", 0, 1)}
    assert real.encoder == ("jpeg", 70)
    assert isinstance(real.output, io.BufferedIOBase), "what picamera2's FileOutput needs to write to"
    assert real.output.write(b"\xff\xd8 a jpeg \xff\xd9") == 12     # picamera2 hands over each finished picture
    assert cam.hub.wait(0, timeout=0) == (1, b"\xff\xd8 a jpeg \xff\xd9")

    cam.remove_viewer()
    timers.fire()
    assert real.calls == ["start", "stop"] and real.closed


@pytest.mark.parametrize("fail_at", ["configure", "start"])
def test_a_half_started_pi_camera_is_closed_so_the_next_try_can_work(picamera2, timers, fail_at):
    cam = PiCamera(CFG)
    picamera2.fail_at = fail_at
    cam.add_viewer()
    assert "RuntimeError" in cam.error
    assert picamera2.made[0].closed, "left open, it would block every later attempt"
    cam.remove_viewer()

    picamera2.fail_at = None
    cam.add_viewer()
    assert cam.error is None and picamera2.made[1].calls == ["start"]


# ---------------------------------------------------------------- the test card

def test_test_card_is_a_real_jpeg_of_the_size_asked_for():
    from PIL import Image
    card = SimCamera(CFG, head=lambda: (30.0, -10.0), clock=lambda: 12.3)
    jpeg = card.draw()
    assert jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9"
    assert Image.open(io.BytesIO(jpeg)).size == (640, 480)


def test_test_card_moves_with_the_head():
    from PIL import Image, ImageChops
    look = [0.0, 0.0]
    card = SimCamera(CFG, head=lambda: tuple(look), clock=lambda: 0.0)
    ahead = Image.open(io.BytesIO(card.draw())).convert("L")
    look[1] = 10.0                                              # look up: the horizon drops
    up = Image.open(io.BytesIO(card.draw())).convert("L")
    assert ImageChops.difference(ahead, up).getbbox() is not None

    def horizon(img):       # the row where sky meets floor, in a column clear of marks and labels
        column = [img.getpixel((100, y)) for y in range(60, img.height)]
        return 60 + max(range(1, len(column)), key=lambda i: abs(column[i] - column[i - 1]))

    assert horizon(ahead) == pytest.approx(240, abs=3)
    assert horizon(up) == pytest.approx(240 + 10 * 640 / 62, abs=3)

    look[:] = [20.0, 0.0]                                       # look left: the scene slides right
    left = Image.open(io.BytesIO(card.draw())).convert("L")
    assert ImageChops.difference(ahead, left).getbbox() is not None


def test_test_card_thread_starts_and_stops():
    card = SimCamera(dict(CFG, fps=200))
    card.add_viewer()
    number, jpeg = card.hub.wait(0, timeout=5.0)
    assert number >= 1 and jpeg[:2] == b"\xff\xd8"
    card.close()
    assert not card._thread.is_alive()
