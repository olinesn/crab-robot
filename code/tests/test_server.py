"""The web server, spoken to the way the phone app speaks to it: real HTTP and a real
WebSocket on this computer's loopback address, with a simulated robot behind it."""
import asyncio
import io
import json
import re

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from crab import server as server_module
from crab.camera import Camera, SimCamera
from crab.controller import Controller
from crab.hardware import SimHardware
from crab.intent import NEUTRAL
from crab.server import COMMANDS, WEB_DIR, Server
from helpers import Bench, read_head

NOW = 50.0      # the server's clock in these tests: it never moves


def with_server(scenario, model, camera=None, pad=None, pin=""):
    """Start the server, run `scenario(client, server, controller)` against it, shut it down."""
    async def go():
        controller = Controller(model, SimHardware())
        server = Server(controller, camera, pad, pin, clock=lambda: NOW)
        async with TestClient(TestServer(server.app())) as client:
            return await scenario(client, server, controller)
    return asyncio.run(go())


async def settled(ws):
    """Wait until the robot has dealt with everything sent so far: it answers in order."""
    await ws.send_json({"t": "ping", "id": "settled"})
    while True:
        message = await ws.receive_json(timeout=5)
        if message.get("t") == "pong" and message.get("id") == "settled":
            return


async def next_of(ws, kind):
    while True:
        message = await ws.receive_json(timeout=5)
        if message.get("t") == kind:
            return message


async def until(done, what):
    for _ in range(500):
        if done():
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"still waiting for {what}")


# ---------------------------------------------------------------- the app's files

def test_the_app_is_served_fresh_every_time(model):
    async def scenario(client, server, controller):
        page = await client.get("/")
        assert page.status == 200 and page.content_type == "text/html"
        assert page.headers["Cache-Control"] == "no-store", "a phone must never drive with a stale app"
        assert '<script type="module" src="app.js">' in await page.text()
        for path, kind in (("/app.js", "javascript"), ("/intent.js", "javascript"), ("/style.css", "text/css")):
            reply = await client.get(path)
            assert reply.status == 200 and kind in reply.content_type, path
            assert reply.headers["Cache-Control"] == "no-store"
    with_server(scenario, model)


def test_everything_the_page_refers_to_is_there(model):
    html = (WEB_DIR / "index.html").read_text()
    manifest = json.loads((WEB_DIR / "manifest.webmanifest").read_text())
    wanted = set(re.findall(r'(?:src|href)="([^"#:]+)"', html)) | {icon["src"] for icon in manifest["icons"]}
    wanted |= set(re.findall(r'from "\./([^"]+)"', (WEB_DIR / "app.js").read_text()))
    assert {"app.js", "style.css", "manifest.webmanifest", "intent.js"} <= wanted

    async def scenario(client, server, controller):
        for path in sorted(wanted):
            reply = await client.get("/" + path)
            assert reply.status == 200, path
            assert len(await reply.read()) > 100, path
    with_server(scenario, model)


def test_every_file_goes_out_behind_its_headers(model, monkeypatch):
    """Sent by the system (sendfile), a file overtook its headers on a Mac with a network filter, and no
    page loaded on a phone. No test computer has such a filter, so here any use of sendfile breaks the connection."""
    async def overtaken(loop, transport, file, offset=0, count=None, *, fallback=True):
        transport.abort()
        raise ConnectionResetError("sent with sendfile")
    monkeypatch.setattr(asyncio.base_events.BaseEventLoop, "sendfile", overtaken)

    async def scenario(client, server, controller):
        for path in ["", *sorted(p.name for p in WEB_DIR.iterdir())]:
            for headers in ({}, {"Range": "bytes=0-99"}):
                reply = await client.get(f"/{path}", headers=headers)
                assert reply.status == 200, path
                assert await reply.read() == (WEB_DIR / (path or "index.html")).read_bytes(), path
    with_server(scenario, model)


def test_files_outside_the_app_folder_are_not_served(model):
    async def scenario(client, server, controller):
        for path in ("/../crab/server.py", "/%2e%2e/crab/server.py", "/..%2fcrab%2fserver.py",
                     "/../config/freenove_big_hexapod.toml", "/nothing-here.js", "/%00", "/app.js%00",
                     "/app.js/", "/" + "a" * 5000):
            reply = await client.get(aiohttp.client.URL(path, encoded=True))
            assert reply.status in (403, 404), path
            assert "import" not in await reply.text()
    with_server(scenario, model)


# ---------------------------------------------------------------- the socket

def test_a_new_screen_is_told_who_it_is_and_what_the_robot_looks_like(model):
    async def scenario(client, server, controller):
        controller.tick(1000.0)
        first = await client.ws_connect("/ws")
        hello = await first.receive_json(timeout=5)
        assert hello["t"] == "hello" and hello["you"] == "app-1"
        assert [leg["name"] for leg in hello["robot"]["legs"]] == ["RF", "RM", "RR", "LR", "LM", "LF"]
        assert hello["robot"]["pad_quiet_s"] == model.safety["pad_quiet_s"]
        state = await next_of(first, "state")
        assert state["mode"] == "off" and state["battery"]["servo_state"] == "ok"
        assert state["pad"] is None and state["camera"] == "none"

        second = await client.ws_connect("/ws")
        assert (await second.receive_json(timeout=5))["you"] == "app-2"
    with_server(scenario, model)


def test_state_keeps_coming_ten_times_a_second(model, monkeypatch):
    monkeypatch.setattr(server_module, "STATE_EVERY_S", 0.001)       # no need to wait for real tenths
    async def scenario(client, server, controller):
        ws = await client.ws_connect("/ws")
        modes = []
        for n in range(6):
            if n == 3:
                controller.command("stand")
                controller.tick(1000.0)
                controller.tick(1000.02)
            modes.append((await next_of(ws, "state"))["mode"])
        assert modes[0] == "off" and modes[-1] == "standing_up"
    with_server(scenario, model)


def test_sticks_and_buttons_reach_the_controller(model):
    async def scenario(client, server, controller):
        ws = await client.ws_connect("/ws")
        await ws.send_json({"t": "intent", "forward": 0.6, "left": -0.2, "turn": 0, "pan": 1, "tilt": 0})
        await ws.send_json({"t": "cmd", "name": "stand"})
        await ws.send_json({"t": "cmd", "name": "speed", "value": "up"})
        await ws.send_json({"t": "cmd", "name": "height", "value": 60})
        await settled(ws)
        intent, driver = controller.mux.current(NOW)
        assert driver == "app-1"
        assert (intent.forward, intent.left, intent.pan) == (0.6, -0.2, 1.0)
        assert list(controller._commands) == [("stand", None), ("speed", "up"), ("height", 60)]
    with_server(scenario, model)


def test_every_command_the_server_lets_through_is_one_the_controller_acts_on(model):
    """COMMANDS (server) and Controller._do must not drift apart."""
    import inspect
    handled = set(re.findall(r'name == "(\w+)"', inspect.getsource(Controller._do)))
    assert handled == COMMANDS


def test_rubbish_is_ignored_and_the_link_stays_up(model):
    async def scenario(client, server, controller):
        ws = await client.ws_connect("/ws")
        await ws.send_str("not json at all {")
        await ws.send_str("[1, 2, 3]")
        await ws.send_str('"just a string"')
        await ws.send_bytes(b"\x00\x01\x02")
        await ws.send_json({"t": "cmd", "name": "format_the_sd_card"})
        await ws.send_json({"t": "cmd"})
        await ws.send_json({"t": "who knows"})
        await ws.send_json({"no": "type"})
        await ws.send_json({"t": "intent", "forward": "fast", "left": None, "turn": [1], "pan": 99, "tilt": -99})
        await settled(ws)
        assert list(controller._commands) == []
        intent, driver = controller.mux.current(NOW)
        assert (intent.forward, intent.left, intent.turn, intent.pan, intent.tilt) == (0, 0, 0, 1.0, -1.0)
    with_server(scenario, model)


def test_no_message_can_fault_a_standing_robot(model):
    # Found by fuzzing. A whole number too big for a float is good JSON; as a speed it raised inside
    # the control loop, which lets go of the servos: one message dropped a standing robot.
    huge = "1" + "0" * 400
    bench = Bench(model)
    bench.stand()

    async def scenario(client, server, controller):
        server.controller, server.clock = bench.c, lambda: bench.t
        ws = await client.ws_connect("/ws")
        for text in ('{"t": "cmd", "name": "speed", "value": %s}' % huge,
                     '{"t": "cmd", "name": "height", "value": -%s}' % huge,
                     '{"t": "intent", "forward": %s, "pan_to": -%s}' % (huge, huge),
                     '{"t": "cmd", "name": ["stand"]}', '{"t": "cmd", "name": {"stop": 1}}',
                     '{"t": "ping", "id": %s}' % huge, "[" * 4000, '{"t": ' * 600):
            await ws.send_str(text)
            await settled(ws)                      # and the sender is not cut off
            bench.run(0.1)
        assert (bench.c.mode, bench.c.fault) == ("active", None)

        await ws.send_str('{"t": "cmd", "name": "stop", "value": %s}' % huge)
        await settled(ws)
        bench.run(0.02)
        assert bench.c.mode == "off", "STOP counts whatever comes with it"
    with_server(scenario, model)


def test_a_message_far_too_big_ends_the_connection(model):
    async def scenario(client, server, controller):
        ws = await client.ws_connect("/ws")
        await ws.receive_json(timeout=5)
        await ws.send_str(json.dumps({"t": "intent", "junk": "x" * 20000}))
        while True:
            message = await ws.receive(timeout=5)
            if message.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSING):
                break
        await until(lambda: not server._sockets, "the server to let go of the socket")
    with_server(scenario, model)


def test_a_screen_that_disconnects_stops_driving_at_once(model):
    async def scenario(client, server, controller):
        ws = await client.ws_connect("/ws")
        await ws.send_json({"t": "intent", "forward": 1})
        await settled(ws)
        assert controller.mux.current(NOW)[1] == "app-1"
        await ws.close()
        await until(lambda: not server._sockets, "the server to notice")
        assert controller.mux.current(NOW) == (NEUTRAL, None), "no waiting for the deadman time"
    with_server(scenario, model)


def test_a_page_on_another_site_cannot_open_the_socket(model):
    async def scenario(client, server, controller):
        with pytest.raises(aiohttp.WSServerHandshakeError) as refused:
            await client.ws_connect("/ws", headers={"Origin": "http://example.com"})
        assert refused.value.status == 403
        with pytest.raises(aiohttp.WSServerHandshakeError) as refused:
            await client.ws_connect("/ws", headers={"Origin": "http://[no-address"})
        assert refused.value.status == 403
        own = f"http://{client.host}:{client.port}"
        ws = await client.ws_connect("/ws", headers={"Origin": own})
        assert (await ws.receive_json(timeout=5))["t"] == "hello"
    with_server(scenario, model)


def test_pad_and_camera_trouble_show_in_the_state(model):
    class Pad:
        connected = "Xbox Wireless Controller"

    class Broken(Camera):
        def _start(self):
            raise RuntimeError("no cameras available")

    async def scenario(client, server, controller):
        ws = await client.ws_connect("/ws")
        assert (await next_of(ws, "state"))["camera"] == "ok", "not tried yet: nobody has asked for video"
        video = await client.get("/video.mjpg")
        assert video.status == 200
        assert await video.read() == b"", "the stream ends at once instead of hanging"
        state = await next_of(ws, "state")
        while state["camera"] == "ok":
            state = await next_of(ws, "state")
        assert state["camera"] == "error: RuntimeError: no cameras available"
        assert state["pad"] == "Xbox Wireless Controller"
    with_server(scenario, model, camera=Broken(), pad=Pad())


@pytest.mark.parametrize("name", ["evil.example", "evil.example.", "robot.local.evil.example", "local.evil.example", "[::1"])
def test_a_site_that_points_its_own_name_at_the_robot_gets_nothing(model, name):
    # Its page loads from its own server, then its name is changed to the robot's address. To the browser
    # the robot is then that same site, so Origin and Host agree, and the page could read the answers.
    async def scenario(client, server, controller):
        site = {"Host": f"{name}:{client.port}", "Origin": f"http://{name}:{client.port}"}
        with pytest.raises(aiohttp.WSServerHandshakeError) as refused:
            await client.ws_connect("/ws", headers=site)
        assert refused.value.status == 403
        for path in ("/", "/app.js", "/api/info", "/video.mjpg"):
            assert (await client.get(path, headers=site)).status == 403, path
        assert (await client.post("/api/login", json={"pin": "2468"}, headers=site)).status == 403
    with_server(scenario, model, camera=Camera())


@pytest.mark.parametrize("name", ["crab.local", "CRAB.local", "crab.local.", "crab", "localhost", "192.168.1.20",
                                  "[fe80::1]", "crab.lan", "crab.home.arpa"])
def test_the_robots_own_names_and_addresses_all_work(model, name):
    async def scenario(client, server, controller):
        for host in (name, f"{name}:{client.port}"):         # port 80 is left out
            ws = await client.ws_connect("/ws", headers={"Host": host, "Origin": f"http://{host}"})
            assert (await ws.receive_json(timeout=5))["t"] == "hello"
            await ws.close()
            assert (await client.get("/", headers={"Host": host})).status == 200
    with_server(scenario, model)


def test_over_https_any_name_works_that_the_certificate_has(model, monkeypatch):
    # There the browser itself refuses a site whose name isn't in the robot's certificate.
    monkeypatch.setattr(web.BaseRequest, "secure", property(lambda self: True))

    async def scenario(client, server, controller):
        ws = await client.ws_connect("/ws", headers={"Host": "crab.example.org", "Origin": "https://crab.example.org"})
        assert (await ws.receive_json(timeout=5))["t"] == "hello"
        with pytest.raises(aiohttp.WSServerHandshakeError):
            await client.ws_connect("/ws", headers={"Host": "crab.example.org", "Origin": "https://evil.example"})
    with_server(scenario, model)


def test_a_program_that_names_no_host_is_no_browser_and_gets_in(model):
    async def scenario(client, server, controller):
        reader, writer = await asyncio.open_connection("127.0.0.1", client.port)
        writer.write(b"GET /api/info HTTP/1.0\r\n\r\n")
        reply = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        assert b" 200 " in reply.splitlines()[0]
    with_server(scenario, model)


# ---------------------------------------------------------------- the PIN

def test_with_a_pin_nothing_but_the_app_itself_is_open(model, monkeypatch):
    monkeypatch.setattr(server_module, "WRONG_PIN_DELAY_S", 0.0)

    async def scenario(client, server, controller):
        assert (await client.get("/")).status == 200, "the page must load to be able to ask for the PIN"
        assert await (await client.get("/api/info")).json() == {"name": model.name, "pin": True, "allowed": False}
        with pytest.raises(aiohttp.WSServerHandshakeError) as refused:
            await client.ws_connect("/ws")
        assert refused.value.status == 401
        assert (await client.get("/video.mjpg")).status == 401

        for wrong in ({"pin": "0000"}, {"pin": ""}, {"pin": 2468.5}, {}, ["2468"], "2468"):
            assert (await client.post("/api/login", json=wrong)).status == 403, wrong
        assert (await client.post("/api/login", data=b"not json")).status == 403
        assert (await (await client.get("/api/info")).json())["allowed"] is False

        good = await client.post("/api/login", json={"pin": "2468"})
        assert good.status == 200
        cookie = good.cookies["crab_session"]
        assert cookie["httponly"] and cookie["samesite"] == "Strict"
        assert (await (await client.get("/api/info")).json())["allowed"] is True
        ws = await client.ws_connect("/ws")
        assert (await ws.receive_json(timeout=5))["t"] == "hello"

        # a made-up cookie is no good
        async with aiohttp.ClientSession(cookies={"crab_session": "guess"}) as stranger:
            url = client.make_url("/api/info")
            assert (await (await stranger.get(url)).json())["allowed"] is False
    with_server(scenario, model, camera=Camera(), pin="2468")


def test_a_wrong_pin_is_answered_slowly(model, monkeypatch):
    slept = []
    real_sleep = asyncio.sleep

    async def sleep(seconds):
        slept.append(seconds)
        await real_sleep(0)

    monkeypatch.setattr(server_module.asyncio, "sleep", sleep)

    async def scenario(client, server, controller):
        assert (await client.post("/api/login", json={"pin": "1111"})).status == 403
        assert server_module.WRONG_PIN_DELAY_S in slept and server_module.WRONG_PIN_DELAY_S >= 1.0
    with_server(scenario, model, pin="2468")


def test_a_phone_that_gave_the_pin_is_still_let_in_after_the_program_restarts(model, monkeypatch):
    monkeypatch.setattr(server_module, "WRONG_PIN_DELAY_S", 0.0)

    async def give_the_pin(client, server, controller):
        good = await client.post("/api/login", json={"pin": "2468"})
        assert good.status == 200
        return good.cookies[server_module.COOKIE].value

    cookie = with_server(give_the_pin, model, pin="2468")
    assert "2468" not in cookie, "the PIN itself must not sit in the phone's cookie"

    async def come_back(client, server, controller, cookie=cookie):
        info = await client.get("/api/info", cookies={server_module.COOKIE: cookie})
        return (await info.json())["allowed"]

    # each with_server() is a newly started program, as after a reboot or a battery swap
    assert with_server(come_back, model, pin="2468") is True, "the phone had to give the PIN again"
    assert with_server(come_back, model, pin="1357") is False, "changing the PIN must end the old access"

    async def guess(client, server, controller):
        return await come_back(client, server, controller, cookie="0" * len(cookie))

    assert with_server(guess, model, pin="2468") is False


def right_cookie(pin):
    return Server(None, pin=pin)._pass          # it is worked out from the PIN alone, so a guesser can make it too


async def let_in(client, cookie, **headers):
    info = await client.get("/api/info", cookies={server_module.COOKIE: cookie}, headers=headers)
    return (await info.json())["allowed"]


def test_many_guesses_at_once_from_one_device_are_judged_one_at_a_time(model, monkeypatch):
    monkeypatch.setattr(server_module, "WRONG_PIN_DELAY_S", 0.2)

    async def scenario(client, server, controller):
        async def guess(pin):
            return (await client.post("/api/login", json={"pin": pin})).status

        start = asyncio.get_running_loop().time()
        answers = await asyncio.gather(*(guess(f"{n:04d}") for n in range(30)), guess("2468"))
        took = asyncio.get_running_loop().time() - start
        assert 200 not in answers, "the right PIN was among 31 sent at once, and got in"
        judged = answers.count(403)
        assert judged >= 1 and answers.count(429) == 31 - judged, "the rest are turned away unread"
        assert took >= judged * 0.2 - 0.02, f"{judged} PINs judged in {took:.2f} s"
        assert await guess("2468") == 200, "afterwards the right PIN works as ever"
    with_server(scenario, model, pin="2468")


def test_guessing_the_cookie_is_as_slow_as_guessing_the_pin(model, monkeypatch):
    monkeypatch.setattr(server_module, "WRONG_PIN_DELAY_S", 0.3)

    async def scenario(client, server, controller):
        assert await let_in(client, "0" * 64) is False
        assert await let_in(client, right_cookie("2468")) is False, "a second guess within the delay is not looked at"
        with pytest.raises(aiohttp.WSServerHandshakeError) as refused:
            await client.ws_connect("/ws", headers={"Cookie": f"{server_module.COOKIE}={right_cookie('2468')}"})
        assert refused.value.status == 401, "nor on the socket"
        assert (await client.get("/video.mjpg", cookies={server_module.COOKIE: right_cookie("2468")})).status == 401
        await asyncio.sleep(0.35)
        assert await let_in(client, right_cookie("2468")) is True
    with_server(scenario, model, camera=Camera(), pin="2468")


def test_a_phone_with_an_outdated_cookie_gets_in_with_the_new_pin(model, monkeypatch):
    # The page asks /api/info first, with the old cookie. That is a wrong guess, but the PIN typed next must work.
    monkeypatch.setattr(server_module, "WRONG_PIN_DELAY_S", 0.2)

    async def scenario(client, server, controller):
        client.session.cookie_jar.update_cookies({server_module.COOKIE: right_cookie("1357")})
        assert (await (await client.get("/api/info")).json())["allowed"] is False
        good = await client.post("/api/login", json={"pin": "2468"})
        assert good.status == 200
        assert await let_in(client, good.cookies[server_module.COOKIE].value) is True, "and at once"
    with_server(scenario, model, pin="2468")


def test_someone_else_guessing_does_not_lock_the_owner_out(model, monkeypatch):
    monkeypatch.setattr(web.BaseRequest, "remote", property(lambda self: self.headers.get("X-Pretend-From", "guesser")))

    async def scenario(client, server, controller):
        guesses = [asyncio.ensure_future(client.post("/api/login", json={"pin": f"{n:04d}"})) for n in range(20)]
        await let_in(client, "0" * 64)
        await asyncio.sleep(0.05)
        assert await let_in(client, right_cookie("2468"), **{"X-Pretend-From": "the owner's phone"}) is True
        async with asyncio.timeout(0.5):
            new = await client.post("/api/login", json={"pin": "2468"}, headers={"X-Pretend-From": "a new phone"})
        assert new.status == 200
        for guess in guesses:
            guess.cancel()
        await asyncio.gather(*guesses, return_exceptions=True)
    with_server(scenario, model, pin="2468")


@pytest.mark.parametrize("origin", ["http://evil.example", "null"])
def test_a_site_open_on_the_owners_phone_cannot_lock_that_phone_out(model, origin):
    # Such a page can't read the answers, but it can send: its wrong PINs come from the phone's own address.
    async def scenario(client, server, controller):
        async with asyncio.timeout(0.9):                # turned away at once, not after a wrong PIN's wait
            for _ in range(20):
                reply = await client.post("/api/login", data='{"pin": "0000"}',
                                          headers={"Origin": origin, "Content-Type": "text/plain"})
                assert reply.status == 403
        assert await let_in(client, right_cookie("2468")) is True
        async with asyncio.timeout(0.5):
            own = await client.post("/api/login", json={"pin": "2468"},
                                    headers={"Origin": f"http://{client.host}:{client.port}"})
        assert own.status == 200, "and the app itself can still give the PIN"
    with_server(scenario, model, pin="2468")


def test_the_list_of_guessers_does_not_grow_for_ever(model):
    async def scenario(client, server, controller):
        for n in range(5000):
            server._guessed(f"device {n}", -100.0)       # long ago
        assert len(server._next_guess) <= 1001
    with_server(scenario, model, pin="2468")


@pytest.mark.parametrize("body, kind", [
    (b'{"pin": "\\ud800"}', "application/json"),
    (b'{"pin": "0000"}', "application/json; charset=nonsense"),
    (b"[" * 100_000, "application/json"),
], ids=["half an emoji", "an unknown charset", "brackets inside each other"])
def test_an_odd_login_is_a_wrong_pin_like_any_other(model, monkeypatch, body, kind):
    monkeypatch.setattr(server_module, "WRONG_PIN_DELAY_S", 0.1)

    async def scenario(client, server, controller):
        start = asyncio.get_running_loop().time()
        reply = await client.post("/api/login", data=body, headers={"Content-Type": kind})
        assert reply.status == 403 and asyncio.get_running_loop().time() - start >= 0.09
    with_server(scenario, model, pin="2468")


def test_an_odd_cookie_is_a_wrong_one_like_any_other(model):
    async def scenario(client, server, controller):
        reader, writer = await asyncio.open_connection("127.0.0.1", client.port)
        writer.write(b"GET /api/info HTTP/1.1\r\nHost: robot\r\nConnection: close\r\nCookie: crab_session=\xff\xfe\r\n\r\n")
        reply = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        assert reply.startswith(b"HTTP/1.1 200") and b'"allowed": false' in reply
    with_server(scenario, model, pin="2468")


def test_without_a_pin_login_is_refused_and_everything_is_open(model, monkeypatch):
    monkeypatch.setattr(server_module, "WRONG_PIN_DELAY_S", 0.0)

    async def scenario(client, server, controller):
        assert await (await client.get("/api/info")).json() == {"name": model.name, "pin": False, "allowed": True}
        assert (await client.post("/api/login", json={"pin": ""})).status == 403
    with_server(scenario, model)


# ---------------------------------------------------------------- video

class HandFed(Camera):
    """A camera whose pictures the test supplies."""
    started = stopped = 0

    def _start(self):
        self.started += 1

    def _stop(self):
        self.stopped += 1


async def read_part(stream):
    """One picture out of the stream, checking the framing a browser's <img> relies on."""
    head = await asyncio.wait_for(read_head(stream), 5)
    assert head.startswith(b"--frame\r\nContent-Type: image/jpeg\r\n"), head
    length = int(re.search(rb"Content-Length: (\d+)", head).group(1))
    body = await asyncio.wait_for(stream.readexactly(length), 5)
    assert await asyncio.wait_for(stream.readexactly(2), 5) == b"\r\n"
    return body


def test_video_is_a_stream_of_whole_jpegs_newest_first(model):
    camera = HandFed()

    async def scenario(client, server, controller):
        camera.hub.publish(b"\xff\xd8 old \xff\xd9")
        camera.hub.publish(b"\xff\xd8 newest \xff\xd9")
        video = await client.get("/video.mjpg")
        assert video.status == 200
        assert video.headers["Content-Type"] == "multipart/x-mixed-replace; boundary=frame"
        assert await read_part(video.content) == b"\xff\xd8 newest \xff\xd9"
        assert (camera.viewers, camera.started) == (1, 1)
        camera.hub.publish(b"\xff\xd8 next \xff\xd9")
        assert await read_part(video.content) == b"\xff\xd8 next \xff\xd9"

        second = await client.get("/video.mjpg")
        assert await read_part(second.content) == b"\xff\xd8 next \xff\xd9", "a late viewer starts with the newest"
        assert (camera.viewers, camera.started) == (2, 1)

        video.close()
        second.close()
        for n in range(200):                    # a viewer's leaving shows when the next picture can't be sent
            camera.hub.publish(b"\xff\xd8 %d \xff\xd9" % n)
            if camera.viewers == 0:
                break
            await asyncio.sleep(0.01)
        assert camera.viewers == 0
        camera.close()
    with_server(scenario, model, camera=camera)


def test_the_drawn_test_card_streams_as_pictures_a_browser_can_show(model, monkeypatch):
    from PIL import Image
    monkeypatch.setattr(server_module, "FRAME_WAIT_S", 0.05)
    cfg = dict(model.cfg["camera"], fps=100)
    camera = SimCamera(cfg, head=lambda: (15.0, 5.0))

    async def scenario(client, server, controller):
        video = await client.get("/video.mjpg")
        for _ in range(3):
            picture = Image.open(io.BytesIO(await read_part(video.content)))
            assert picture.format == "JPEG" and picture.size == (cfg["width"], cfg["height"])
        video.close()
        camera.close()
    with_server(scenario, model, camera=camera)


def test_no_camera_is_said_plainly(model):
    async def scenario(client, server, controller):
        reply = await client.get("/video.mjpg")
        assert reply.status == 503 and "no camera" in await reply.text()
    with_server(scenario, model)


# ---------------------------------------------------------------- stopping

def test_stopping_the_program_hangs_up_on_every_screen_at_once(model, monkeypatch):
    monkeypatch.setattr(server_module, "FRAME_WAIT_S", 0.05)     # a second, on the robot
    camera = HandFed()

    async def scenario(client, server, controller):
        ws = await client.ws_connect("/ws")
        await ws.receive_json(timeout=5)
        video = await client.get("/video.mjpg")
        await server._hang_up(None)             # what aiohttp calls when the program is told to stop
        while True:
            message = await ws.receive(timeout=5)
            if message.type == aiohttp.WSMsgType.CLOSE:
                assert message.data == 1001, "going away"
                break
            assert message.type == aiohttp.WSMsgType.TEXT
        assert await asyncio.wait_for(video.read(), 5) == b"", "and the video stream ends at its next check"
        camera.close()
    with_server(scenario, model, camera=camera)
