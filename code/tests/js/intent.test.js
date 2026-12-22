// The sums that turn thumbs, keys and a game pad into what the robot is asked to do.
// Run with:  node --test tests/js/

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  DEADZONE, KEY_COMMANDS, NEUTRAL, PAD_BUTTONS, combine, driverLabel, isActive, keysIntent,
  padCommands, padIntent, pickPad, quietWatch, stick, touchIntent,
} from "../../web/intent.js";
import { fakePad } from "./fake_page.js";

const near = (a, b, slack = 1e-9) => assert.ok(Math.abs(a - b) <= slack, `${a} is not ${b}`);

test("a stick at rest, or only just off centre, asks for nothing", () => {
  assert.deepEqual(stick(0, 0), [0, 0]);
  assert.deepEqual(stick(DEADZONE, 0), [0, 0]);
  assert.deepEqual(stick(0.05, -0.05), [0, 0]);
  assert.deepEqual(stick(NaN, 0.5), [0, 0], "a broken reading counts as centred");
});

test("a stick's push is scaled so that full push is exactly 1 and the start is gentle", () => {
  near(stick(1, 0)[0], 1);
  near(stick(0, -1)[1], -1);
  near(stick(0.5 * (1 + DEADZONE), 0)[0], 0.5);
  const [x, y] = stick(1, 1);                         // the corner of a square-ish stick
  near(Math.hypot(x, y), 1);
  assert.ok(stick(DEADZONE + 0.01, 0)[0] < 0.02);
});

test("combine adds the inputs up and never passes on more than a full push", () => {
  assert.deepEqual(combine(), { ...NEUTRAL });
  assert.deepEqual(combine({ forward: 0.4 }, { forward: 0.3, left: -1 }, null, undefined),
    { forward: 0.7, left: -1, turn: 0, pan: 0, tilt: 0 });
  assert.equal(combine({ forward: 1 }, { forward: 1 }).forward, 1);
  assert.equal(combine({ turn: -5 }).turn, -1);
  assert.equal(combine({ pan: NaN, tilt: Infinity }).pan, 0);
  assert.equal(combine({ pan: NaN, tilt: Infinity }).tilt, 0);
  assert.equal(combine({ forward: 0.123456 }).forward, 0.123, "three decimals is plenty to send");
});

test("isActive tells a held stick from one let go", () => {
  assert.equal(isActive(NEUTRAL), false);
  assert.equal(isActive({ ...NEUTRAL, tilt: -0.2 }), true);
  assert.equal(isActive({ ...NEUTRAL, forward: 0.0004 }), false);
});

test("touch sticks: up on the left stick is forward, left on the right stick looks left", () => {
  assert.deepEqual(touchIntent({ x: 0, y: 1 }, { x: 0, y: 0 }, 0), { forward: 1, left: -0, turn: 0, pan: -0, tilt: 0 });
  const sideways = touchIntent({ x: 1, y: 0 }, { x: -1, y: 0.5 }, 1);
  assert.equal(sideways.left, -1, "a thumb to the right walks right");
  assert.equal(sideways.pan, 1, "a thumb to the left looks left");
  assert.equal(sideways.tilt, 0.5);
  assert.equal(sideways.turn, 1);
});

test("keys: W A S D walk, Q E turn, arrows aim", () => {
  assert.deepEqual(keysIntent(new Set()), { forward: 0, left: 0, turn: 0, pan: 0, tilt: 0 });
  assert.deepEqual(keysIntent(new Set(["KeyW", "KeyA", "KeyQ", "ArrowLeft", "ArrowUp"])),
    { forward: 1, left: 1, turn: 1, pan: 1, tilt: 1 });
  assert.deepEqual(keysIntent(new Set(["KeyS", "KeyD", "KeyE", "ArrowRight", "ArrowDown"])),
    { forward: -1, left: -1, turn: -1, pan: -1, tilt: -1 });
  assert.equal(keysIntent(new Set(["KeyW", "KeyS"])).forward, 0, "opposite keys cancel");
});

test("pad: left stick walks, right stick aims, triggers turn", () => {
  assert.deepEqual(padIntent(fakePad()), { forward: -0, left: -0, turn: 0, pan: -0, tilt: -0 });
  const forward = padIntent(fakePad({ axes: [0, -1, 0, 0] }));        // pads count up as negative
  near(forward.forward, 1);
  assert.equal(isActive({ ...forward, forward: 0 }), false, "and nothing else");
  const aim = padIntent(fakePad({ axes: [1, 0, -1, -1] }));
  near(aim.left, -1);
  assert.ok(aim.pan > 0.7 && aim.tilt > 0.7, "right stick up and to the left: look up and left");
  assert.equal(padIntent(fakePad({ lt: 1 })).turn, 1, "LT turns left");
  assert.equal(padIntent(fakePad({ rt: 0.5 })).turn, -0.5);
  assert.equal(padIntent(fakePad({ lt: 1, rt: 1 })).turn, 0);
  assert.equal(padIntent(fakePad({ lt: 0.04 })).turn, 0, "a trigger that doesn't rest at zero is not a turn");
});

test("pad with missing axes or plain-number buttons still reads as something sane", () => {
  const sparse = { axes: [0, -1], buttons: [0, 0, 0, 0, 0, 0, 1, 0] };
  const intent = padIntent(sparse);
  near(intent.forward, 1);
  assert.equal(intent.turn, 1);
  assert.equal(intent.pan, -0);
});

test("pad buttons: a press counts once, on the way down", () => {
  let seen = padCommands(fakePad(), null).pressed;
  let step = padCommands(fakePad({ pressed: [0] }), seen);
  assert.deepEqual(step.commands, [["toggle"]]);
  step = padCommands(fakePad({ pressed: [0] }), step.pressed);
  assert.deepEqual(step.commands, [], "held is not pressed again");
  step = padCommands(fakePad({ pressed: [] }), step.pressed);
  assert.deepEqual(step.commands, []);
  step = padCommands(fakePad({ pressed: [5, 13] }), step.pressed);
  assert.deepEqual(step.commands, [["speed", "up"], ["height", "down"]]);
});

test("the press that wakes a pad up does nothing, unless it is STOP", () => {
  // a browser shows a pad to a page only once a button on it is pressed
  assert.deepEqual(padCommands(fakePad({ pressed: [0] }), null).commands, [], "A must not stand the robot up");
  assert.deepEqual(padCommands(fakePad({ pressed: [9, 2, 3] }), null).commands, []);
  assert.deepEqual(padCommands(fakePad({ pressed: [1] }), null).commands, [["stop"]]);
});

test("every pad button and key maps to a command with a sensible shape", () => {
  for (const command of [...Object.values(PAD_BUTTONS), ...Object.values(KEY_COMMANDS)]) {
    assert.ok(Array.isArray(command) && command.length >= 1 && command.length <= 2);
    assert.equal(typeof command[0], "string");
  }
  assert.deepEqual(KEY_COMMANDS.Escape, ["stop"]);
  assert.deepEqual(PAD_BUTTONS[1], ["stop"]);
});

test("pickPad prefers a pad the browser lays out the standard way", () => {
  assert.equal(pickPad(null), null);
  assert.equal(pickPad([null, null]), null);
  const odd = fakePad({ index: 0, mapping: "" });
  const standard = fakePad({ index: 1 });
  assert.equal(pickPad([odd, null, standard]), standard);
  assert.equal(pickPad([odd]), odd, "an oddly labelled pad with enough sticks and buttons will do");
  assert.equal(pickPad([{ ...standard, connected: false }]), null);
  assert.equal(pickPad([{ mapping: "", connected: true, axes: [0, 0], buttons: [] }]), null, "not a game pad");
});

test("a held stick on a pad that has gone silent is taken as let go", () => {
  const watch = quietWatch(1500);
  const pad = fakePad({ axes: [0, -1, 0, 0] });
  const push = padIntent(pad);
  assert.equal(watch(pad, push, 0), push);
  assert.equal(watch(pad, push, 1500), push, "still inside the time allowed");
  assert.deepEqual(watch(pad, push, 1501), { ...NEUTRAL }, "nothing new for too long: out of range");
  assert.deepEqual(watch(pad, push, 9000), { ...NEUTRAL });
  pad.axes[0] = 0.003;                                   // the thumb shifts a hair: the pad is alive
  assert.equal(watch(pad, push, 9050), push);
});

test("a pad that keeps reporting is never cut off, and a pad at rest may stay silent", () => {
  const watch = quietWatch(1500);
  const pad = fakePad({ axes: [0, -1, 0, 0] });
  const push = padIntent(pad);
  for (let now = 0; now < 20000; now += 1000) {
    pad.timestamp = now;                                 // the browser heard from it again
    assert.equal(watch(pad, push, now), push);
    assert.equal(watch(pad, push, now + 950), push);
  }
  const resting = fakePad();
  const idle = padIntent(resting);
  const quiet = quietWatch(1500);
  assert.equal(quiet(resting, idle, 0), idle);
  assert.equal(quiet(resting, idle, 60000), idle);
  resting.axes[1] = -1;
  assert.equal(isActive(quiet(resting, padIntent(resting), 60050)), true, "and answers the moment it is used");
});

test("the quiet rule can be turned off", () => {
  const watch = quietWatch(0);
  const pad = fakePad({ axes: [0, -1, 0, 0] });
  const push = padIntent(pad);
  watch(pad, push, 0);
  assert.equal(watch(pad, push, 600000), push);
});

test("the status line says who is driving", () => {
  assert.equal(driverLabel(null, "app-1"), "");
  assert.equal(driverLabel("app-1", "app-1"), "you are driving");
  assert.equal(driverLabel("pad", "app-1"), "the robot's pad is driving");
  assert.equal(driverLabel("app-2", "app-1"), "another screen is driving");
});
