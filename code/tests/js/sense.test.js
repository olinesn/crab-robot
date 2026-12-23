// The two lines that show what the robot's sensors say: tilt and distance ahead. ../../../sensors.md has
// the two tables these tests go through, "What the owner sees" and "From the message to the screen".

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, test } from "node:test";

import { WEB, connectedApp, stateMessage } from "./fake_page.js";

let page = null;
afterEach(() => { page?.close(); page = null; });

/** What the two lines read for this `sense` entry. null: the line is hidden. */
function lines(sense, more = {}) {
  page.socket.say(stateMessage({ sense, ...more }));
  return ["tiltline", "rangeline"].map((id) => (page.el(id).hidden ? null : page.el(id).textContent));
}
const tilt = (...angles) => lines({ tilt: angles })[0];
const range = (value, head = [0, 0]) => lines({ range: value }, { head })[1];

test("the tilt line says which way the robot leans, in whole degrees", async () => {
  page = await connectedApp();
  assert.equal(tilt(2.1, -0.8), "tilt ↓2° ←1°", "nose down, left side down");
  assert.equal(tilt(-2.1, 0.8), "tilt ↑2° →1°", "nose up, right side down");
  assert.equal(tilt(0.4, -0.3), "tilt level");
  assert.equal(tilt(-2, -1), "tilt ↑2° ←1°");
  assert.equal(tilt(0.99, -0.99), "tilt level", "both under 1 degree");
  assert.equal(tilt(1, 0), "tilt ↓1°", "no arrow for an angle that rounds to nothing");
  assert.equal(tilt(0.2, -31.4), "tilt ←31°");
  assert.equal(lines({ tilt: null })[0], "tilt –", "switched on, no usable reading");
});

test("the distance line says how near, that nothing was heard, or that there is no reading", async () => {
  page = await connectedApp();
  assert.equal(range(["ok", 43.2]), "ahead 43 cm");
  assert.equal(range(["ok", 118.2]), "ahead 1.2 m");
  assert.equal(range(["ok", 99.4]), "ahead 99 cm");
  assert.equal(range(["ok", 99.6]), "ahead 1.0 m", "never \"100 cm\"");
  assert.equal(range(["no_echo", 300]), "ahead no echo");
  assert.equal(range(null), "ahead –");
});

test("with the head turned or tilted more than 15 degrees it is not ahead of the robot", async () => {
  page = await connectedApp();
  for (const head of [[16, 0], [-16, 0], [0, 16], [0, -16], [90, 40]]) {
    assert.equal(range(["ok", 43.2], head), "head sees 43 cm");
    assert.equal(range(["no_echo", 300], head), "head sees no echo");
    assert.equal(range(null, head), "head sees –");
  }
  for (const head of [[15, 0], [-15, 15], [0, -15]]) assert.equal(range(["ok", 43.2], head), "ahead 43 cm");
});

test("a line is hidden when its sensor is off, when the program is older, and when the link is lost", async () => {
  page = await connectedApp();
  assert.deepEqual(lines(null), [null, null], "both switched off");
  assert.deepEqual(lines(undefined), [null, null], "a program from before the sensors sends no such entry");
  assert.deepEqual(lines({ tilt: [0, 0] }), ["tilt level", null]);
  assert.deepEqual(lines({ range: ["ok", 20] }), [null, "ahead 20 cm"]);
  assert.deepEqual(lines({ tilt: [0, 0], range: null }), ["tilt level", "ahead –"]);
  page.socket.drop();
  assert.equal(page.el("tiltline").hidden && page.el("rangeline").hidden, true, "an old reading is worse than none");
});

test("a reading in a form this page doesn't know never stops the rest of the screen", async () => {
  page = await connectedApp();
  assert.deepEqual(lines({ tilt: "steep", range: "far" }), ["tilt –", "ahead –"]);
  assert.deepEqual(lines({ tilt: [0, 0], range: ["something new", 3], legs: [1] }), ["tilt level", "ahead –"]);
  page.socket.say(stateMessage({ sense: { range: ["ok", 5] }, head: undefined, mode: "active" }));
  assert.equal(page.el("mode").textContent, "standing");
  assert.equal(page.el("stop").disabled, false);
});

// ---------------------------------------------------------------- nothing else moves

const READINGS = [null, undefined, {}, { tilt: null, range: null }, { tilt: [0, 0], range: ["ok", 5] },
  { tilt: [-88, -179], range: ["no_echo", 300] }, { tilt: [12.3, 4.5] }, { range: ["ok", 288] }];

test("a reading changes nothing on the screen but its own line", async () => {
  page = await connectedApp();
  const own = new Set([page.el("tiltline"), page.el("rangeline")]);
  const others = page.root.everything().filter((el) => !own.has(el));
  assert.ok(others.includes(page.el("stop")));
  const look = () => JSON.stringify(others.map((el) => [el.id, el.hidden, el.className, el.textContent, el.disabled,
    Object.entries(el.style)]));
  lines(null);
  const before = look();
  for (const sense of READINGS) {
    lines(sense);
    assert.equal(look(), before, JSON.stringify(sense));
  }
});

test("the lines take no room from anything else: STOP is in the same place for every reading", async () => {
  // There is no layout in this stand-in browser, so this checks what makes it so in a real one: the box is
  // out of the page's flow and outside the two bars whose height places everything, and has a fixed size.
  page = await connectedApp();
  const box = page.el("sense");
  assert.equal(box.parent.id, "app");
  assert.deepEqual(box.kids.map((el) => el.id), ["tiltline", "rangeline"]);
  const css = readFileSync(path.join(WEB, "style.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const rule = (selector) => {
    const at = css.indexOf(`\n${selector} {`);
    assert.notEqual(at, -1, selector);
    return Object.fromEntries(css.slice(css.indexOf("{", at) + 1, css.indexOf("}", at)).split(";")
      .map((line) => line.split(":").map((part) => part.trim())).filter((pair) => pair.length === 2));
  };
  for (const selector of ["#sense", "#sense p"]) {
    const { position, width, height } = rule(selector);
    assert.equal(position, "absolute", selector);
    assert.match(`${width} ${height}`, /^\d+px \d+px$/, selector);
  }
  assert.equal(rule("#sense p")["white-space"], "nowrap");
  assert.equal(rule("#sense p").overflow, "hidden");
  assert.equal(rule("#sense")["pointer-events"], "none", "a thumb that lands on them still steers");
  assert.notEqual(rule("#tiltline").top, rule("#rangeline").top, "each has its own place, also alone");
});
