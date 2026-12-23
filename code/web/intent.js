// What the driver wants, worked out from touch sticks, keys and a game pad.
//
// Nothing in this file touches the page, so the same code runs in the phone's browser and
// under `node --test` (tests/js/intent.test.js). The robot's own pad reader makes the same
// choices in Python (crab/gamepad.py): keep the two in step.
//
// An intent is {forward, left, turn, pan, tilt}, each -1..1. Forward, left, counter-clockwise,
// look-left and look-up are positive, as on the robot.

export const DEADZONE = 0.12;       // share of stick travel ignored around the middle
export const TRIGGER_SLACK = 0.05;  // triggers don't always rest at exactly zero
export const NEUTRAL = Object.freeze({ forward: 0, left: 0, turn: 0, pan: 0, tilt: 0 });

/** Ignore the slack around a stick's middle and scale the rest so a full push is still 1. */
export function stick(x, y, deadzone = DEADZONE) {
  const size = Math.hypot(x, y);
  if (!(size > deadzone)) return [0, 0];        // written this way round so NaN counts as centred
  const k = Math.min(1, (size - deadzone) / (1 - deadzone)) / size;
  return [x * k, y * k];
}

const clamp = (v) => (Number.isFinite(v) ? Math.max(-1, Math.min(1, v)) : 0);
const round = (v) => Math.round(v * 1000) / 1000;

/** Add up what every input asks for. Missing fields count as 0. */
export function combine(...intents) {
  const out = { ...NEUTRAL };
  for (const intent of intents) {
    for (const key of Object.keys(out)) out[key] += clamp(intent?.[key] ?? 0);
  }
  for (const key of Object.keys(out)) out[key] = round(clamp(out[key]));
  return out;
}

export function isActive(intent) {
  return Object.keys(NEUTRAL).some((key) => Math.abs(intent[key] ?? 0) > 1e-3);
}

// ---------------------------------------------------------------- touch sticks

/** Two on-screen sticks (x right, y up, -1..1) and the hold-to-turn buttons (-1, 0 or 1). */
export function touchIntent(walk, look, turn) {
  return { forward: walk.y, left: -walk.x, turn, pan: -look.x, tilt: look.y };
}

// ---------------------------------------------------------------- keyboard (for a computer)

/** down: a Set of KeyboardEvent.code values that are held. */
export function keysIntent(down) {
  const held = (plus, minus) => (down.has(plus) ? 1 : 0) - (down.has(minus) ? 1 : 0);
  return {
    forward: held("KeyW", "KeyS"),
    left: held("KeyA", "KeyD"),
    turn: held("KeyQ", "KeyE"),
    pan: held("ArrowLeft", "ArrowRight"),
    tilt: held("ArrowUp", "ArrowDown"),
  };
}

export const KEY_COMMANDS = {
  Space: ["toggle"],
  Escape: ["stop"],
  Backspace: ["stop"],
  KeyG: ["gait", "next"],
  KeyC: ["camera_mode", "toggle"],
  KeyH: ["center"],
  KeyR: ["height", "up"],
  KeyF: ["height", "down"],
  Minus: ["speed", "down"],
  Equal: ["speed", "up"],
};

// ---------------------------------------------------------------- game pad paired to the phone

// Button numbers of the browsers' "standard" pad layout (w3c.github.io/gamepad/#remapping).
export const PAD_BUTTONS = {
  0: ["toggle"],                    // A
  9: ["toggle"],                    // Menu
  1: ["stop"],                      // B
  2: ["gait", "next"],              // X
  3: ["camera_mode", "toggle"],     // Y
  4: ["speed", "down"],             // LB
  5: ["speed", "up"],               // RB
  11: ["center"],                   // press the right stick
  12: ["height", "up"],             // D-pad up
  13: ["height", "down"],           // D-pad down
};
const STOP_BUTTON = 1;

const pull = (button) => {
  const v = typeof button === "number" ? button : button?.value ?? 0;
  return v > TRIGGER_SLACK ? Math.min(1, v) : 0;
};

/** pad: a Gamepad object (or anything with the same .axes and .buttons). */
export function padIntent(pad) {
  const [lx, ly] = stick(pad.axes[0] ?? 0, pad.axes[1] ?? 0);
  const [rx, ry] = stick(pad.axes[2] ?? 0, pad.axes[3] ?? 0);
  // pads count right and down as positive; the robot counts left, forward and up
  return {
    forward: -ly,
    left: -lx,
    turn: pull(pad.buttons[6]) - pull(pad.buttons[7]),      // LT turns left, RT turns right
    pan: -rx,
    tilt: -ry,
  };
}

/**
 * Which buttons were pressed since last time.
 * before: the `pressed` list this function returned last time for this pad, or null the first
 * time the pad is seen. A browser only shows a pad to a page once a button on it is pressed,
 * so on first sight nothing counts as a press: waking the pad with A must not stand the robot
 * up. STOP is the exception. It always counts.
 * -> { commands: [[name, value], ...], pressed: [true/false per button] }
 */
export function padCommands(pad, before) {
  const pressed = Array.from(pad.buttons, (b) => (typeof b === "number" ? b > 0.5 : Boolean(b?.pressed)));
  const commands = [];
  for (const [index, command] of Object.entries(PAD_BUTTONS)) {
    const isNew = before ? pressed[index] && !before[index] : pressed[index] && Number(index) === STOP_BUTTON;
    if (isNew) commands.push(command);
  }
  return { commands, pressed };
}

/**
 * A pad that goes out of radio range says nothing more, and the phone keeps showing its last
 * stick position for seconds before it notices the link is gone. So a held stick whose pad
 * reports no change at all for quietMs is taken as let go. That can be wrong: a real pad held
 * very still says nothing either (18 s of it, paired to the robot, 22 December 2026). The robot
 * asks a pad paired with it whether it is still there (crab/padlink.py); a page can't.
 * Another difference: the robot's reader ignores a stick that is held as the pad comes back, until it
 * is let go once. Here it drives at once.
 *
 * -> a function (pad, intent, now in ms) -> the intent to use. quietMs of 0 turns the rule off.
 */
export function quietWatch(quietMs) {
  let last = null;
  let heard = 0;
  return (pad, intent, now) => {
    const reading = [pad.timestamp, ...pad.axes,
      ...Array.from(pad.buttons, (b) => (typeof b === "number" ? b : b?.value ?? 0))].join(",");
    if (reading !== last) {
      last = reading;
      heard = now;
    }
    return quietMs > 0 && isActive(intent) && now - heard > quietMs ? { ...NEUTRAL } : intent;
  };
}

/** The pad to use out of navigator.getGamepads(): prefer one the browser has laid out the standard way. */
export function pickPad(pads) {
  const live = Array.from(pads ?? []).filter((p) => p && p.connected !== false);
  return live.find((p) => p.mapping === "standard")
    ?? live.find((p) => p.axes.length >= 4 && p.buttons.length >= 12)
    ?? null;
}

// ---------------------------------------------------------------- what the status line says

export function driverLabel(driver, me) {
  if (!driver) return "";
  if (driver === me) return "you are driving";
  return driver === "pad" ? "the robot's pad is driving" : "another screen is driving";
}
