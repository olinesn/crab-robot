// The driving screen itself (web/app.js), run against a stand-in browser (fake_page.js).
// The test plays the robot's end of the WebSocket and moves the clock.

import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

import { ROBOT, connectedApp, fakePad, openApp, stateMessage } from "./fake_page.js";

let page = null;
afterEach(() => { page?.close(); page = null; });

const TICK = 50;
const intents = () => page.socket.take("intent");
const commands = () => page.socket.take("cmd").map((m) => ("value" in m ? [m.name, m.value] : [m.name]));

// ---------------------------------------------------------------- connecting

test("it connects back to the robot it was loaded from and shows the link", async () => {
  page = await openApp();
  assert.equal(page.fetches[0].url, "api/info");
  assert.equal(page.sockets.length, 1);
  assert.equal(page.socket.url, "ws://robot.test:8080/ws");
  assert.equal(page.el("link").textContent, "connecting");
  assert.equal(page.el("stop").disabled, true, "nothing to press until the robot is there");

  page.socket.accept();
  page.socket.say({ t: "hello", you: "app-1", robot: ROBOT });
  page.socket.say(stateMessage());
  assert.equal(page.el("link").textContent, "connected");
  assert.equal(page.el("mode").textContent, "resting");
  assert.equal(page.el("stop").disabled, false);
  assert.match(page.el("video").src, /^video\.mjpg\?\d+$/);
});

test("nonsense from the robot is ignored", async () => {
  page = await connectedApp();
  page.socket.say("not json {");
  page.socket.say({ t: "something new" });
  page.socket.say({ t: "pong", id: 999 });
  assert.equal(page.el("link").textContent, "connected");
});

// ---------------------------------------------------------------- buttons

test("STOP acts on touch, not on release", async () => {
  page = await connectedApp({}, { mode: "active" });
  page.el("stop").fire("pointerdown");
  assert.deepEqual(commands(), [["stop"]]);
});

test("the big button stands the robot up when it rests and sits it down otherwise", async () => {
  page = await connectedApp();
  assert.equal(page.el("power").textContent, "Stand up");
  page.el("power").fire("click");
  assert.deepEqual(commands(), [["stand"]]);
  page.socket.say(stateMessage({ mode: "active" }));
  assert.equal(page.el("power").textContent, "Sit down");
  page.el("power").fire("click");
  assert.deepEqual(commands(), [["sit"]]);
});

test("the small buttons send the command written on them in the page", async () => {
  page = await connectedApp();
  const buttons = page.root.querySelectorAll("[data-cmd]");
  assert.equal(buttons.length, 7);
  for (const button of buttons) button.fire("click");
  assert.deepEqual(commands(), [["speed", "down"], ["speed", "up"], ["height", "down"], ["height", "up"],
    ["gait", "next"], ["camera_mode", "toggle"], ["center"]]);
});

test("the screen shows speed, height, gait and follow-camera as the robot reports them", async () => {
  page = await connectedApp({}, { speed: 3, stand_height: 65, gait: "ripple", camera_mode: true });
  assert.equal(page.el("speed").textContent, 3);
  assert.equal(page.el("height").textContent, 65);
  assert.equal(page.el("gait").textContent, "gait: ripple");
  assert.equal(page.el("follow").classList.contains("on"), true);
});

// ---------------------------------------------------------------- driving

test("a held key is sent twenty times a second, and letting go is sent once", async () => {
  page = await connectedApp({}, { mode: "active" });
  await page.advance(5 * TICK);
  assert.deepEqual(intents(), [], "nothing held: nothing sent");

  const down = page.key("keydown", "KeyW");
  assert.equal(down.prevented, true, "the page must not scroll or type instead");
  await page.advance(5 * TICK);
  const held = intents();
  assert.equal(held.length, 5);
  assert.deepEqual(held[0], { t: "intent", forward: 1, left: 0, turn: 0, pan: 0, tilt: 0 });

  page.key("keyup", "KeyW");
  await page.advance(5 * TICK);
  assert.deepEqual(intents(), [{ t: "intent", forward: 0, left: 0, turn: 0, pan: 0, tilt: 0 }],
    "one message saying it was let go, so the robot stops at once");
});

test("keys for buttons send their command once however long they are held", async () => {
  page = await connectedApp();
  page.key("keydown", "Space");
  page.key("keydown", "Space", { repeat: true });
  page.key("keydown", "Space", { repeat: true });
  page.key("keyup", "Space");
  page.key("keydown", "Escape");
  page.key("keydown", "KeyG");
  assert.deepEqual(commands(), [["toggle"], ["stop"], ["gait", "next"]]);
  assert.equal(page.key("keydown", "KeyZ").prevented, false, "other keys are left alone");
  assert.equal(page.key("keydown", "KeyW", { ctrlKey: true }).prevented, false, "and so are the browser's shortcuts");
  await page.advance(2 * TICK);
  assert.deepEqual(intents(), []);
});

test("keys do nothing while a dialog is open", async () => {
  page = await connectedApp();
  page.el("help").fire("click");
  assert.equal(page.el("helpbox").open, true);
  page.key("keydown", "Space");
  page.key("keydown", "KeyW");
  await page.advance(2 * TICK);
  assert.deepEqual(commands(), []);
  assert.deepEqual(intents(), []);
});

test("a thumb on the left half walks; lifting it stops", async () => {
  page = await connectedApp({}, { mode: "active" });
  const walk = page.el("walk");
  walk.fire("pointerdown", { pointerId: 7, clientX: 100, clientY: 300 });
  assert.equal(walk.classList.contains("held"), true);
  walk.fire("pointermove", { pointerId: 7, clientX: 100, clientY: 300 - 56 });       // a full push up
  walk.fire("pointermove", { pointerId: 8, clientX: 0, clientY: 900 });               // some other finger
  await page.advance(TICK);
  const [sent] = intents();
  assert.equal(sent.forward, 1);
  assert.equal(sent.left, 0);

  walk.fire("pointermove", { pointerId: 7, clientX: 100 + 500, clientY: 300 });       // far to the right
  await page.advance(TICK);
  assert.deepEqual(intents().map((m) => [m.forward, m.left]), [[0, -1]], "never more than a full push");

  walk.fire("pointerup", { pointerId: 8 });
  await page.advance(TICK);
  assert.equal(intents().length, 1, "another finger lifting changes nothing");
  walk.fire("pointerup", { pointerId: 7 });
  await page.advance(3 * TICK);
  assert.deepEqual(intents().map((m) => m.left), [0]);
  assert.equal(walk.classList.contains("held"), false);
});

test("the right half aims the head, and a cancelled touch counts as lifted", async () => {
  page = await connectedApp({}, { mode: "active" });
  const look = page.el("look");
  look.fire("pointerdown", { pointerId: 3, clientX: 500, clientY: 300 });
  look.fire("pointermove", { pointerId: 3, clientX: 500 - 56, clientY: 300 - 28 });
  await page.advance(TICK);
  const [sent] = intents();
  assert.ok(sent.pan > 0.8 && sent.tilt > 0.3, "left and a little up");
  assert.equal(sent.forward, 0);
  look.fire("pointercancel", { pointerId: 3 });        // the phone took the touch away (a call, a gesture)
  await page.advance(2 * TICK);
  assert.deepEqual(intents().map((m) => m.pan), [0]);
});

test("the turn buttons turn while held", async () => {
  page = await connectedApp({}, { mode: "active" });
  page.el("turnL").fire("pointerdown");
  await page.advance(2 * TICK);
  assert.deepEqual(intents().map((m) => m.turn), [1, 1]);
  page.el("turnR").fire("pointerdown");
  await page.advance(TICK);
  assert.deepEqual(intents().map((m) => m.turn), [0], "both at once cancel");
  page.el("turnL").fire("pointerup");
  await page.advance(TICK);
  assert.deepEqual(intents().map((m) => m.turn), [-1]);
  page.el("turnR").fire("lostpointercapture");
  await page.advance(2 * TICK);
  assert.deepEqual(intents().map((m) => m.turn), [0]);
});

test("a page that is no longer on screen lets go of everything", async () => {
  page = await connectedApp({}, { mode: "active" });
  page.key("keydown", "KeyW");
  await page.advance(2 * TICK);
  assert.equal(intents().length, 2);
  page.hide(true);                                     // the phone locked, or another app came to the front
  await page.advance(4 * TICK);
  assert.deepEqual(intents().map((m) => m.forward), [0]);
  assert.equal(page.el("video").src, undefined, "and stops asking for video");
  page.hide(false);
  await page.advance(2 * TICK);
  assert.deepEqual(intents(), [], "the key was forgotten: coming back doesn't start it walking");
  assert.match(page.el("video").src, /^video\.mjpg/);
});

test("when the link is backed up, stale stick positions are skipped but buttons still go", async () => {
  page = await connectedApp({}, { mode: "active" });
  page.key("keydown", "KeyW");
  page.socket.bufferedAmount = 50000;
  await page.advance(3 * TICK);
  assert.deepEqual(intents(), []);
  page.el("stop").fire("pointerdown");
  assert.deepEqual(commands(), [["stop"]]);
  page.socket.bufferedAmount = 0;
  await page.advance(TICK);
  assert.equal(intents().length, 1);
});

// ---------------------------------------------------------------- a game pad paired to the phone

test("a pad on the phone drives, and its buttons act once per press", async () => {
  page = await connectedApp({}, { mode: "active" });
  page.pads = [fakePad({ pressed: [0] })];             // woken with A: must not stand or sit the robot
  await page.advance(TICK);
  assert.deepEqual(commands(), []);
  page.socket.say(stateMessage({ mode: "active" }));   // the screen is redrawn as each state arrives
  assert.equal(page.el("padchip").textContent, "pad on this phone");

  page.pads = [fakePad({ axes: [0, -1, 0.5, 0], rt: 1 })];
  await page.advance(TICK);
  const [sent] = intents();
  assert.equal(sent.forward, 1);
  assert.equal(sent.turn, -1);
  assert.ok(sent.pan < -0.3);

  page.pads = [fakePad({ pressed: [0] })];
  await page.advance(3 * TICK);
  assert.deepEqual(commands(), [["toggle"]]);
  assert.equal(intents().at(-1).forward, 0);

  page.pads = [fakePad({ pressed: [1] })];
  await page.advance(TICK);
  assert.deepEqual(commands(), [["stop"]]);
});

test("B on a pad stops the robot even as the very first thing the pad does", async () => {
  page = await connectedApp({}, { mode: "active" });
  page.pads = [fakePad({ pressed: [1] })];
  await page.advance(TICK);
  assert.deepEqual(commands(), [["stop"]]);
});

test("a pad that goes out of range with its stick held stops driving after pad_quiet_s", async () => {
  page = await connectedApp({}, { mode: "active" });
  const pad = fakePad({ axes: [0, -1, 0, 0] });
  page.pads = [pad];
  await page.advance(1500);
  const walking = intents();
  assert.ok(walking.length >= 29 && walking.every((m) => m.forward === 1));
  await page.advance(1000);                            // the phone still shows the stick where it was
  const after = intents().map((m) => m.forward);
  assert.ok(after.length <= 2 && after.at(-1) === 0, `walked on too long: ${after}`);
  assert.equal(after.filter((v) => v === 0).length, 1, "let go, said once");
  pad.axes[0] = 0.01;                                  // back in range: any news from it at all
  await page.advance(TICK);
  assert.equal(intents()[0].forward, 1);
});

test("a pad that disappears altogether stops driving at once", async () => {
  page = await connectedApp({}, { mode: "active" });
  page.pads = [fakePad({ axes: [0, -1, 0, 0] })];
  await page.advance(2 * TICK);
  assert.equal(intents().length, 2);
  page.socket.say(stateMessage({ mode: "active" }));
  assert.equal(page.el("padchip").hidden, false);
  page.pads = [null];
  await page.advance(3 * TICK);
  assert.deepEqual(intents().map((m) => m.forward), [0]);
  page.socket.say(stateMessage({ mode: "active" }));
  assert.equal(page.el("padchip").hidden, true);
});

// ---------------------------------------------------------------- what the screen says

test("the status line reads as the robot's state", async () => {
  page = await connectedApp({}, { mode: "active", walk: [159.1, 0, 0], driver: "app-1" });
  assert.equal(page.el("mode").textContent, "walking 16 cm/s");
  assert.equal(page.el("driver").textContent, "you are driving");
  assert.equal(page.el("servoV").textContent, "servos 7.9 V");
  assert.equal(page.el("piV").textContent, "Pi 8.0 V");
  assert.equal(page.el("banner").hidden, true);

  page.socket.say(stateMessage({ mode: "active", walk: [0, 0, 30], driver: "app-2", pad: "Xbox Wireless Controller" }));
  assert.equal(page.el("mode").textContent, "turning");
  assert.equal(page.el("driver").textContent, "another screen is driving");
  assert.equal(page.el("driver").className, "chip warn");
  assert.equal(page.el("padchip").textContent, "pad on the robot");

  page.socket.say(stateMessage({ mode: "standing_up" }));
  assert.equal(page.el("mode").textContent, "standing up");
  assert.equal(page.el("power").textContent, "Standing up");
});

test("battery trouble, faults and a leg at its limit each get a banner", async () => {
  page = await connectedApp();
  const banner = page.el("banner");
  const battery = (servo_state, pi_state = "ok") => ({ servo: 6.7, pi: 8.0, servo_state, pi_state });

  page.socket.say(stateMessage({ battery: battery("low") }));
  assert.equal(banner.textContent, "Servo cells are getting low.");
  assert.equal(banner.classList.contains("warn"), true);
  assert.equal(page.el("servoV").className, "chip warn");

  page.socket.say(stateMessage({ battery: battery("flat") }));
  assert.match(banner.textContent, /flat/);
  assert.equal(banner.classList.contains("warn"), false, "red, not amber");

  page.socket.say(stateMessage({ battery: battery("ok", "flat") }));
  assert.match(banner.textContent, /Pi's cells are flat/);

  page.socket.say(stateMessage({ battery: battery("absent") }));
  assert.equal(page.el("servoV").textContent, "servos: no cells");

  page.socket.say(stateMessage({ battery: battery("absent", "absent") }));       // a Pi on USB power
  assert.equal(page.el("piV").textContent, "Pi: no cells", "not \"Pi off\": it is what sent this message");
  assert.equal(banner.hidden, true);

  page.socket.say(stateMessage({ battery: null }));
  assert.equal(page.el("servoV").textContent, "battery unread");

  page.socket.say(stateMessage({ fault: "OSError(121, 'Remote I/O error')" }));
  assert.match(banner.textContent, /^Fault: OSError\(121.*Servos are off/);
  assert.match(banner.textContent, /S2 off before you restart the Pi/, "a restart switches servo power back on");

  page.socket.say(stateMessage({ mode: "active", fits: false }));
  assert.equal(banner.textContent, "A leg is at the end of its reach.");

  page.socket.say(stateMessage());
  assert.equal(banner.hidden, true);
});

test("cells that can't be read get a banner that says what the robot will do about it", async () => {
  page = await connectedApp({}, { mode: "active" });
  const banner = page.el("banner");
  const chipNow = () => [page.el("servoV").textContent, page.el("servoV").className];

  page.socket.say(stateMessage({ mode: "active", battery: null }));       // not read yet: no alarm
  assert.equal(banner.hidden, true);
  assert.deepEqual(chipNow(), ["battery unread", "chip off"]);

  page.socket.say(stateMessage({ mode: "active", battery: null, unread: "sit" }));
  assert.equal(banner.textContent, "Can't read the cells' voltage, or the servos' cells came unplugged. The robot sits down if this goes on.");
  assert.equal(banner.classList.contains("warn"), false, "red, not amber");
  assert.deepEqual(chipNow(), ["battery unread", "chip bad"]);

  for (const mode of ["off", "sitting_down"]) {
    page.socket.say(stateMessage({ mode, battery: null, unread: "sit" }));
    assert.equal(banner.textContent, "Can't read the cells' voltage. The robot won't stand up until it can.");
  }

  page.socket.say(stateMessage({ mode: "active", battery: null, unread: "warn" }));         // enforce = false
  assert.equal(banner.textContent, "Can't read the cells' voltage, so nothing warns you when they run low.");
  assert.equal(banner.classList.contains("warn"), true);
  assert.deepEqual(chipNow(), ["battery unread", "chip warn"]);

  page.socket.say(stateMessage({ battery: null, unread: "sit", fault: "OSError(121, 'Remote I/O error')" }));
  assert.match(banner.textContent, /^Fault: /, "a fault comes first");

  page.socket.say(stateMessage({ mode: "active" }));
  assert.equal(banner.hidden, true, "readings are back");
});

test("camera trouble is said in place of the picture", async () => {
  page = await connectedApp({}, { camera: "none" });
  assert.equal(page.el("novideo").textContent, "No camera on this robot.");
  assert.equal(page.el("video").hidden, true);
  page.socket.say(stateMessage({ camera: "error: RuntimeError: no cameras available" }));
  assert.equal(page.el("novideo").textContent, "The camera is not working (RuntimeError: no cameras available).");
  page.socket.say(stateMessage());
  assert.equal(page.el("novideo").hidden, true);
  assert.equal(page.el("video").hidden, false);
});

test("a video stream that breaks is asked for again a little later", async () => {
  page = await connectedApp();
  const first = page.el("video").src;
  page.el("video").fire("error");
  await page.advance(4900);
  assert.equal(page.el("video").src, first);
  await page.advance(200);
  assert.notEqual(page.el("video").src, first);
});

test("news from the robot is shown and felt once; old news is not", async () => {
  page = await connectedApp({}, { events: [[4, "stood"]] });
  assert.equal(page.el("toast").hidden, true, "what happened before this screen opened is not announced");
  assert.deepEqual(page.vibrations, []);

  page.socket.say(stateMessage({ events: [[4, "stood"], [5, "stopped"]] }));
  assert.equal(page.el("toast").textContent, "Stopped. Servos are off.");
  assert.deepEqual(page.vibrations, [[200]]);

  page.socket.say(stateMessage({ events: [[4, "stood"], [5, "stopped"]] }));
  assert.equal(page.vibrations.length, 1, "the same event again is not new");
  await page.advance(4100);
  assert.equal(page.el("toast").hidden, true);

  page.socket.say(stateMessage({ events: [[5, "stopped"], [6, "something this app has never heard of"]] }));
  assert.equal(page.vibrations.length, 1);
});

test("losing the battery reading is shown and felt, and sitting down for it more so", async () => {
  page = await connectedApp({}, { mode: "active" });
  page.socket.say(stateMessage({ mode: "active", battery: null, unread: "sit", events: [[1, "battery_unread"]] }));
  assert.equal(page.el("toast").textContent, "Can't read the cells' voltage.");
  page.socket.say(stateMessage({ mode: "sitting_down", battery: null, unread: "sit",
    events: [[1, "battery_unread"], [2, "battery_lost"]] }));
  assert.equal(page.el("toast").textContent, "Still can't read the cells' voltage. Sitting down.");
  assert.equal(page.vibrations.length, 2);
  const total = (buzz) => buzz.reduce((a, b) => a + b, 0);
  assert.ok(total(page.vibrations[1]) > total(page.vibrations[0]));
});

// ---------------------------------------------------------------- losing the robot

test("a robot that goes quiet is treated as lost, and looked for again", async () => {
  page = await connectedApp({}, { mode: "active" });
  const first = page.socket;
  await page.advance(1100);
  assert.deepEqual(first.take("ping").map((m) => m.t), ["ping"], "it checks the link once a second");
  await page.advance(1500);                            // no state message for over 2.5 s
  assert.equal(first.readyState, 3, "the dead socket is closed");
  assert.equal(page.el("link").textContent, "no link");
  assert.equal(page.el("stop").disabled, true);
  await page.advance(400);
  assert.notEqual(page.socket, first, "a new connection is tried");
  page.socket.accept();
  page.socket.say({ t: "hello", you: "app-2", robot: ROBOT });
  page.socket.say(stateMessage());
  assert.equal(page.el("link").textContent, "connected");
});

test("a robot that keeps talking is never dropped, and the round trip is shown", async () => {
  page = await connectedApp();
  const robot = page.socket;
  const send = robot.send.bind(robot);
  robot.send = (text) => {
    send(text);
    const message = JSON.parse(text);                  // the robot's answer takes 12 ms to come back
    if (message.t === "ping") setTimeout(() => robot.say({ t: "pong", id: message.id }), 12);
  };
  for (let n = 0; n < 60; n += 1) {                    // six seconds
    await page.advance(100);
    robot.say(stateMessage());
  }
  assert.equal(robot.take("ping").length, 5, "one check a second");
  assert.equal(page.sockets.length, 1);
  assert.equal(page.el("link").textContent, "connected 12 ms");
});

test("with the robot switched off it just keeps trying, without reloading the page", async () => {
  page = await openApp({ reachable: false });
  for (let n = 0; n < 8; n += 1) {
    page.socket.drop();
    await page.advance(2100);
  }
  assert.ok(page.sockets.length >= 8);
  assert.equal(page.reloads, 0);
  assert.match(page.el("banner").textContent, /No link to the robot/);
});

test("a phone that can reach the robot but not open sockets reloads the page, and not in a loop", async () => {
  page = await openApp();                              // the iPhone-back-from-a-pocket case
  for (let n = 0; n < 3; n += 1) {
    assert.equal(page.reloads, 0);
    page.socket.drop();
    await page.advance(2100);
  }
  assert.equal(page.reloads, 1);
  for (let n = 0; n < 5; n += 1) {                     // it didn't help: don't keep reloading
    page.socket?.drop();
    await page.advance(2100);
  }
  assert.equal(page.reloads, 1, "at most once every half minute");
});

// ---------------------------------------------------------------- the PIN

test("a robot with a PIN asks for it before connecting", async () => {
  page = await openApp({ info: { name: "Test robot", pin: true, allowed: false }, pin: "2468" });
  assert.equal(page.sockets.length, 0, "no socket until the PIN is right");
  assert.equal(page.el("pinbox").open, true);

  page.el("pin").value = "1111";
  page.el("pinform").fire("submit");
  await page.settle();
  assert.equal(page.el("pinerror").hidden, false);
  assert.equal(page.el("pinbox").open, true);
  assert.equal(page.el("pin").value, "", "the wrong PIN is cleared");
  assert.deepEqual(JSON.parse(page.fetches.at(-1).options.body), { pin: "1111" });

  page.el("pin").value = "2468";
  page.el("pinform").fire("submit");
  await page.settle();
  assert.equal(page.el("pinbox").open, false);
  assert.equal(page.el("pinerror").hidden, true);
  assert.equal(page.sockets.length, 1);
});

test("the PIN box can't be dismissed with Escape", async () => {
  page = await openApp({ info: { name: "Test robot", pin: true, allowed: false }, pin: "2468" });
  assert.equal(page.el("pinbox").fire("cancel").prevented, true);
});

// ---------------------------------------------------------------- help

test("help warns when the phone lays the pad out in its own way", async () => {
  page = await connectedApp();
  page.pads = [fakePad({ mapping: "" })];
  await page.advance(TICK);
  page.el("help").fire("click");
  assert.equal(page.el("padnote").hidden, false);
  assert.match(page.el("padnote").textContent, /pair it with the robot instead/);
  page.el("helpbox").close();
  page.pads = [fakePad()];
  await page.advance(TICK);
  page.el("help").fire("click");
  assert.equal(page.el("padnote").hidden, true);
});
