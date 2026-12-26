const STICK = { dead: 0.16, power: 1.6, trigger: 0.5, unchangedMs: 8000, holdMs: 800 };
const STEP_MS = 500;
const AXES = ["ahead", "turn", "head", "lift"];
const STILL = { ahead: 0, turn: 0, head: 0, lift: 0, fast: false };
const BUTTONS = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "View", "Menu", "", "", "Up", "Down", "Left", "Right"];
const KEYS = {
  KeyW: { ahead: 1 },
  ArrowUp: { ahead: 1 },
  KeyS: { ahead: -1 },
  ArrowDown: { ahead: -1 },
  KeyA: { turn: 1 },
  ArrowLeft: { turn: 1 },
  KeyD: { turn: -1 },
  ArrowRight: { turn: -1 },
  KeyR: { head: 1 },
  KeyF: { head: -1 },
  KeyT: { lift: 1 },
  KeyG: { lift: -1 },
  ShiftLeft: { fast: true },
  ShiftRight: { fast: true },
};
const ARROWS = ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"];
const ALWAYS = ["Space", "Escape", "KeyM"];
const KEY_BUTTONS = { Space: "B", Escape: "B", KeyE: "View", KeyM: "Menu" };

function shaped(x, y) {
  const far = Math.min(1, Math.hypot(x, y));
  if (far < STICK.dead) return { x: 0, y: 0 };
  const share = ((far - STICK.dead) / (1 - STICK.dead)) ** STICK.power / Math.hypot(x, y);
  return { x: x * share, y: y * share };
}

function fromSticks(left, right) {
  const drive = shaped(left.x, left.y);
  const look = shaped(right.x, right.y);
  return { ahead: -drive.y, turn: -drive.x, head: -look.y };
}

class Controller {
  constructor(pressed) {
    this.pressed = pressed;
    this.state = "none";
    this.held = null;
    this.letGo = false;
    this.changedAt = 0;
    this.stamp = 0;
  }

  read(now) {
    const pads = [...navigator.getGamepads()].filter((pad) => pad?.connected);
    const pad = pads.find((one) => one.mapping === "standard");
    if (!pad) {
      this.state = pads.length ? "strange" : this.state === "ready" || this.state === "gone" ? "gone" : "none";
      this.held = null;
      this.letGo = false;
      return STILL;
    }
    this.report(pad, now);
    this.state = this.isUnchanged(pad, now) ? "still" : "ready";
    const wish = this.wish(pad);
    this.letGo ||= !wish.ahead && !wish.turn;
    return this.letGo && this.state === "ready" ? wish : STILL;
  }

  report(pad, now) {
    const same = this.held?.pad === pad.index;
    this.letGo &&= same;
    const since = pad.buttons.map((button, at) => {
      if (!button.pressed) return Infinity;
      return same ? Math.min(now, this.held.since[at]) : -Infinity;
    });
    this.held = { pad: pad.index, since };
    since.forEach((from, at) => {
      if (from === now && BUTTONS[at]) this.pressed(BUTTONS[at]);
    });
  }

  holds(name, now) {
    if (!this.held) return false;
    const at = BUTTONS.indexOf(name);
    const from = this.held.since[at];
    if (!Number.isFinite(from) || now - from <= STICK.holdMs) return false;
    this.held.since[at] = -Infinity;
    return true;
  }

  isUnchanged(pad, now) {
    if (pad.timestamp !== this.stamp) {
      this.stamp = pad.timestamp;
      this.changedAt = now;
    }
    const wish = this.wish(pad);
    return AXES.some((axis) => wish[axis]) && now - this.changedAt > STICK.unchangedMs;
  }

  wish(pad) {
    const [x, y, , lookY] = pad.axes;
    const down = (name) => Number(pad.buttons[BUTTONS.indexOf(name)].pressed);
    const sticks = fromSticks({ x, y }, { x: 0, y: lookY });
    return { ...sticks, lift: down("RB") - down("LB"), fast: pad.buttons[BUTTONS.indexOf("RT")].value > STICK.trigger };
  }
}

class Keyboard {
  constructor(pressed, isOn) {
    this.pressed = pressed;
    this.isOn = isOn;
    this.down = new Set();
    addEventListener("keydown", (event) => this.press(event));
    addEventListener("keyup", (event) => (event.key === "Meta" ? this.down.clear() : this.down.delete(event.code)));
  }

  letGo() {
    this.down.clear();
  }

  concerns(event) {
    if (!(event.code in KEYS || event.code in KEY_BUTTONS) || event.ctrlKey || event.altKey || event.metaKey) return false;
    if (event.code !== "Escape" && this.belongsElsewhere(event)) return false;
    return this.isOn() || ALWAYS.includes(event.code);
  }

  press(event) {
    if (!this.concerns(event)) return;
    event.preventDefault();
    if (event.repeat) return;
    if (event.code in KEYS) this.down.add(event.code);
    else this.pressed(KEY_BUTTONS[event.code]);
  }

  belongsElsewhere({ code, target }) {
    const field = target.closest?.("input");
    if (field) return Boolean(field.value) || !ARROWS.includes(code);
    return code === "Space" && !this.down.size && Boolean(target.closest?.("button"));
  }

  read() {
    return sum([...this.down].map((code) => KEYS[code]));
  }
}

class Thumb {
  constructor(element) {
    this.element = element;
    this.knob = element.querySelector(".knob");
    this.at = { x: 0, y: 0 };
    this.finger = null;
    element.addEventListener("pointerdown", (event) => this.begin(event));
    element.addEventListener("pointermove", (event) => this.move(event));
    for (const end of ["pointerup", "pointercancel", "lostpointercapture"]) {
      element.addEventListener(end, (event) => this.end(event));
    }
  }

  begin(event) {
    if (this.finger !== null || event.button !== 0) return;
    this.finger = event.pointerId;
    this.element.setPointerCapture(event.pointerId);
    this.from = { x: event.clientX, y: event.clientY };
  }

  move(event) {
    if (event.pointerId !== this.finger) return;
    const reach = this.element.clientHeight / 2;
    const x = (event.clientX - this.from.x) / reach;
    const y = (event.clientY - this.from.y) / reach;
    const over = Math.max(1, Math.hypot(x, y));
    this.at = { x: x / over, y: y / over };
    this.draw(reach);
  }

  end(event) {
    if (event.pointerId === this.finger) this.letGo();
  }

  letGo() {
    this.finger = null;
    this.at = { x: 0, y: 0 };
    this.draw(0);
  }

  draw(reach) {
    this.knob.style.transform = `translate(${this.at.x * reach}px, ${this.at.y * reach}px)`;
  }
}

class Held {
  constructor() {
    this.wishes = new Map();
  }

  bind(button, wish) {
    let least = 0;
    button.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      button.setPointerCapture(event.pointerId);
      least = performance.now() + STEP_MS;
      this.wishes.set(button, { wish, until: Infinity });
    });
    button.addEventListener("lostpointercapture", () => {
      if (this.wishes.has(button)) this.wishes.set(button, { wish, until: least });
    });
    button.addEventListener("pointercancel", () => this.wishes.delete(button));
    button.addEventListener("click", (event) => {
      if (event.detail === 0) this.wishes.set(button, { wish, until: performance.now() + STEP_MS });
    });
  }

  read(now) {
    for (const [button, { until }] of this.wishes) if (now > until) this.wishes.delete(button);
    return sum([...this.wishes.values()].map(({ wish }) => wish));
  }

  letGo() {
    this.wishes.clear();
  }
}

function sum(wishes) {
  const all = { ...STILL };
  for (const wish of wishes) {
    for (const axis of AXES) if (axis in wish) all[axis] += wish[axis];
    if (wish.fast) all.fast = true;
  }
  for (const axis of AXES) all[axis] = Math.max(-1, Math.min(1, all[axis]));
  return all;
}
