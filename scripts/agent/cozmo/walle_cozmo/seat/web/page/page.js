const $ = (id) => document.getElementById(id);
const RETRY_MS = 1500;
const ANNOUNCE_MS = 150;
const SOON_FREE = 10;
const FULL_VOLTS = 3.95;
const LAYOUT = [
  ["sticks", "left", "W A S D, ← ↑ ↓ →"],
  ["head", "right", "R, F"],
  ["lift", "LB, RB", "G, T"],
  ["stop", "B", "Space"],
  ["seat", "Menu", "M"],
  ["explore", "View", "E"],
  ["fast", "RT", "Shift"],
  ["place", "cross", ""],
];
const CROSS = { Up: "↑", Right: "→", Down: "↓", Left: "←" };
const STEPS = {
  ahead: { ahead: 0.6 },
  back: { ahead: -0.6 },
  left: { turn: 0.6 },
  right: { turn: -0.6 },
  headUp: { head: 0.6 },
  headDown: { head: -0.6 },
  liftUp: { lift: 1 },
  liftDown: { lift: -1 },
};

const talk = new Talk();
const held = new Held();
const thumbs = { drive: new Thumb($("pad-drive")), head: new Thumb($("pad-head")) };
const controller = new Controller((name) => press(name));
const keyboard = new Keyboard((name) => press(name), () => talk.drives);
let words = navigator.language.startsWith("de") ? WORDS.de : WORDS.en;
let actions = [];
let streams = 0;
let askedAt = -RETRY_MS;
let told = 0;
let asksAgain = false;
let said = "";

function filled(text, values) {
  return text.replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

function write(id, text) {
  if ($(id).textContent !== text) $(id).textContent = text;
}

function asksPlace() {
  return talk.drives && (asksAgain || talk.state.place === "") && !talk.state.lifted;
}

function standsOn(place) {
  asksAgain = false;
  talk.say("place", place);
}

function askAgain() {
  letGo();
  asksAgain = true;
}

function press(name) {
  if (name === "B") stop();
  else if (name === "Menu") changeSeat();
  else if (!talk.drives) return;
  else if (name === "View") explore();
  else if (asksPlace() && name === "Left") standsOn("table");
  else if (!asksPlace() || name !== "Right") {
    const action = actions.find((one) => one.button === name);
    if (action) talk.say("do", action.name);
  }
}

function stop() {
  letGo();
  talk.stop();
}

function letGo() {
  held.letGo();
  thumbs.drive.letGo();
  thumbs.head.letGo();
}

function changeSeat() {
  if (talk.drives) talk.leave();
  else talk.sitDown().then(begin);
}

function begin() {
  if (!talk.drives) return;
  told = talk.state.done.number;
  keepAwake();
}

function keepAwake() {
  if (talk.drives && !document.hidden) navigator.wakeLock?.request("screen").catch(() => undefined);
}

function isCameraOff() {
  return ["off", "searching"].includes(talk.state.camera);
}

function explore() {
  talk.say("explore", !talk.state.explores);
}

function wished(now) {
  const { drive, head } = thumbs;
  const glass = fromSticks(drive.at, { x: 0, y: head.at.y });
  const all = sum([controller.read(now), keyboard.read(), glass, held.read(now)]);
  if (!asksPlace()) return all;
  if (controller.holds("Right", now)) standsOn("floor");
  return asksAgain ? STILL : all;
}

function savePhoto() {
  const picture = $("picture");
  const canvas = document.createElement("canvas");
  canvas.width = picture.naturalWidth;
  canvas.height = picture.naturalHeight;
  canvas.getContext("2d").drawImage(picture, 0, 0);
  canvas.toBlob((blob) => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `cozmo-${new Date().toISOString().replaceAll(":", "-").slice(0, 19)}.jpg`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), RETRY_MS);
  }, "image/jpeg");
}

function openStream(now) {
  const picture = $("picture");
  const allowed = ["", "nobody"].includes(talk.state.camera) && !document.hidden && talk.reachable;
  if (!allowed) {
    if (picture.hasAttribute("src")) picture.removeAttribute("src");
    askedAt = now - RETRY_MS;
  } else if (!isSeen() && now - askedAt > RETRY_MS && (!picture.hasAttribute("src") || hasEnded())) {
    askedAt = now;
    streams += 1;
    picture.src = `/picture?${streams}`;
  }
}

function hasEnded() {
  return $("picture").complete || $("picture").naturalWidth === 1;
}

function isSeen() {
  return $("picture").hasAttribute("src") && $("picture").naturalWidth > 1;
}

function statusText() {
  const { state } = talk;
  if (performance.now() < talk.note.until) return words[talk.note.name];
  if (!talk.reachable) return words[talk.trouble];
  if (talk.lost && state.seat === "free" && state.robot === "awake") return words.seatLost;
  const seat = { yours: words.seatYours, taken: words.seatTaken, free: words.seatFree }[state.seat];
  const robot = { asleep: words.asleep, silent: words.silent }[state.robot];
  return robot ? `${seat} ${robot}` : seat;
}

function noticeText() {
  const { state } = talk;
  if (!talk.drives) return "";
  if (state.home) return words.home;
  if (state.late) return words.late;
  if (state.explores) return filled(words.exploring, { n: Math.ceil(state.explores / 60) });
  if (state.why === "ground" && state.edge) return words.why.trapped;
  if (state.why) return words.why[state.why];
  if (state.frees_in <= SOON_FREE) return words.freesIn;
  if (state.stopped) return words.stopped[state.stopped];
  return "";
}

function batteryText() {
  const { battery, low } = talk.state;
  if (!battery) return "";
  if (low) return words.battery.low;
  return battery < FULL_VOLTS ? words.battery.half : words.battery.full;
}

function drawState() {
  write("status", statusText());
  write("battery", batteryText());
  write("notice", noticeText());
  write("controller", words.pad[controller.state]);
  drawButtons(talk.state);
  drawPlace(talk.state);
}

function drawPlace(state) {
  const focused = document.activeElement;
  const moves = focused.matches(":focus-visible") && $(asksPlace() ? "where" : "place").contains(focused);
  $("place").hidden = !asksPlace();
  $("where").hidden = !talk.drives || !state.place || asksPlace();
  if (state.place) write("where", words.where[state.place]);
  if (moves) ["place-table", "where", "seat"].map($).find((one) => one.offsetParent).focus();
}

function drawButtons(state) {
  write("seat", talk.drives ? words.leave : words.take);
  $("seat").disabled = !talk.drives && (state.seat !== "free" || state.robot !== "awake");
  write("explore", state.explores ? words.exploreEnds : words.explore);
  $("explore").setAttribute("aria-pressed", String(Boolean(state.explores)));
  $("camera").setAttribute("aria-pressed", String(!isCameraOff()));
  $("photo").disabled = $("picture").hidden;
  for (const button of document.querySelectorAll("[data-drives]")) button.disabled = !talk.drives;
}

function drawPicture() {
  const seen = isSeen();
  $("picture").hidden = !seen;
  $("dark").hidden = seen;
  if (!seen) write("dark", words.dark[talk.state.camera === "" ? "nobody" : talk.state.camera]);
}

function drawDone() {
  const { done } = talk.state;
  if (!done || done.number === told) return;
  told = done.number;
  write("done", "");
  write("reason", "");
  if (!done.number) return;
  const action = actions.find((one) => one.name === done.name);
  const name = action ? action[document.documentElement.lang] : words.say;
  if (done.ok && !action && $("say-text").value === said) $("say-text").value = "";
  setTimeout(() => {
    write("done", filled(done.ok ? words.worked : words.failed, { name }));
    if (!done.ok) write("reason", done.sentence);
  }, ANNOUNCE_MS);
}

function control(name) {
  if (name in CROSS) return `${words.controls.cross} ${CROSS[name]}`;
  return name in words.controls ? words.controls[name] : name;
}

function row(cells) {
  const line = document.createElement("tr");
  line.append(...cells.map((text) => Object.assign(document.createElement("td"), { textContent: text })));
  return line;
}

function drawWords() {
  const lang = words === WORDS.de ? "de" : "en";
  document.documentElement.lang = lang;
  const texts = {
    "view-name": "view", "tools-name": "tools", stop: "stop", "pad-drive-name": "drive", "pad-head-name": "head",
    "lift-up": "liftUp", "lift-down": "liftDown", camera: "camera", photo: "photo", "say-name": "sayLabel",
    "say-send": "saySend", "place-question": "place", "place-table": "table", "place-floor": "floor",
    "place-hint": "placeHint", "steps-name": "steps", "steps-hint": "stepsHint", "layout-name": "layout",
    "layout-pad": "layoutPad", "layout-key": "layoutKey", "layout-does": "layoutDoes", language: "language",
  };
  for (const [id, name] of Object.entries(texts)) write(id, words[name]);
  write("done", "");
  write("reason", "");
  $("language").lang = lang === "de" ? "en" : "de";
  $("picture").alt = words.view;
  $("pad-drive").setAttribute("aria-label", words.drive);
  $("pad-head").setAttribute("aria-label", words.head);
  for (const button of $("steps").children) button.textContent = words.step[button.dataset.step];
  for (const button of $("actions").children) {
    const action = actions.find((one) => one.name === button.dataset.action);
    button.textContent = `${action.icon} ${action[lang]}`;
  }
  const own = actions.map((action) => row([control(action.button), "", action[lang]]));
  const keys = (key) => (key in words.keys ? words.keys[key] : key);
  $("layout").replaceChildren(...LAYOUT.map(([does, pad, key]) => row([control(pad), keys(key), words.does[does]])), ...own);
}

function newButton(dataset) {
  const button = Object.assign(document.createElement("button"), { type: "button", className: "button" });
  Object.assign(button.dataset, dataset, { drives: "" });
  return button;
}

async function loadActions() {
  try {
    actions = await (await fetch("/actions")).json();
  } catch {
    setTimeout(loadActions, RETRY_MS);
    return;
  }
  const buttons = actions.map(({ name }) => {
    const button = newButton({ action: name });
    button.addEventListener("click", () => talk.say("do", name));
    return button;
  });
  $("actions").replaceChildren(...buttons);
  drawWords();
}

function bind() {
  for (const [name, wish] of Object.entries(STEPS)) {
    const button = newButton({ step: name });
    held.bind(button, wish);
    $("steps").append(button);
  }
  held.bind($("lift-up"), { lift: 1 });
  held.bind($("lift-down"), { lift: -1 });
  for (const id of ["lift-up", "lift-down", "explore", "camera", "say-send"]) $(id).dataset.drives = "";
  const clicks = {
    stop,
    seat: (event) => event.detail < 2 && changeSeat(),
    explore,
    photo: savePhoto,
    camera: () => talk.say("camera", isCameraOff()),
    "place-table": () => standsOn("table"),
    "place-floor": () => standsOn("floor"),
    where: askAgain,
    language: () => {
      words = words === WORDS.de ? WORDS.en : WORDS.de;
      drawWords();
    },
  };
  for (const [id, act] of Object.entries(clicks)) $(id).addEventListener("click", act);
  $("say").addEventListener("submit", (event) => {
    event.preventDefault();
    const text = $("say-text").value;
    if (!/[\p{L}\p{N}\p{P}\p{S}]/u.test(text)) return;
    said = text;
    talk.say("say", text);
  });
}

function rest() {
  letGo();
  keyboard.letGo();
  talk.standStill();
}

function live(now) {
  talk.tick(now, document.hidden ? STILL : wished(now));
  openStream(now);
  drawPicture();
  drawState();
  drawDone();
  requestAnimationFrame(live);
}

bind();
drawWords();
loadActions();
addEventListener("gamepaddisconnected", rest);
addEventListener("blur", rest);
addEventListener("contextmenu", (event) => {
  if (event.pointerType !== "touch") rest();
  else if (!event.target.closest("input")) event.preventDefault();
});
addEventListener("pagehide", () => talk.leave());
document.addEventListener("visibilitychange", () => {
  if (document.hidden) rest();
  openStream(performance.now());
  keepAwake();
});
requestAnimationFrame(live);
