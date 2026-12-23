// Run by tests/test_app_js.py, not by `node --test`.
//
// Loads the real app into the stand-in browser, shows it messages that the real robot code
// produced (given as a JSON file), and prints what the screen then said and what the app sent
// back. The Python test checks both directions against the robot's own code, so the two
// halves can't drift apart without a test failing.

import { readFileSync } from "node:fs";

import * as intent from "../../web/intent.js";
import { fakePad, openApp } from "./fake_page.js";

const script = JSON.parse(readFileSync(process.argv[2], "utf8"));
const SHOWN = ["link", "mode", "driver", "servoV", "piV", "padchip", "banner", "power", "speed", "height", "gait",
  "toast", "tiltline", "rangeline"];

const page = await openApp();
page.socket.accept();
page.socket.say(script.hello);

// 1. robot -> app: what the screen says for each state message
const screens = [];
for (const state of script.states) {
  page.socket.say(state);
  screens.push(Object.fromEntries(SHOWN.map((id) => {
    const el = page.el(id);
    return [id, el.hidden ? null : String(el.textContent)];
  })));
  const [level, sight, bracket] = ["level", "sight", "nearR"].map((id) => page.el(id));
  screens.at(-1).horizon = level.hidden || level.classList.contains("empty") ? null : page.el("horizon").style.transform;
  screens.at(-1).bracket = sight.hidden || bracket.style.visibility === "hidden" ? null : bracket.style.transform;
}

// 2. app -> robot: sticks
page.socket.take("intent");
page.socket.take("cmd");
page.key("keydown", "KeyW");
page.key("keydown", "ArrowLeft");
await page.advance(50);
const keys = page.socket.take("intent");
page.key("keyup", "KeyW");
page.key("keyup", "ArrowLeft");
await page.advance(50);
const released = page.socket.take("intent");

// 3. app -> robot: every button and key that sends a command
for (const button of page.root.querySelectorAll("[data-cmd]")) button.fire("click");
page.el("stop").fire("pointerdown");
page.el("power").fire("click");
for (const code of Object.keys(intent.KEY_COMMANDS)) {
  page.key("keydown", code);
  page.key("keyup", code);
}
const commands = page.socket.take("cmd");

// 4. a pad on the phone, in the positions the Python test chose
const pads = [];
const sent = [];
for (const c of script.pads) {
  const pad = fakePad({ axes: [c.lx, c.ly, c.rx, c.ry], lt: c.lt, rt: c.rt });
  pads.push(intent.padIntent(pad));
  page.pads = [pad];
  await page.advance(50);
  sent.push(page.socket.take("intent").at(-1) ?? null);
}

console.log(JSON.stringify({
  screens, keys, released, commands, pads, sent,
  buttons: intent.PAD_BUTTONS, deadzone: intent.DEADZONE, slack: intent.TRIGGER_SLACK,
}));
page.close();
