"""The robot's web server: it hands the phone its app, carries the app's commands to the
controller, and streams the camera.

  GET  /              the app (the files in ../web)
  GET  /ws            WebSocket, JSON text messages:
                        app -> robot   {"t":"intent","forward":0.6,"left":0,"turn":0,"pan":0,"tilt":0}
                                       {"t":"cmd","name":"toggle"}  {"t":"cmd","name":"speed","value":"up"}
                                       {"t":"ping","id":7}
                        robot -> app   {"t":"hello", ...}  once, with the robot's shape
                                       {"t":"state", ...}  ten times a second (controller._snapshot)
                                       {"t":"pong","id":7}
  GET  /video.mjpg    the camera, as a stream of JPEGs that an <img> tag can show
  GET  /api/info      does this robot want a PIN, and has this browser given it
  POST /api/login     {"pin":"1234"}

Any program that speaks the /ws messages can drive the robot: that is the whole interface.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import mimetypes
import queue
import socket
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import WSMsgType, web

from .intent import Intent, is_number

log = logging.getLogger("crab.server")

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
STATE_EVERY_S = 0.1
WRONG_PIN_DELAY_S = 1.0     # one PIN or cookie is judged per this long from each device: all million PINs take 11 days
GUESSES_WAITING = 5         # a device with this many PINs waiting to be judged gets no more in
FRAME_WAIT_S = 1.0          # how long a video viewer waits for a picture before checking it is still wanted
VIEWER_STUCK_S = 10.0       # a video viewer that takes nothing in for this long is given up: out of range, or frozen
VIDEO_QUEUE_BYTES = 128 * 1024      # what may wait to be sent to one viewer. Linux allows megabytes: seconds of old
                            # pictures for a slow phone, and so long to drain that it would seem stuck
HANG_UP_S = 2.0             # stopping: connections still open after this are cut. The robot sits down only afterwards
FILE_TYPES = mimetypes.MimeTypes()       # Python's own list: some computers' own lists call JavaScript plain text
COOKIE = "crab_session"
PASS_ROUNDS = 100_000       # work spent turning the PIN into the cookie, so the cookie does not hand out the PIN
# Names that only a home network can give out: nobody on the internet can own one of these. A single word can't be owned either.
HOME_ENDINGS = (".local", ".localhost", ".lan", ".home", ".home.arpa", ".internal", ".localdomain")
COMMANDS = {"stand", "sit", "toggle", "stop", "speed", "height", "gait", "camera_mode", "center", "beep"}


class Server:
    def __init__(self, controller, camera=None, pad=None, pin="", clock=time.monotonic):
        self.controller, self.camera, self.pad = controller, camera, pad
        self.pin = str(pin or "")
        self.clock = clock
        # What a phone that gave the PIN carries from then on. It is worked out from the PIN, not
        # made up afresh, so the phone is still let in after the program restarts (a reboot, a
        # battery swap), and a changed PIN ends every old access. Over plain http it keeps other
        # people's browsers out; it is not a lock against someone listening on the Wi-Fi.
        self._pass = (hashlib.pbkdf2_hmac("sha256", self.pin.encode(), b"crab robot app", PASS_ROUNDS).hex()
                      if self.pin else "")
        self._next_guess = {}       # address -> when (the loop's time) its next PIN or cookie may be judged
        self._clients = 0
        self._sockets = set()
        self._closing = False
        # Switching the camera on or off takes up to 0.4 s, and one with a loose cable can hang. Every screen's
        # STOP comes through this server's one loop, so the camera is switched in a thread of its own.
        self._camera_switch = _InTurn("camera-switch")

    def app(self):
        app = web.Application(middlewares=[_only_by_its_own_name])
        app.router.add_get("/ws", self.ws)
        app.router.add_get("/video.mjpg", self.video)
        app.router.add_get("/api/info", self.info)
        app.router.add_post("/api/login", self.login)
        app.router.add_get("/{name:[^/]*}", self.file)
        app.on_response_prepare.append(_no_store)
        app.on_shutdown.append(self._hang_up)
        return app

    async def _hang_up(self, app):
        """The program is stopping: end every open connection, or stopping waits a minute for them."""
        self._closing = True
        for ws in list(self._sockets):
            await _go_away(ws)

    # ---------------------------------------------------------------- who may connect

    def _allowed(self, request):
        given = request.cookies.get(COOKIE)
        if not self.pin or given is None:
            return not self.pin
        # The cookie of any PIN can be worked out at home, so a wrong one is a guess like a wrong PIN.
        now = asyncio.get_running_loop().time()
        if now < self._next_guess.get(request.remote, now):
            return False                        # not even looked at
        if _same(given, self._pass):
            return True
        self._guessed(request.remote, now)
        return False

    def _guessed(self, address, when):
        """A guess from this address is judged at that time: the next one has to wait. This goes by address,
        so that somebody guessing doesn't lock out everybody else. A guesser with many addresses gets
        further, but could as well listen in: over plain http the PIN itself can be read from the air."""
        if len(self._next_guess) > 1000:
            now = asyncio.get_running_loop().time()
            self._next_guess = {a: t for a, t in self._next_guess.items() if t > now}
        self._next_guess[address] = when + WRONG_PIN_DELAY_S

    @staticmethod
    def _same_site(request):
        """A web page on some other site must not be able to open a socket to the robot, or guess its PIN.
        Browsers always say which page is asking (Origin); other programs don't send it."""
        origin = request.headers.get("Origin")
        try:
            return origin is None or urlsplit(origin).netloc == request.host
        except ValueError:                      # not an address at all
            return False

    async def info(self, request):
        return web.json_response({"name": self.controller.model.name, "pin": bool(self.pin),
                                  "allowed": self._allowed(request)})

    async def login(self, request):
        if not self._same_site(request):        # or a page open on the owner's phone could keep that phone waiting
            raise web.HTTPForbidden(text="this page is not from the robot")
        try:
            given = str((await request.json()).get("pin", ""))
        except (ValueError, AttributeError, LookupError, RecursionError):     # not JSON, or not as the app sends it
            given = ""
        now = asyncio.get_running_loop().time()
        turn = max(now, self._next_guess.get(request.remote, now))
        if turn - now > GUESSES_WAITING * WRONG_PIN_DELAY_S:
            raise web.HTTPTooManyRequests(text="too many wrong PINs: wait a few seconds")
        self._guessed(request.remote, turn)
        await asyncio.sleep(turn - now)
        if not self.pin or not _same(given, self.pin):
            await asyncio.sleep(WRONG_PIN_DELAY_S)
            raise web.HTTPForbidden(text="wrong PIN")
        self._next_guess.pop(request.remote, None)      # the app comes back with its cookie at once
        response = web.json_response({"allowed": True})
        response.set_cookie(COOKIE, self._pass, max_age=365 * 86400, httponly=True, samesite="Strict")
        return response

    # ---------------------------------------------------------------- the app's files

    async def file(self, request):
        """One of the app's files. Not with aiohttp's own FileResponse: that has the system send the file
        (sendfile), and on a Mac with a network filter the file then overtakes its own headers."""
        name = request.match_info["name"] or "index.html"
        data = await asyncio.get_running_loop().run_in_executor(None, _app_file, name)
        if data is None:
            raise web.HTTPNotFound()
        return web.Response(body=data, content_type=FILE_TYPES.guess_type(name)[0] or "application/octet-stream")

    # ---------------------------------------------------------------- commands and state

    async def ws(self, request):
        if not self._same_site(request):
            raise web.HTTPForbidden(text="cross-site request")
        if not self._allowed(request):
            raise web.HTTPUnauthorized(text="PIN needed")
        # compress=False: the messages are tiny, and uncompressed frames go out whole, which is
        # what lets the state sender and the pong below share one socket safely.
        ws = web.WebSocketResponse(heartbeat=5.0, max_msg_size=4096, compress=False, timeout=2.0)
        await ws.prepare(request)
        self._clients += 1
        source = f"app-{self._clients}"
        log.info("%s connected from %s", source, request.remote)
        await ws.send_json({"t": "hello", "you": source, "robot": self.controller.describe()})
        self._sockets.add(ws)
        sender = asyncio.ensure_future(self._send_state(ws))
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                data = _read(msg.data)
                kind = data.get("t")
                if kind == "intent":
                    self.controller.submit(source, Intent.from_message(data), self.clock())
                elif kind == "cmd":
                    name = data.get("name")
                    if isinstance(name, str) and name in COMMANDS:      # STOP counts whatever comes with it
                        self.controller.command(name, _plain(data.get("value")))
                elif kind == "ping":
                    await ws.send_json({"t": "pong", "id": _plain(data.get("id"))})
        finally:
            sender.cancel()
            self._sockets.discard(ws)
            self.controller.drop(source)
            log.info("%s disconnected", source)
        if self._closing:
            # _hang_up woke this handler, and returning now would let aiohttp close the socket
            # itself. 3.8 (Debian Bookworm) does that before _hang_up can say why.
            await _go_away(ws)
        return ws

    async def _send_state(self, ws):
        try:
            while not ws.closed:
                state = dict(self.controller.telemetry())
                state["pad"] = self.pad.connected if self.pad else None
                state["camera"] = self._camera_state()
                await ws.send_json(state)
                await asyncio.sleep(STATE_EVERY_S)
        except (ConnectionError, RuntimeError, asyncio.CancelledError):
            pass

    def _camera_state(self):
        if self.camera is None:
            return "none"
        return f"error: {self.camera.error}" if self.camera.error else "ok"

    # ---------------------------------------------------------------- video

    async def video(self, request):
        if not self._allowed(request):
            raise web.HTTPUnauthorized(text="PIN needed")
        if self.camera is None:
            raise web.HTTPServiceUnavailable(text="this robot has no camera set up")
        response = web.StreamResponse(headers={"Content-Type": "multipart/x-mixed-replace; boundary=frame"})
        await response.prepare(request)
        if _connected(request):
            request.transport.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, VIDEO_QUEUE_BYTES)
        loop = asyncio.get_running_loop()
        started = self._camera_switch.submit(self.camera.add_viewer)
        try:
            while not started.done() and not self._closing and _connected(request):
                await asyncio.sleep(0.02)
            number = 0
            while not self.camera.error and not self._closing and _connected(request):
                number, jpeg = await loop.run_in_executor(None, self.camera.hub.wait, number, FRAME_WAIT_S)
                if jpeg is not None:
                    await asyncio.wait_for(
                        response.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                       + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n"), VIEWER_STUCK_S)
        except asyncio.TimeoutError:
            log.info("a video viewer at %s stopped taking pictures: hung up", request.remote)
            if _connected(request):
                request.transport.abort()       # what is still waiting to be sent would never leave
        except (ConnectionError, asyncio.CancelledError):
            pass                                # the viewer went away
        finally:
            self._camera_switch.submit(self.camera.remove_viewer)      # after add_viewer, even if that still runs
        return response


@web.middleware
async def _only_by_its_own_name(request, handler):
    """Refuse a browser that came here under somebody else's name.

    The owner of a website can make its name point at the robot after the page has loaded. The browser
    then takes the robot for that same site, and lets the page drive it and read its answers. Over https
    the browser prevents this itself, because the robot's certificate doesn't have that name."""
    if not request.secure and not _is_own_name(request.headers.get("Host")):
        raise web.HTTPForbidden(text="Open the robot by its .local name or its address (such as http://192.168.1.20).")
    return await handler(request)


def _is_own_name(host):
    if not host:
        return True                             # browsers always say which name they were given
    try:
        name = (urlsplit("//" + host).hostname or "").rstrip(".")
        if "." not in name and ":" not in name or name.endswith(HOME_ENDINGS):
            return True
        ipaddress.ip_address(name.split("%")[0])
        return True
    except ValueError:
        return False


def _app_file(name):
    """What is in this file of the app. None if the app's folder has no file of that name."""
    # looked up among the folder's own names, so that no name can lead out of the folder
    path = next((p for p in WEB_DIR.iterdir() if p.name == name and p.is_file()), None)
    return path.read_bytes() if path else None


def _same(given, secret):
    """Compare without giving away, by the time it takes, how much of it was right."""
    return hmac.compare_digest(given.encode(errors="surrogatepass"), secret.encode())


class _InTurn:
    """Runs what it is given in one thread, in order. A ThreadPoolExecutor does that too, but Python
    waits for its threads before it exits: a camera that hangs would keep the program from ending."""

    def __init__(self, name):
        self._name = name
        self._todo = queue.SimpleQueue()
        self._thread = None

    def submit(self, work):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name=self._name, daemon=True)
            self._thread.start()
        done = Future()
        self._todo.put((work, done))
        return done

    def _run(self):
        while True:
            work, done = self._todo.get()
            try:
                done.set_result(work())
            except Exception as e:
                done.set_exception(e)


def _connected(request):
    """False once the other end has hung up. A handler isn't told: without asking, it only finds out
    when it next sends something."""
    return request.transport is not None and not request.transport.is_closing()


def _read(text):
    """One message -> the dict in it, or an empty one if it isn't JSON or isn't a dict."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):        # RecursionError: thousands of brackets inside each other
        return {}
    return data if isinstance(data, dict) else {}


def _plain(value):
    """A value as the control loop can take it: text, true, false or a usable number. Anything else
    becomes None: it could fault the loop, and a fault lets a standing robot drop."""
    return value if isinstance(value, (str, bool)) or is_number(value) else None


async def _go_away(ws):
    """Close a screen's socket, saying that the robot is shutting down."""
    await ws.close(code=1001, message=b"robot shutting down")


async def _no_store(request, response):
    """Phones cache hard. The app is tiny and comes from the robot itself, so always fetch it fresh."""
    response.headers.setdefault("Cache-Control", "no-store")


async def serve(server, host, port, stop, ssl_context=None):
    """Run the web server until `stop` (an asyncio.Event) is set."""
    runner = web.AppRunner(server.app(), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, host, port, ssl_context=ssl_context).start()
    try:
        await stop.wait()
    finally:
        # A phone that dropped off the Wi-Fi would hold this up for minutes, with the robot still standing.
        cleanup = asyncio.ensure_future(runner.cleanup())
        await asyncio.wait([cleanup], timeout=HANG_UP_S)
        if not cleanup.done():
            for connection in runner.server.connections:
                if connection.transport is not None:
                    connection.transport.abort()
        await cleanup
