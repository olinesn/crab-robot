// What the screen shows of the robot's sensors: tilt and distance ahead, as two lines, an artificial horizon and a
// sight. ../../../sensors.md has the tables these tests go through, "What the owner sees" and "From the message to
// the screen".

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

// ---------------------------------------------------------------- the horizon and the sight

/** The dial for this tilt: null when hidden, "empty", or how far its line is turned (degrees, + = clockwise) and
    lowered (+ = down). */
function horizon(...angles) {
  page.socket.say(stateMessage({ sense: { tilt: angles[0] === null ? null : angles } }));
  const level = page.el("level");
  if (level.hidden) return null;
  if (level.classList.contains("empty")) return "empty";
  const [, turned, lowered] = page.el("horizon").style.transform.match(/^rotate\((.+)deg\) translate\(0px, (.+)px\)$/);
  return [Number(turned), Number(lowered)];
}

test("the horizon moves as the camera's picture does when the robot leans", async () => {
  page = await connectedApp();
  assert.deepEqual(horizon(0, 0), [0, 0]);
  const [, noseDown] = horizon(5, 0);
  assert.ok(noseDown < 0, "nose down: more ground to see, so the line climbs");
  assert.deepEqual(horizon(-5, 0), [0, -noseDown], "nose up: it sinks as far");
  assert.deepEqual(horizon(0, 12), [-12, 0], "right side down: the line turns the other way, by the same angle");
  assert.deepEqual(horizon(0, -12), [12, 0]);
});

test("however far it leans, some of the horizon stays in the dial", async () => {
  page = await connectedApp();
  const dial = 46;                                      // the radius drawn in index.html
  for (const pitch of [-90, -40, 40, 90]) assert.ok(Math.abs(horizon(pitch, 0)[1]) < dial, `${pitch}`);
});

test("without a usable tilt the dial is an empty ring, and with the sensor off it is gone", async () => {
  page = await connectedApp();
  assert.equal(horizon(null), "empty", "not even the robot's own mark: that alone would look level");
  assert.deepEqual(horizon(3, 0).length, 2, "and it comes back");
  lines({ range: ["ok", 20] });
  assert.equal(page.el("level").hidden, true);
  lines(null);
  assert.equal(page.el("level").hidden, true);
});

/** How far the two brackets are from the middle for this distance; "none" without brackets, null with no sight. */
function sight(range, more = {}) {
  page.socket.say(stateMessage({ sense: { range }, ...more }));
  if (page.el("sight").hidden) return null;
  const [left, right] = ["nearL", "nearR"].map((id) => page.el(id));
  assert.equal(left.style.visibility, right.style.visibility);
  if (left.style.visibility === "hidden") return "none";
  const [l, r] = [left, right].map((el) => Number(el.style.transform.match(/^translate\((.+)px, 0px\)$/)[1]));
  assert.equal(l, -r, "the same on both sides");
  return r;
}

test("the brackets close in as the thing in front gets nearer, and stop at the marks for 1 m and 3 m", async () => {
  page = await connectedApp();
  const apart = [2, 20, 43, 100, 200, 300].map((cm) => sight(["ok", cm]));
  assert.deepEqual(apart, [...apart].sort((a, b) => a - b));
  assert.equal(new Set(apart).size, apart.length);
  assert.ok(apart[0] > 7, "they never touch the dot in the middle");
  const drawn = page.root.querySelectorAll(".marks")[0].attrs.d;
  assert.ok(drawn.includes(`M${Math.round(sight(["ok", 100]))} `) && drawn.includes(`M${Math.round(sight(["ok", 300]))} `), drawn);
  assert.equal(sight(["ok", 450]), sight(["ok", 300]), "beyond the last mark they stay on it");
});

test("no echo shows no brackets, because wide open would look like a clear way", async () => {
  page = await connectedApp();
  assert.equal(sight(["no_echo", 300]), "none");
  assert.ok(sight(["ok", 50]) > 0, "and they come back");
});

test("the sight is gone without a reading, without a picture and without a link", async () => {
  page = await connectedApp();
  assert.equal(sight(null), null);
  assert.equal(sight(undefined), null);
  assert.equal(sight("far"), null);
  assert.equal(sight(["ok", 50], { camera: "none" }), null, "it marks a place in the picture");
  assert.equal(sight(["ok", 50], { camera: "error: no camera" }), null);
  assert.ok(sight(["ok", 50]) > 0);
  page.socket.drop();
  assert.equal(page.el("sight").hidden && page.el("level").hidden, true);
});

// ---------------------------------------------------------------- nothing else moves

const READINGS = [null, undefined, {}, { tilt: null, range: null }, { tilt: [0, 0], range: ["ok", 5] },
  { tilt: [-88, -179], range: ["no_echo", 300] }, { tilt: [12.3, 4.5] }, { range: ["ok", 288] }];

test("a reading changes nothing on the screen but its own lines and pictures", async () => {
  page = await connectedApp();
  const own = new Set(["sense", "sight"].flatMap((id) => [page.el(id), ...page.el(id).everything()]));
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

test("they take no room from anything else: STOP is in the same place for every reading", async () => {
  // There is no layout in this stand-in browser, so this checks what makes it so in a real one: the boxes are
  // out of the page's flow and outside the two bars whose height places everything, and have a fixed size.
  page = await connectedApp();
  assert.equal(page.el("sense").parent.id, "app");
  assert.equal(page.el("sight").parent.id, "app");
  assert.deepEqual(page.el("sense").kids.map((el) => el.id), ["tiltline", "rangeline", "level"]);
  const css = readFileSync(path.join(WEB, "style.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const rule = (selector) => {
    const at = css.indexOf(`\n${selector} {`);
    assert.notEqual(at, -1, selector);
    return Object.fromEntries(css.slice(css.indexOf("{", at) + 1, css.indexOf("}", at)).split(";")
      .map((line) => line.split(":").map((part) => part.trim())).filter((pair) => pair.length === 2));
  };
  for (const selector of ["#sense", "#sense p", "#level", "#sight"]) {
    const { position, width, height } = rule(selector);
    assert.equal(position, "absolute", selector);
    assert.match(`${width} ${height}`, /^\d+px \d+px$/, selector);
  }
  for (const [, selector, size] of css.matchAll(/(#(?:sense|level|sight)(?: p)?) \{[^}]*?\s(?:width|height): ([^;]+);/g)) {
    // where the shape of the screen decides, that is fixed too: what the box holds has no say in it
    assert.match(size, /^(\d+px|clamp\(\d+px, calc\(\d+vw - \d+px\), \d+px\))$/, `${selector}, on every shape of screen`);
  }
  assert.equal(rule("#sense p")["white-space"], "nowrap");
  assert.equal(rule("#sense p").overflow, "hidden");
  for (const box of ["#sense", "#sight"]) assert.equal(rule(box)["pointer-events"], "none", "a thumb on them still steers");
  assert.notEqual(rule("#tiltline").top, rule("#rangeline").top, "each has its own place, also alone");
});
