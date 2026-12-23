"""Screens that got stuck: the phone went out of range or its computer froze, so the connection is still
open and takes no more data. They must not hold up stopping, nor keep the camera on.

These run crab.server.serve(), as the program does, and not aiohttp's TestServer. TestServer ends a
request when its connection closes; the server on the robot doesn't, so TestServer hides such faults."""
import asyncio
import selectors
import socket
import subprocess
import sys
import threading

import aiohttp
import pytest

from crab import camera as camera_module
from crab import server as server_module
from crab.camera import Camera
from crab.controller import Controller
from crab.hardware import SimHardware
from crab.model import CODE_DIR
from crab.server import Server, serve

SPEED = 20                  # the loop's clock runs this many times faster than a real one
A_FEW_SECONDS = 10.0        # design.md: "The program is stopped ... sits down, then servos off: a few seconds"


class FastSelector(selectors.DefaultSelector):
    def select(self, timeout=None):
        return super().select(timeout / SPEED if timeout and timeout > 0 else timeout)


class FastLoop(asyncio.SelectorEventLoop):
    """A real event loop on a clock that runs SPEED times too fast: a minute's wait takes 3 s."""

    def __init__(self):
        super().__init__(FastSelector())

    def time(self):
        return super().time() * SPEED


class Pictures(Camera):
    """A camera whose pictures the test supplies."""
    stops = 0

    def _start(self):
        pass

    def _stop(self):
        self.stops += 1


@pytest.fixture
def running(model, monkeypatch):
    """running(scenario): start the server and run `scenario(port, stop, serving, server)` against it."""
    monkeypatch.setattr(server_module, "FRAME_WAIT_S", server_module.FRAME_WAIT_S / SPEED)    # these two wait
    monkeypatch.setattr(camera_module, "LINGER_S", camera_module.LINGER_S / SPEED)            # in threads

    def run(scenario, camera=None):
        async def go():
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            server, stop = Server(Controller(model, SimHardware()), camera), asyncio.Event()
            serving = asyncio.ensure_future(serve(server, "127.0.0.1", port, stop))
            _, probe = await connect(port)
            probe.close()
            try:
                return await scenario(port, stop, serving, server)
            finally:
                stop.set()
                await asyncio.wait([serving], timeout=400)
                if camera:
                    camera.close()
        with asyncio.Runner(loop_factory=FastLoop) as runner:
            return runner.run(go())
    return run


async def connect(port):
    for _ in range(200):
        phone = socket.socket()
        phone.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 64 * 1024)     # so little gets lost to sight in it
        phone.setblocking(False)
        try:
            await asyncio.get_running_loop().sock_connect(phone, ("127.0.0.1", port))
            return await asyncio.open_connection(sock=phone, limit=1024)
        except OSError:
            phone.close()
            await asyncio.sleep(0.01 * SPEED)
    raise AssertionError("the server did not come up")


async def an_open_page(ws):
    """Do what the app's page does all the time: read what the robot sends, and ping it. The server hangs up on a
    screen it hasn't heard from for 7.5 s, which on this clock is under 0.4 s of real time."""
    async for message in ws:
        if message.json()["t"] == "state":
            await ws.send_json({"t": "ping", "id": 1})


async def until(done, what, limit_s=60.0):
    """-> the seconds it took."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    while not done():
        assert loop.time() - start < limit_s, f"still waiting for {what} after {limit_s:g} s"
        await asyncio.sleep(0.1)
    return loop.time() - start


async def film(camera, size):
    """Twenty pictures a second, each with its number in it."""
    number = 0
    while True:
        camera.hub.publish(b"\xff\xd8 picture %08d " % number + bytes(size) + b"\xff\xd9")
        number += 1
        await asyncio.sleep(0.05)


async def frozen_viewer(port, camera):
    """Ask for the video and take none of it in."""
    _, phone = await connect(port)
    phone.transport.pause_reading()
    phone.write(b"GET /video.mjpg HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
    await until(lambda: camera.viewers, "the video request")
    return phone


async def next_number(reader):
    """The number in the next picture the viewer gets."""
    await reader.readuntil(b" picture ")
    number = int(await reader.readexactly(8))
    await reader.readexactly(20_000)
    return number


async def time_to_stop(stop, serving):
    loop = asyncio.get_running_loop()
    told = loop.time()
    stop.set()                               # systemctl stop, Ctrl+C, the Pi shutting down
    await asyncio.wait([serving], timeout=300)
    return loop.time() - told


def test_a_frozen_viewer_does_not_hold_up_stopping(running):
    camera = Pictures()

    async def scenario(port, stop, serving, _):
        phone = await frozen_viewer(port, camera)
        filming = asyncio.ensure_future(film(camera, 400_000))
        await asyncio.sleep(3.0)             # pictures pile up until the link takes no more
        took = await time_to_stop(stop, serving)
        filming.cancel()
        phone.transport.abort()
        return took
    assert running(scenario, camera) < A_FEW_SECONDS, "the robot is only told to sit down after this"


def test_a_script_that_never_reads_does_not_hold_up_stopping(running, monkeypatch):
    monkeypatch.setattr(server_module, "STATE_EVERY_S", 0.001 * SPEED)     # fill the link in seconds, not minutes

    async def scenario(port, stop, serving, server):
        sent, telemetry = [], server.controller.telemetry
        server.controller.telemetry = lambda: sent.append(1) or telemetry()
        async with aiohttp.ClientSession() as session:
            ws = await session.ws_connect(f"http://127.0.0.1:{port}/ws")

            async def steer():
                while not ws.closed:
                    await ws.send_json({"t": "intent", "forward": 1})
                    await asyncio.sleep(0.2)

            steering = asyncio.ensure_future(steer())
            before = -1
            while len(sent) != before:       # until the robot's messages have nowhere left to go
                before = len(sent)
                await asyncio.sleep(0.2 * SPEED)
            assert before > 10
            steering.cancel()                # out of range: nothing more comes, and no goodbye either
            await asyncio.sleep(1.0)
            took = await time_to_stop(stop, serving)
            ws._response.close()
            return took
    assert running(scenario) < A_FEW_SECONDS


def test_a_login_that_was_cut_off_half_way_does_not_hold_up_stopping(running):
    async def scenario(port, stop, serving, _):
        _, phone = await connect(port)
        phone.write(b"POST /api/login HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 20\r\n\r\n{\"pin\"")
        await asyncio.sleep(1.0)
        took = await time_to_stop(stop, serving)
        phone.transport.abort()
        return took
    assert running(scenario) < A_FEW_SECONDS


def test_a_viewer_who_takes_no_more_pictures_is_given_up(running):
    camera = Pictures()

    async def scenario(port, *_):
        phone = await frozen_viewer(port, camera)
        filming = asyncio.ensure_future(film(camera, 100_000))
        await until(lambda: camera.viewers == 0, "the viewer to be given up", limit_s=30)
        await until(lambda: camera.stops, "the camera to go off")
        filming.cancel()
        phone.transport.abort()
    running(scenario, camera)


def test_a_slow_viewer_keeps_the_video_and_sees_what_is_there_now(running):
    camera = Pictures()

    async def scenario(port, *_):
        reader, phone = await connect(port)
        phone.write(b"GET /video.mjpg HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        filming = asyncio.ensure_future(film(camera, 20_000))
        for _ in range(8):
            phone.transport.pause_reading()          # nothing gets through for a good while, then it does
            await asyncio.sleep(5.0)                 # 100 pictures, 2 MB
            now, late = int(camera.hub.wait(0)[1].split()[2]), 0
            phone.transport.resume_reading()
            while await next_number(reader) < now:
                late += 1
            assert late <= 50, "old pictures it had to sit through first: 88 without a limit on what may queue up"
        assert camera.viewers == 1
        filming.cancel()
        phone.transport.abort()
    running(scenario, camera)


def test_a_viewer_who_leaves_is_noticed_even_when_no_pictures_come(running):
    # A camera whose cable worked loose gives no pictures and no error. Only the last viewer leaving
    # and the next one coming starts it afresh.
    camera = Pictures()

    async def scenario(port, *_):
        reader, phone = await connect(port)
        phone.write(b"GET /video.mjpg HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        await until(lambda: camera.viewers, "the video request")
        camera.hub.publish(b"\xff\xd8 the last picture \xff\xd9")
        await reader.readuntil(b"the last picture")
        assert camera.viewers == 1
        phone.close()                                # the phone closes the page
        await until(lambda: camera.viewers == 0, "the viewer to be missed", limit_s=10)
        await until(lambda: camera.stops, "the camera to go off")
    running(scenario, camera)


class SlowToSwitch(Pictures):
    """A camera that takes its time to start or to stop: until `go_on`, or 3 real seconds if that never comes."""

    def __init__(self, slow_to):
        super().__init__()
        self.slow_to, self.busy, self.go_on, self.in_time = slow_to, threading.Event(), threading.Event(), None

    def _slowly(self, what):
        if what == self.slow_to:
            self.busy.set()
            in_time = self.go_on.wait(3)
            if self.in_time is None:                 # the first switch is the one that counts: a later one, when
                self.in_time = in_time               # everything ends, finds go_on set

    def _start(self):
        self._slowly("start")

    def _stop(self):
        super()._stop()
        self._slowly("stop")


async def ask_for_video(port):
    reader, phone = await connect(port)
    phone.write(b"GET /video.mjpg HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
    return reader, phone


@pytest.mark.parametrize("slow_to", ["start", "stop"])
def test_stop_works_while_the_camera_is_busy_with_someone_else(running, slow_to):
    camera = SlowToSwitch(slow_to)

    async def scenario(port, stop, serving, server):
        server.controller.command = lambda name, value=None: name == "stop" and camera.go_on.set()
        async with aiohttp.ClientSession() as session:
            ws = await session.ws_connect(f"http://127.0.0.1:{port}/ws")
            page = asyncio.ensure_future(an_open_page(ws))
            _, phone = await ask_for_video(port)
            if slow_to == "stop":
                await until(lambda: camera.viewers, "the video request")
                phone.close()                        # the camera goes off a little later...
            await until(camera.busy.is_set, "the camera")
            if slow_to == "stop":
                _, phone = await ask_for_video(port)     # ...and someone wants it back just then
                await asyncio.sleep(8.0)                 # by now the server has hung up on a silent screen
            await ws.send_json({"t": "cmd", "name": "stop"})
            await until(lambda: camera.in_time is not None, "the camera to be done")
            phone.close()
            page.cancel()
    running(scenario, camera)
    assert camera.in_time, "STOP was not even read until the camera was done"


def test_a_viewer_who_leaves_while_the_camera_starts_is_not_counted(running):
    camera = SlowToSwitch("start")

    async def scenario(port, *_):
        _, phone = await ask_for_video(port)
        await until(camera.busy.is_set, "the camera")
        phone.close()
        await asyncio.sleep(1.0)
        camera.go_on.set()
        await until(lambda: camera.stops, "the camera to go off again", limit_s=20)
        assert camera.viewers == 0
    running(scenario, camera)


def test_stopping_does_not_wait_for_a_camera_that_hangs(running):
    camera = SlowToSwitch("start")

    async def scenario(port, stop, serving, _):
        _, phone = await ask_for_video(port)
        await until(camera.busy.is_set, "the camera")
        took = await time_to_stop(stop, serving)
        camera.go_on.set()
        phone.close()
        return took
    assert running(scenario, camera) < A_FEW_SECONDS


def test_a_camera_that_hangs_does_not_keep_the_program_from_ending():
    # Python waits for ordinary threads before it exits, and for this one that would be for ever.
    hung = "import threading; from crab.server import Server; Server(None)._camera_switch.submit(threading.Event().wait)"
    assert subprocess.run([sys.executable, "-c", hung], cwd=CODE_DIR, timeout=10).returncode == 0
