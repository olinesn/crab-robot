// The driving screen: shows the robot's camera and state, and sends it what the driver wants.
//
// Everything the robot is told goes over one WebSocket as small JSON messages (see
// crab/server.py). The sums that turn sticks, keys and pads into an intent are in intent.js.

import {
  KEY_COMMANDS, NEUTRAL, combine, driverLabel, isActive, keysIntent, padCommands, padIntent,
  pickPad, quietWatch, stick, touchIntent,
} from "./intent.js";

const $ = (id) => document.getElementById(id);
const root = document.documentElement;

const SEND_MS = 50;         // while something is held, the robot hears from us 20 times a second
const SILENT_MS = 2500;     // nothing from the robot for this long: the link is dead, start again
const CONNECT_MS = 4000;    // a connection that takes longer than this is given up on
const STICK_TRAVEL = 56;    // pixels a thumb moves for a full push

let ws = null;
let me = null;              // the name the robot gave this screen
let robot = null;           // the robot's shape, from its hello message
let state = null;           // its newest state message
let lastMessage = 0;
let lastSeq = null;         // number of the newest event already shown
let wasActive = false;
let attempts = 0;           // failed connections in a row
let reachable = false;      // did the robot answer a plain request just before the last connection?
let refused = 0;            // connections in a row that failed although it did
let retryTimer = null;
let videoTimer = null;
let toastTimer = null;
let rtt = null;             // round trip to the robot, ms
let pingId = 0;
let lastPing = 0;
const pingSent = new Map();
let pad = null;             // a game pad paired to this phone, as read this tick
let padSeen = null;         // {index, pressed, watch}: its buttons last tick, and its gone-quiet check

const keys = new Set();
const walk = { x: 0, y: 0 };
const look = { x: 0, y: 0 };
const turning = { left: false, right: false };

// ---------------------------------------------------------------- talking to the robot

function send(message, droppable = false) {
  if (!ws || ws.readyState !== WebSocket.OPEN) return false;
  // A backed-up link means old stick positions are worthless: skip them. Buttons always go.
  if (droppable && ws.bufferedAmount > 4096) return false;
  ws.send(JSON.stringify(message));
  return true;
}

const cmd = (name, value) => send(value === undefined ? { t: "cmd", name } : { t: "cmd", name, value });

function connect() {
  clearTimeout(retryTimer);
  const sock = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws = sock;
  const giveUp = setTimeout(() => lost(sock), CONNECT_MS);
  sock.onopen = () => {
    clearTimeout(giveUp);
    attempts = refused = 0;
    lastMessage = performance.now();
    startVideo();
    render();
  };
  sock.onmessage = (event) => {
    lastMessage = performance.now();
    let m;
    try { m = JSON.parse(event.data); } catch { return; }
    if (m.t === "hello") {
      me = m.you;
      robot = m.robot;
      lastSeq = null;
    } else if (m.t === "state") {
      onState(m);
    } else if (m.t === "pong" && pingSent.has(m.id)) {
      rtt = performance.now() - pingSent.get(m.id);
      pingSent.delete(m.id);
    }
  };
  sock.onclose = () => { clearTimeout(giveUp); lost(sock); };
}

/** This connection is finished, whether it closed or just went quiet. Try again shortly. */
function lost(sock) {
  sock.onopen = sock.onmessage = sock.onclose = null;
  try { sock.close(); } catch { /* already closed */ }
  if (ws !== sock) return;
  ws = null;
  state = null;
  rtt = null;
  pingSent.clear();
  attempts += 1;
  if (reachable) refused += 1;
  render();
  retryTimer = setTimeout(reconnect, Math.min(2000, 300 * attempts));
}

async function reconnect() {
  reachable = false;
  try {
    const info = await (await fetch("api/info", { cache: "no-store" })).json();
    reachable = true;
    document.title = info.name || document.title;
    if (info.pin && !info.allowed) { askPin(); return; }
  } catch {
    refused = 0;        // the robot can't be reached at all (off, out of range): just keep trying
  }
  // An iPhone that has been in a pocket can refuse new sockets to a robot it can otherwise
  // reach, until the page is loaded again. Do that for it, at most twice a minute.
  if (reachable && refused >= 3 && reloadAllowed()) { location.reload(); return; }
  connect();
}

function reloadAllowed() {
  try {
    if (Date.now() - Number(sessionStorage.getItem("reloaded") || 0) < 30000) return false;
    sessionStorage.setItem("reloaded", String(Date.now()));
    return true;
  } catch { return false; }
}

function askPin() {
  const box = $("pinbox");
  if (!box.open) box.showModal();
  $("pin").focus();
}

$("pinbox").addEventListener("cancel", (event) => event.preventDefault());
$("pinform").addEventListener("submit", async (event) => {
  event.preventDefault();
  const reply = await fetch("api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pin: $("pin").value }),
  }).catch(() => null);
  $("pin").value = "";
  $("pinerror").hidden = Boolean(reply && reply.ok);
  if (reply && reply.ok) {
    $("pinbox").close();
    connect();
  }
});

// ---------------------------------------------------------------- video

function startVideo() {
  clearTimeout(videoTimer);
  if (document.hidden || !ws) return;
  $("video").src = `video.mjpg?${Date.now()}`;       // a fresh address, so no stale stream is reused
}

function stopVideo() {
  clearTimeout(videoTimer);
  $("video").removeAttribute("src");
}

$("video").addEventListener("error", () => {
  clearTimeout(videoTimer);
  videoTimer = setTimeout(startVideo, 5000);
});

// ---------------------------------------------------------------- what the robot says

const EVENTS = {
  stood: { buzz: [40] },
  sat: { buzz: [40] },
  stopped: { text: "Stopped. Servos are off.", buzz: [200] },
  idle: { text: "Nobody driving: sitting down." },
  fault: { text: "Fault. Servos are off.", buzz: [300, 100, 300] },
  battery_low: { text: "Servo cells are getting low.", buzz: [100, 80, 100] },
  battery_flat: { text: "Servo cells are flat. Sitting down.", buzz: [300, 100, 300] },
  battery_unread: { text: "Can't read the cells' voltage.", buzz: [100, 80, 100] },
  battery_lost: { text: "Still can't read the cells' voltage. Sitting down.", buzz: [300, 100, 300] },
  servo_power_off: { text: "The servos' cells read as missing. Is their holder plugged in?", buzz: [100, 80, 100] },
};

function onState(s) {
  const events = s.events ?? [];
  if (lastSeq === null) lastSeq = events.length ? events[events.length - 1][0] : 0;   // old news
  for (const [seq, name] of events) {
    if (seq > lastSeq) {
      lastSeq = seq;
      announce(name);
    }
  }
  state = s;
  render();
}

function announce(name) {
  const event = EVENTS[name];
  if (!event) return;
  if (event.text) toast(event.text);
  if (event.buzz) {
    // Android phones buzz; an iPhone gives a web page no way to. A pad on the phone shakes
    // where the browser allows it; a pad on the robot is shaken by the robot itself.
    try { navigator.vibrate?.(event.buzz); } catch { /* not allowed yet */ }
    const duration = event.buzz.reduce((a, b) => a + b, 0);
    pad?.vibrationActuator?.playEffect?.("dual-rumble", { duration, strongMagnitude: 0.8, weakMagnitude: 0.5 })
      ?.catch?.(() => {});
  }
}

function toast(text) {
  const el = $("toast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 4000);
}

// ---------------------------------------------------------------- drawing the screen

function chip(el, text, kind = "") {
  el.hidden = !text;
  el.textContent = text;
  el.className = `chip ${kind}`.trim();
}

function cells(el, label, volts, grade, none = `${label}: no cells`) {
  if (grade === "absent") chip(el, none, "off");
  else chip(el, `${label} ${volts.toFixed(1)} V`, { low: "warn", flat: "bad" }[grade] ?? "");
}

/** One line of what the robot's sensors say. No text: its sensor is off, or the program is older than this. */
function senseLine(el, text) {
  el.hidden = text === undefined;
  el.textContent = text ?? "";
}

/** The robot's lean, [pitch, roll] in degrees (+ = nose down, + = right side down), as arrows. */
function tiltText(tilt) {
  if (tilt === undefined) return undefined;
  if (!Array.isArray(tilt)) return "tilt \u2013";
  const [pitch, roll] = tilt;
  if (Math.abs(pitch) < 1 && Math.abs(roll) < 1) return "tilt level";
  const part = (degrees, plus, minus) => {
    const whole = Math.round(Math.abs(degrees));
    return whole ? ` ${degrees > 0 ? plus : minus}${whole}\u00b0` : "";
  };
  return `tilt${part(pitch, "\u2193", "\u2191")}${part(roll, "\u2192", "\u2190")}`;
}

/** What the ultrasonic sensor heard. It sits on the head, so "ahead" is only true of a head that looks ahead. */
function rangeText(range, head) {
  if (range === undefined) return undefined;
  const where = Math.abs(head?.[0] ?? 0) > 15 || Math.abs(head?.[1] ?? 0) > 15 ? "head sees" : "ahead";
  const [heard, cm] = Array.isArray(range) ? range : [];
  if (heard === "no_echo") return `${where} no echo`;
  if (heard !== "ok") return `${where} \u2013`;
  return Math.round(cm) < 100 ? `${where} ${Math.round(cm)} cm` : `${where} ${(cm / 100).toFixed(1)} m`;
}

/** The tilt as an artificial horizon: it moves as the camera's picture does when the body leans. */
function drawLevel(tilt) {
  $("level").hidden = tilt === undefined;
  const known = Array.isArray(tilt);
  $("level").classList.toggle("empty", !known);       // only the ring: the robot's mark alone would look like "level"
  if (!known) return;
  const [pitch, roll] = tilt;
  const up = Math.max(-40, Math.min(40, pitch * 2));                  // two units a degree, 20 degrees at most
  $("horizon").style.transform = `rotate(${-roll}deg) translate(0px, ${-up}px)`;
}

/** How near the thing in front of the head is: two brackets that close in on the middle of the picture. */
function drawSight(range, picture) {
  const [heard, cm] = Array.isArray(range) ? range : [];
  $("sight").hidden = !picture || !(heard === "ok" || heard === "no_echo");
  const apart = 10 + 62 * Math.sqrt(Math.min(300, Math.max(0, cm)) / 300);     // near things get most of the way
  for (const [id, side] of [["nearL", -1], ["nearR", 1]]) {
    // no echo: no brackets, because wide open would look like "nothing there"
    $(id).style.visibility = heard === "ok" ? "visible" : "hidden";
    if (heard === "ok") $(id).style.transform = `translate(${(side * apart).toFixed(1)}px, 0px)`;
  }
}

const MODES = { off: "resting", standing_up: "standing up", active: "standing", sitting_down: "sitting down" };
const POWER = { off: "Stand up", standing_up: "Standing up", active: "Sit down", sitting_down: "Sitting down" };

function render() {
  const s = ws && ws.readyState === WebSocket.OPEN ? state : null;
  chip($("link"), s ? (rtt === null ? "connected" : `connected ${Math.round(rtt)} ms`)
    : attempts ? "no link" : "connecting", s ? "ok" : "bad");

  let mode = "";
  if (s) {
    mode = MODES[s.mode] ?? s.mode;
    const speed = Math.hypot(s.walk[0], s.walk[1]);
    if (s.mode === "active" && speed > 2) mode = `walking ${(speed / 10).toFixed(0)} cm/s`;
    else if (s.mode === "active" && Math.abs(s.walk[2]) > 1) mode = "turning";
  }
  chip($("mode"), mode);
  chip($("driver"), s ? driverLabel(s.driver, me) : "", s && s.driver && s.driver !== me ? "warn" : "");
  if (s && s.battery) {
    cells($("servoV"), "servos", s.battery.servo, s.battery.servo_state);
    cells($("piV"), "Pi", s.battery.pi, s.battery.pi_state, "Pi: no cells");     // it runs on USB power then
  } else {
    chip($("servoV"), s ? "battery unread" : "", { warn: "warn", sit: "bad" }[s?.unread] ?? "off");
    chip($("piV"), "");
  }
  senseLine($("tiltline"), tiltText(s?.sense?.tilt));
  senseLine($("rangeline"), rangeText(s?.sense?.range, s?.head));
  drawLevel(s?.sense?.tilt);
  chip($("padchip"), pad ? "pad on this phone" : s && s.pad ? "pad on the robot" : "");

  const power = $("power");
  power.textContent = POWER[s?.mode] ?? "Stand up";
  power.classList.toggle("sit", Boolean(s) && s.mode !== "off");
  for (const button of document.querySelectorAll("#tools button, #stop, #turn button")) button.disabled = !s;
  $("speed").textContent = s ? s.speed : "\u2013";
  $("height").textContent = s ? Math.round(s.stand_height) : "\u2013";
  $("gait").textContent = s ? `gait: ${s.gait}` : "gait";
  $("follow").classList.toggle("on", Boolean(s?.camera_mode));

  let banner = "";
  let warn = false;
  if (!s) {
    banner = attempts > 1 ? "No link to the robot. It stops walking by itself. Trying again." : "";
  } else if (s.fault) {
    banner = `Fault: ${s.fault}. Servos are off. Stand up to clear it. Switch S2 off before you restart the Pi.`;
  } else if (s.unread) {
    warn = s.unread === "warn";
    banner = "Can't read the cells' voltage" + (warn ? ", so nothing warns you when they run low."
      : s.mode === "off" || s.mode === "sitting_down" ? ". The robot won't stand up until it can."
      : ", or the servos' cells came unplugged. The robot sits down if this goes on.");
  } else if (s.battery?.servo_state === "flat") {
    banner = "Servo cells are flat. Charge them before driving on.";
  } else if (s.battery?.pi_state === "flat") {
    banner = "The Pi's cells are flat. Charge them now.";
  } else if (s.battery?.servo_state === "low" || s.battery?.pi_state === "low") {
    banner = s.battery.servo_state === "low" ? "Servo cells are getting low." : "The Pi's cells are getting low.";
    warn = true;
  } else if (!s.fits && s.mode === "active") {
    banner = "A leg is at the end of its reach.";
    warn = true;
  }
  $("banner").hidden = !banner;
  $("banner").textContent = banner;
  $("banner").classList.toggle("warn", warn);

  let noVideo = "";
  if (s?.camera === "none") noVideo = "No camera on this robot.";
  else if (s?.camera?.startsWith("error")) noVideo = `The camera is not working (${s.camera.slice(7)}).`;
  $("novideo").hidden = !noVideo;
  $("novideo").textContent = noVideo;
  $("video").hidden = Boolean(noVideo) || !s;
  drawSight(s?.sense?.range, !$("video").hidden);

  drawLegs(s);
}

/** The robot seen from above: forward is up. Feet on the floor are filled, feet in the air are rings. */
function drawLegs(s) {
  const canvas = $("legs");
  const size = canvas.clientWidth;
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(size * dpr)) canvas.width = canvas.height = Math.round(size * dpr);
  const g = canvas.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, size, size);
  if (!robot) return;
  const span = 2 * Math.max(...robot.legs.map((leg) => Math.hypot(leg.rest[0], leg.rest[1]))) + 150;
  const k = size / span;                                           // pixels per millimetre
  const at = (x, y) => [size / 2 - y * k, size / 2 - x * k];       // the robot's left is our left
  const awake = Boolean(s) && s.mode !== "off";

  g.beginPath();
  robot.legs.forEach((leg, i) => {
    const [x, y] = at(leg.mount[0], leg.mount[1]);
    if (i) g.lineTo(x, y); else g.moveTo(x, y);
  });
  g.closePath();
  g.fillStyle = awake ? "rgba(255, 138, 61, 0.4)" : "rgba(255, 255, 255, 0.14)";
  g.strokeStyle = awake ? "#ff8a3d" : "rgba(255, 255, 255, 0.5)";
  g.lineWidth = 1.5;
  g.fill();
  g.stroke();

  // where the camera looks
  const pan = ((s?.head?.[0] ?? 0) * Math.PI) / 180;
  const front = Math.max(...robot.legs.map((leg) => leg.mount[0]));
  g.beginPath();
  g.moveTo(...at(front, 0));
  g.lineTo(...at(front + 80 * Math.cos(pan), 80 * Math.sin(pan)));
  g.strokeStyle = "#7fd4ff";
  g.lineWidth = 3;
  g.stroke();

  robot.legs.forEach((leg, i) => {
    const foot = s?.feet?.[i] ?? [leg.rest[0], leg.rest[1], 0, true];
    const [fx, fy] = at(foot[0], foot[1]);
    g.beginPath();
    g.moveTo(...at(leg.mount[0], leg.mount[1]));
    g.lineTo(fx, fy);
    g.strokeStyle = "rgba(255, 255, 255, 0.7)";
    g.lineWidth = 2;
    g.stroke();
    g.beginPath();
    g.arc(fx, fy, foot[3] ? 3.5 : 3.5 + foot[2] * 0.08, 0, 2 * Math.PI);
    if (foot[3]) {
      g.fillStyle = "#e8edf2";
      g.fill();
    } else {
      g.strokeStyle = "#ff8a3d";
      g.stroke();
    }
  });
}

// ---------------------------------------------------------------- touch sticks and buttons

/** Keep getting this finger's moves even when it slides off the element. */
function capture(element, pointerId) {
  try { element.setPointerCapture(pointerId); } catch { /* the finger is already gone */ }
}

/** A stick that appears wherever a thumb lands inside its zone. Writes x (right) and y (up) into out. */
function makeStick(zone, out) {
  const base = zone.querySelector(".base");
  const knob = zone.querySelector(".knob");
  let finger = null;
  let ox = 0;
  let oy = 0;
  const letGo = (event) => {
    if (event.pointerId !== finger) return;
    finger = null;
    out.x = out.y = 0;
    zone.classList.remove("held");
    base.style.left = base.style.top = knob.style.transform = "";
  };
  zone.addEventListener("pointerdown", (event) => {
    if (finger !== null) return;
    finger = event.pointerId;
    capture(zone, finger);
    const box = zone.getBoundingClientRect();
    ox = event.clientX;
    oy = event.clientY;
    base.style.left = `${ox - box.left}px`;
    base.style.top = `${oy - box.top}px`;
    zone.classList.add("held");
    event.preventDefault();
  });
  zone.addEventListener("pointermove", (event) => {
    if (event.pointerId !== finger) return;
    let dx = (event.clientX - ox) / STICK_TRAVEL;
    let dy = (event.clientY - oy) / STICK_TRAVEL;
    const size = Math.hypot(dx, dy);
    if (size > 1) { dx /= size; dy /= size; }
    knob.style.transform = `translate(${dx * STICK_TRAVEL}px, ${dy * STICK_TRAVEL}px)`;
    [out.x, out.y] = stick(dx, -dy, 0.1);       // screens count down as positive
  });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) zone.addEventListener(type, letGo);
}

function holdButton(button, set) {
  button.addEventListener("pointerdown", (event) => {
    capture(button, event.pointerId);
    button.classList.add("held");
    set(true);
    event.preventDefault();
  });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    button.addEventListener(type, () => { button.classList.remove("held"); set(false); });
  }
}

makeStick($("walk"), walk);
makeStick($("look"), look);
holdButton($("turnL"), (on) => { turning.left = on; });
holdButton($("turnR"), (on) => { turning.right = on; });

$("stop").addEventListener("pointerdown", () => cmd("stop"));          // on touch, not on release
$("power").addEventListener("click", () => cmd(state?.mode === "off" ? "stand" : "sit"));
for (const button of document.querySelectorAll("[data-cmd]")) {
  button.addEventListener("click", () => cmd(button.dataset.cmd, button.dataset.value));
}
document.addEventListener("click", (event) => {
  // a button left focused would be pressed again by the space bar, which also means stand/sit
  if (event.target instanceof HTMLButtonElement && !event.target.closest("dialog")) event.target.blur();
});

$("help").addEventListener("click", () => {
  const odd = pad && pad.mapping !== "standard";
  $("padnote").hidden = !odd;
  $("padnote").textContent = odd
    ? `This phone does not lay out "${pad.id}" the standard way. If its sticks or buttons act oddly, pair it with the robot instead.`
    : "";
  $("helpbox").showModal();
});

if (root.requestFullscreen) {
  $("full").hidden = false;
  $("full").addEventListener("click", () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else root.requestFullscreen({ navigationUI: "hide" }).catch(() => {});
  });
}

// ---------------------------------------------------------------- keyboard (a computer's)

const dialogOpen = () => Boolean(document.querySelector("dialog[open]"));

addEventListener("keydown", (event) => {
  if (dialogOpen() || event.metaKey || event.ctrlKey || event.altKey) return;
  const command = KEY_COMMANDS[event.code];
  const moves = /^(Key[WASDQE]|Arrow(Up|Down|Left|Right))$/.test(event.code);
  if (!command && !moves) return;
  event.preventDefault();
  if (event.repeat) return;
  keys.add(event.code);
  if (command) cmd(...command);
});
addEventListener("keyup", (event) => {
  keys.delete(event.code);
  if (KEY_COMMANDS[event.code] && !dialogOpen()) event.preventDefault();
});
addEventListener("blur", () => keys.clear());

// ---------------------------------------------------------------- the 20-times-a-second loop

function tick() {
  const now = performance.now();

  pad = pickPad(navigator.getGamepads?.());
  let fromPad = NEUTRAL;
  if (pad) {
    const known = padSeen && padSeen.index === pad.index;
    const { commands, pressed } = padCommands(pad, known ? padSeen.pressed : null);
    const watch = known ? padSeen.watch : quietWatch((robot?.pad_quiet_s ?? 1.5) * 1000);
    padSeen = { index: pad.index, pressed, watch };
    for (const [name, value] of commands) cmd(name, value);
    fromPad = watch(pad, padIntent(pad), now);
  } else {
    padSeen = null;
  }

  const turn = (turning.left ? 1 : 0) - (turning.right ? 1 : 0);
  const intent = document.hidden ? { ...NEUTRAL }
    : combine(touchIntent(walk, look, turn), keysIntent(keys), fromPad);
  const active = isActive(intent);
  // Send while something is held, and once more when it is let go, so the robot stops at once
  // instead of waiting for its own "driver went silent" timer.
  if (active || wasActive) send({ t: "intent", ...intent }, active);
  wasActive = active;

  if (ws && ws.readyState === WebSocket.OPEN) {
    if (now - lastMessage > SILENT_MS) {
      lost(ws);
    } else if (now - lastPing > 1000) {
      lastPing = now;
      if (pingSent.size > 5) pingSent.clear();
      pingSent.set(++pingId, now);
      send({ t: "ping", id: pingId });
    }
  }
}

// ---------------------------------------------------------------- housekeeping

async function stayAwake() {
  // Only works over https. Over plain http the phone dims on its own timer unless touched.
  try { if (!document.hidden) await navigator.wakeLock?.request("screen"); } catch { /* refused */ }
}

document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    stopVideo();
    keys.clear();
  } else {
    startVideo();
    stayAwake();
  }
});
addEventListener("pointerdown", stayAwake, { once: true });
addEventListener("contextmenu", (event) => event.preventDefault());
addEventListener("gesturestart", (event) => event.preventDefault());       // iPhone pinch

function measure() {
  root.style.setProperty("--bar-h", `${$("bar").offsetHeight}px`);
  root.style.setProperty("--tools-h", `${$("tools").offsetHeight}px`);
  render();
}
const resized = new ResizeObserver(measure);
resized.observe($("bar"));
resized.observe($("tools"));

measure();
setInterval(tick, SEND_MS);
reconnect();
