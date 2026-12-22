"""The head camera as a stream of JPEG pictures for the phone app.

The camera only runs while somebody is watching: it starts with the first viewer and stops a
few seconds after the last one leaves. Every viewer is sent the newest picture; a slow phone
skips pictures and never falls behind.

PiCamera is the real one (the kit's OV5647 through picamera2). SimCamera draws a moving
test card for --sim, with the head's pan and tilt marked on it so the right stick can be
checked without a robot.
"""
from __future__ import annotations

import io
import logging
import threading
import time

log = logging.getLogger("crab.camera")

LINGER_S = 5.0     # keep the camera running this long after the last viewer leaves


class FrameHub:
    """Holds the newest picture; any number of viewers wait here for the next one."""

    def __init__(self):
        self._changed = threading.Condition()
        self._jpeg = None
        self._seq = 0

    def publish(self, jpeg):
        with self._changed:
            self._jpeg, self._seq = jpeg, self._seq + 1
            self._changed.notify_all()

    def wait(self, after, timeout=2.0):
        """Block until there is a picture newer than number `after`. -> (number, jpeg or None)."""
        with self._changed:
            self._changed.wait_for(lambda: self._seq > after, timeout)
            return (self._seq, self._jpeg) if self._seq > after else (after, None)


class Camera:
    """Counts viewers and turns the source on and off. Subclasses supply _start and _stop."""

    def __init__(self):
        self.hub = FrameHub()
        self.viewers = 0
        self.error = None            # why the camera isn't working, as text
        self._lock = threading.Lock()
        self._running = False
        self._off_timer = None

    def add_viewer(self):
        with self._lock:
            self.viewers += 1
            if self._off_timer:
                self._off_timer.cancel()
                self._off_timer = None
            if not self._running:
                try:
                    self._start()
                    self._running, self.error = True, None
                except Exception as e:      # no camera, wrong cable, another program has it
                    self.error = f"{type(e).__name__}: {e}"
                    log.warning("camera did not start: %s", self.error)

    def remove_viewer(self):
        with self._lock:
            self.viewers = max(0, self.viewers - 1)
            if self.viewers == 0 and self._running and not self._off_timer:
                self._off_timer = threading.Timer(LINGER_S, self._linger_over)
                self._off_timer.daemon = True
                self._off_timer.start()

    def _linger_over(self):
        with self._lock:
            self._off_timer = None
            if self.viewers == 0 and self._running:
                self._halt()

    def close(self):
        with self._lock:
            if self._off_timer:
                self._off_timer.cancel()
                self._off_timer = None
            if self._running:
                self._halt()

    def _halt(self):
        try:
            self._stop()
        except Exception:
            log.exception("camera did not stop cleanly")
        self._running = False

    def _start(self):
        raise NotImplementedError

    def _stop(self):
        raise NotImplementedError


class _HubWriter(io.BufferedIOBase):
    """picamera2 writes each finished JPEG to a file-like object: this one hands it to the hub."""

    def __init__(self, hub):
        self.hub = hub

    def write(self, buf):
        self.hub.publish(bytes(buf))
        return len(buf)


class PiCamera(Camera):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self._cam = None

    def _start(self):
        from libcamera import Transform
        from picamera2 import Picamera2
        from picamera2.encoders import JpegEncoder      # software JPEG: the Pi 5 has no hardware one
        from picamera2.outputs import FileOutput
        c = self.cfg
        cam = Picamera2()
        try:
            cam.configure(cam.create_video_configuration(
                main={"size": (c["width"], c["height"])},
                controls={"FrameRate": c["fps"]},
                transform=Transform(hflip=int(c["hflip"]), vflip=int(c["vflip"]))))
            cam.start_recording(JpegEncoder(q=c["quality"]), FileOutput(_HubWriter(self.hub)))
        except Exception:
            cam.close()         # or the half-started camera stays "in use" and no later try can work
            raise
        self._cam = cam

    def _stop(self):
        cam, self._cam = self._cam, None
        if cam is not None:
            try:
                cam.stop_recording()
            finally:
                cam.close()


class SimCamera(Camera):
    """A drawn test card instead of a camera, for --sim. Needs Pillow."""

    def __init__(self, cfg, head=lambda: (0.0, 0.0), clock=time.monotonic):
        super().__init__()
        from PIL import Image, ImageDraw, ImageFont    # fails here, at start-up, if Pillow is missing
        self._pil = (Image, ImageDraw)
        try:
            self._font = ImageFont.load_default(size=18)
        except TypeError:                    # Pillow older than 10.1 only has its small font
            self._font = ImageFont.load_default()
        self.cfg, self.head, self.clock = cfg, head, clock
        self._thread = None
        self._quit = threading.Event()

    def _start(self):
        self._quit.clear()
        self._thread = threading.Thread(target=self._draw_loop, name="test-card", daemon=True)
        self._thread.start()

    def _stop(self):
        self._quit.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _draw_loop(self):
        while not self._quit.is_set():
            self.hub.publish(self.draw())
            self._quit.wait(1.0 / self.cfg["fps"])

    def draw(self):
        """One picture: a horizon and compass marks that move with the head, as a camera's view would."""
        Image, ImageDraw = self._pil
        w, h = self.cfg["width"], self.cfg["height"]
        pan, tilt = self.head()                       # degrees; + = left, + = up
        px_per_deg = w / 62.0                         # the kit camera sees about 62 degrees across
        img = Image.new("RGB", (w, h), (28, 36, 48))
        d = ImageDraw.Draw(img)
        horizon = h / 2 + tilt * px_per_deg           # looking up pushes the horizon down the picture
        d.rectangle([0, max(0, min(h, horizon)), w, h], fill=(58, 52, 44))
        d.line([0, horizon, w, horizon], fill=(230, 230, 230), width=2)
        for bearing in range(-180, 181, 10):          # marks every 10 degrees; 0 = straight ahead
            x = w / 2 + (pan - bearing) * px_per_deg  # looking left slides the scene to the right
            if -40 <= x <= w + 40:
                tall = 22 if bearing % 30 == 0 else 10
                d.line([x, horizon - tall, x, horizon + tall], fill=(230, 230, 230), width=2)
                if bearing % 30 == 0:
                    d.text((x - 12, horizon - tall - 24), f"{bearing:+d}", fill=(255, 200, 90), font=self._font)
        d.line([w / 2 - 12, h / 2, w / 2 + 12, h / 2], fill=(90, 220, 120), width=2)
        d.line([w / 2, h / 2 - 12, w / 2, h / 2 + 12], fill=(90, 220, 120), width=2)
        d.text((10, 10), f"TEST CARD (no camera)   pan {pan:+.0f}   tilt {tilt:+.0f}   {self.clock() % 100:4.1f} s",
               fill=(255, 255, 255), font=self._font)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=self.cfg["quality"])
        return out.getvalue()
