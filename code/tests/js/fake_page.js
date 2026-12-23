// A stand-in for the phone's browser, just big enough to run web/app.js under Node.
//
// The page's elements are read from the real web/index.html, so app.js asking for an element
// the page doesn't have fails here as it would on a phone. Time is a number the test moves
// forward (page.advance), the robot's end of the WebSocket is played by the test
// (page.sockets), and nothing touches a network.

import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const WEB = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../web");
const VOID = new Set(["meta", "link", "img", "input", "br", "hr"]);
const realImmediate = globalThis.setImmediate;
let loads = 0;

function listen(table, type, fn) {
  (table[type] ??= []).push(fn);
}

function dispatch(table, type, target, extra) {
  const event = {
    type, target, pointerId: 1, clientX: 0, clientY: 0, repeat: false, prevented: false,
    preventDefault() { this.prevented = true; },
    ...extra,
  };
  for (const fn of table[type] ?? []) fn(event);
  return event;
}

const drawNothing = new Proxy({}, { get: () => () => {}, set: () => true });

class FakeElement {
  constructor(tag, attrs = {}, parent = null) {
    this.tag = tag;
    this.attrs = attrs;
    this.parent = parent;
    this.kids = [];
    this.id = attrs.id ?? "";
    this.hidden = "hidden" in attrs;
    this.className = attrs.class ?? "";
    this.textContent = "";
    this.disabled = false;
    this.open = false;
    this.value = "";
    this.dataset = {};
    for (const [name, value] of Object.entries(attrs)) {
      if (name.startsWith("data-")) this.dataset[name.slice(5)] = value;
    }
    this.style = { setProperty(name, value) { this[name] = value; } };
    this.listeners = {};
    this.offsetHeight = 44;
    this.clientWidth = 120;
    this.width = this.height = 0;
    parent?.kids.push(this);
  }

  get classList() {
    const names = () => new Set(this.className.split(/\s+/).filter(Boolean));
    const keep = (set) => { this.className = [...set].join(" "); };
    return {
      add: (c) => keep(names().add(c)),
      remove: (c) => { const s = names(); s.delete(c); keep(s); },
      toggle: (c, on) => { const s = names(); if (on ?? !s.has(c)) s.add(c); else s.delete(c); keep(s); },
      contains: (c) => names().has(c),
    };
  }

  addEventListener(type, fn) { listen(this.listeners, type, fn); }
  /** Let the app's own handlers for this element see an event. -> the event. */
  fire(type, extra = {}) { return dispatch(this.listeners, type, this, extra); }

  matchesOne(part) {       // "button", "#stop", ".base", "[data-cmd]", "dialog[open]"
    const m = part.match(/^([a-z]+)?(?:#([\w-]+))?(?:\.([\w-]+))?(?:\[([\w-]+)\])?$/);
    if (!m) throw new Error(`fake page: this selector is not supported: ${part}`);
    const [, tag, id, cls, attr] = m;
    return (!tag || this.tag === tag) && (!id || this.id === id) && (!cls || this.classList.contains(cls))
      && (!attr || (attr === "open" ? this.open : attr in this.attrs));
  }

  matches(selector) {      // parts separated by spaces: "an element inside an element"
    const parts = selector.trim().split(/\s+/);
    if (!this.matchesOne(parts.at(-1))) return false;
    let up = this.parent;
    for (let i = parts.length - 2; i >= 0; i -= 1) {
      while (up && !up.matchesOne(parts[i])) up = up.parent;
      if (!up) return false;
      up = up.parent;
    }
    return true;
  }

  everything() { return this.kids.flatMap((kid) => [kid, ...kid.everything()]); }
  querySelectorAll(selectors) {
    const any = selectors.split(",");
    return this.everything().filter((el) => any.some((selector) => el.matches(selector)));
  }
  querySelector(selectors) { return this.querySelectorAll(selectors)[0] ?? null; }
  closest(selector) {
    for (let el = this; el; el = el.parent) if (el.matchesOne(selector)) return el;
    return null;
  }

  getBoundingClientRect() { return { left: 0, top: 0, width: 300, height: 300 }; }
  setPointerCapture() {}
  getContext() { return drawNothing; }
  showModal() { this.open = true; }
  close() { this.open = false; }
  focus() {}
  blur() {}
  removeAttribute(name) { delete this[name]; }
}

/** The elements of an HTML file as a tree of FakeElements. Enough for a tidy, hand-written page. */
function parse(html) {
  const root = new FakeElement("html");
  const stack = [root];
  const tags = /<(\/?)([a-zA-Z][a-zA-Z0-9]*)([^>]*)>/g;
  for (const [, closing, name, rest] of html.replace(/<!--[\s\S]*?-->/g, "").matchAll(tags)) {
    const tag = name.toLowerCase();
    if (tag === "html") continue;
    if (closing) {
      while (stack.length > 1 && stack.pop().tag !== tag) { /* close what was left open */ }
      continue;
    }
    const attrs = {};
    for (const [, key, value] of rest.matchAll(/([^\s="/]+)(?:="([^"]*)")?/g)) attrs[key] = value ?? "";
    const el = new FakeElement(tag, attrs, stack.at(-1));
    if (!VOID.has(tag)) stack.push(el);
  }
  return root;
}

class FakeSocket {
  static OPEN = 1;

  constructor(page, url) {
    this.page = page;
    this.url = url;
    this.readyState = 0;
    this.bufferedAmount = 0;
    this.sent = [];          // what the app sent, already decoded
    page.sockets.push(this);
  }

  send(text) { this.sent.push(JSON.parse(text)); }
  close() { this.readyState = 3; }

  // --- the robot's side, played by the test
  accept() { this.readyState = 1; this.onopen?.(); }
  say(message) { this.onmessage?.({ data: typeof message === "string" ? message : JSON.stringify(message) }); }
  drop() { this.readyState = 3; this.onclose?.(); }
  /** The messages of one kind sent since the last call. */
  take(kind) {
    const mine = this.sent.filter((m) => m.t === kind);
    this.sent = this.sent.filter((m) => m.t !== kind);
    return mine;
  }
}

export class FakePage {
  constructor({ info = { name: "Test robot", pin: false, allowed: true }, reachable = true, pin = "" } = {}) {
    this.now = 0;                // milliseconds on the page's clock
    this.timers = [];
    this.lastTimer = 0;
    this.sockets = [];
    this.fetches = [];
    this.reloads = 0;
    this.vibrations = [];
    this.pads = [];              // what navigator.getGamepads() returns
    this.info = info;
    this.reachable = reachable;  // does the robot answer plain requests?
    this.pin = pin;              // the right PIN
    this.hidden = false;
    this.windowListeners = {};
    this.documentListeners = {};
    this.root = parse(readFileSync(path.join(WEB, "index.html"), "utf8"));
    this.saved = [];
    this.install();
  }

  el(id) {
    const found = this.root.everything().find((el) => el.id === id);
    if (!found) throw new Error(`the page has no element with id "${id}"`);
    return found;
  }

  get socket() { return this.sockets.at(-1); }

  install() {
    const page = this;
    const storage = new Map();
    const globals = {
      document: {
        documentElement: this.root,
        title: "Crab robot",
        fullscreenElement: null,
        get hidden() { return page.hidden; },
        getElementById: (id) => page.root.everything().find((el) => el.id === id) ?? null,
        querySelectorAll: (selectors) => page.root.querySelectorAll(selectors),
        querySelector: (selectors) => page.root.querySelector(selectors),
        addEventListener: (type, fn) => listen(page.documentListeners, type, fn),
      },
      addEventListener: (type, fn) => listen(page.windowListeners, type, fn),
      window: { devicePixelRatio: 3 },
      WebSocket: class extends FakeSocket { constructor(url) { super(page, url); } },
      fetch: (url, options) => page.fetch(url, options),
      navigator: {
        getGamepads: () => page.pads,
        vibrate: (pattern) => { page.vibrations.push(pattern); return true; },
        wakeLock: { request: async () => ({}) },
      },
      performance: { now: () => page.now },
      setTimeout: (fn, ms = 0, ...args) => page.timer(() => fn(...args), ms, null),
      setInterval: (fn, ms, ...args) => page.timer(() => fn(...args), ms, ms),
      clearTimeout: (id) => { page.timers = page.timers.filter((t) => t.id !== id); },
      clearInterval: (id) => { page.timers = page.timers.filter((t) => t.id !== id); },
      location: { protocol: "http:", host: "robot.test:8080", reload: () => { page.reloads += 1; } },
      sessionStorage: {
        getItem: (key) => (storage.has(key) ? storage.get(key) : null),
        setItem: (key, value) => { storage.set(key, String(value)); },
      },
      ResizeObserver: class { observe() {} },
      HTMLButtonElement: class {},
    };
    for (const [name, value] of Object.entries(globals)) {
      this.saved.push([name, Object.getOwnPropertyDescriptor(globalThis, name)]);
      Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
    }
    const realNow = Date.now;
    Date.now = () => 1_800_000_000_000 + page.now;
    this.saved.push(["Date.now", realNow]);
  }

  /** Put Node's own globals back. */
  close() {
    for (const [name, was] of this.saved.reverse()) {
      if (name === "Date.now") Date.now = was;
      else if (was) Object.defineProperty(globalThis, name, was);
      else delete globalThis[name];
    }
    this.saved = [];
  }

  timer(fn, ms, every) {
    this.lastTimer += 1;
    this.timers.push({ id: this.lastTimer, at: this.now + ms, fn, every });
    return this.lastTimer;
  }

  /** Let everything the app has waiting on promises run. */
  async settle() {
    for (let i = 0; i < 4; i += 1) await new Promise((done) => realImmediate(done));
  }

  /** Move the page's clock on, running the app's timers as they come due. */
  async advance(ms) {
    const end = this.now + ms;
    for (;;) {
      const due = this.timers.filter((t) => t.at <= end).sort((a, b) => a.at - b.at || a.id - b.id)[0];
      if (!due) break;
      this.now = Math.max(this.now, due.at);
      if (due.every) due.at += due.every;
      else this.timers = this.timers.filter((t) => t !== due);
      due.fn();
      await this.settle();
    }
    this.now = end;
  }

  fetch(url, options = {}) {
    this.fetches.push({ url, options });
    if (!this.reachable) return Promise.reject(new TypeError("Failed to fetch"));
    if (url === "api/info") return Promise.resolve({ ok: true, json: async () => ({ ...this.info }) });
    if (url === "api/login") {
      const ok = JSON.parse(options.body).pin === this.pin;
      if (ok) this.info = { ...this.info, allowed: true };
      return Promise.resolve({ ok, status: ok ? 200 : 403 });
    }
    return Promise.reject(new Error(`fake page: the app fetched something unexpected: ${url}`));
  }

  /** An event on the window (keys, blur) or on the document (visibilitychange). */
  window(type, extra = {}) { return dispatch(this.windowListeners, type, null, extra); }
  doc(type, extra = {}) { return dispatch(this.documentListeners, type, null, extra); }
  key(type, code, extra = {}) { return this.window(type, { code, ...extra }); }
  hide(hidden) {
    this.hidden = hidden;
    this.doc("visibilitychange");
  }
}

/** Load a fresh copy of the app into a new fake page, as opening it on a phone does. */
export async function openApp(options) {
  const page = new FakePage(options);
  loads += 1;
  await import(`${pathToFileURL(path.join(WEB, "app.js")).href}?load=${loads}`);
  await page.settle();
  return page;
}

/** A Gamepad as a browser reports it, in the standard layout. */
export function fakePad({ axes = [0, 0, 0, 0], pressed = [], lt = 0, rt = 0, index = 0, mapping = "standard" } = {}) {
  const buttons = Array.from({ length: 17 }, (_, i) => {
    const value = i === 6 ? lt : i === 7 ? rt : pressed.includes(i) ? 1 : 0;
    return { pressed: value > 0.5, value };
  });
  return { id: "Xbox Wireless Controller", index, connected: true, mapping, axes: [...axes], buttons, timestamp: 0 };
}

export const ROBOT = {
  name: "Test robot",
  legs: [["RF", 76, -55], ["RM", 0, -85], ["RR", -76, -55], ["LR", -76, 55], ["LM", 0, 85], ["LF", 76, 55]]
    .map(([name, x, y]) => ({ name, mount: [x, y], rest: [x * 2.5, y * 2.5] })),
  gaits: ["tripod", "ripple", "wave"],
  speeds: 3,
  pad_quiet_s: 1.5,
};

/** A state message shaped like crab/controller.py's _snapshot, with anything in `changes` replaced. */
export function stateMessage(changes = {}) {
  return {
    t: "state", time: 12.5, mode: "off", driver: null, speed: 2, gait: "tripod", camera_mode: false,
    height: 20, stand_height: 45, walk: [0, 0, 0], top: [159, 60], head: [0, 0],
    feet: ROBOT.legs.map((leg) => [leg.rest[0], leg.rest[1], 0, true]), odom: [0, 0, 0],
    battery: { servo: 7.9, pi: 8.0, servo_state: "ok", pi_state: "ok" }, unread: null,
    fits: true, fault: null, sense: null, events: [], pad: null, camera: "ok",
    ...changes,
  };
}

/** Open the app and play the robot's side of a normal connection. -> the page, connected. */
export async function connectedApp(options = {}, state = {}) {
  const page = await openApp(options);
  page.socket.accept();
  page.socket.say({ t: "hello", you: "app-1", robot: ROBOT });
  page.socket.say(stateMessage(state));
  return page;
}
