const SEND_MS = 100;
const LOOK_MS = 500;
const PATIENCE_MS = 1500;
const NOTE_MS = 8000;
const STOP_TRIES = 4;

class Trouble extends Error {
  constructor(kind) {
    super(kind);
    this.kind = kind;
  }
}

async function send(path, options) {
  const answer = await fetch(path, {
    cache: "no-store",
    redirect: "manual",
    signal: AbortSignal.timeout(PATIENCE_MS),
    ...options,
  });
  if ([0, 401, 403].includes(answer.status)) throw new Trouble("login");
  if (answer.status >= 500) throw new Trouble("box");
  return { status: answer.status, body: await answer.json() };
}

function ask(path, key, message) {
  return send(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Cozmo": key },
    body: JSON.stringify(message),
    keepalive: true,
  });
}

class Talk {
  constructor() {
    this.key = "";
    this.state = { seat: "free", camera: "" };
    this.trouble = "";
    this.note = { name: "", until: 0 };
    this.lost = false;
    this.waits = [];
    this.sentAt = 0;
    this.busy = false;
  }

  get drives() {
    return this.key !== "";
  }

  get reachable() {
    return this.trouble === "";
  }

  notes(name) {
    this.note = { name, until: performance.now() + NOTE_MS };
  }

  forgets(name) {
    if (this.note.name === name) this.note.until = 0;
  }

  async sitDown() {
    await this.within(async () => {
      const { status, body } = await ask("/seat", "page", {});
      if (status === 200) {
        this.key = body.key;
        this.lost = false;
      } else if (body.refused && body.seat === "free") {
        this.notes("busy");
      }
      if ("seat" in body) this.state = body;
    });
  }

  say(kind, value) {
    if (this.drives) this.waits.push({ seen: this.state.tick, [kind]: value });
  }

  async tick(now, wish) {
    if (this.busy || now - this.sentAt < (this.drives ? SEND_MS : LOOK_MS)) return;
    this.sentAt = now;
    const message = this.waits.length ? this.waits.shift() : { wish };
    await this.within(() => (this.drives ? this.tell(message) : this.look()));
  }

  async within(work) {
    this.busy = true;
    try {
      await work();
      this.trouble = "";
    } catch (error) {
      this.trouble = error instanceof Trouble ? error.kind : "unreachable";
    } finally {
      this.busy = false;
    }
  }

  async tell(message) {
    const { status, body } = await ask("/wish", this.key, { seen: this.state.tick, ...message });
    if (![200, 400, 410].includes(status)) throw new Error(`answer ${status}`);
    if (status !== 410) this.state = body;
    if (body.lifted) this.waits = this.waits.filter((waiting) => !("place" in waiting));
    if (body.seat === "yours") return;
    this.key = "";
    this.waits = [];
    this.lost = true;
  }

  async look() {
    const { status, body } = await send("/state", {});
    if (status !== 200) throw new Error("no state");
    this.state = body;
  }

  async stop() {
    this.waits = [];
    for (let tries = 0; tries < STOP_TRIES; tries += 1) {
      try {
        const { status, body } = await ask("/stop", "page", {});
        if (status === 200) {
          if (body.ok) this.forgets("stopFails");
          else this.notes("stopFails");
          return;
        }
      } catch {
        this.notes("stopFails");
      }
      await new Promise((go) => setTimeout(go, SEND_MS));
    }
    this.notes("stopFails");
  }

  standStill() {
    if (this.drives) ask("/wish", this.key, { seen: this.state.tick, wish: STILL }).catch(() => undefined);
  }

  leave() {
    if (!this.drives) return;
    const key = this.key;
    this.key = "";
    this.waits = [];
    this.state = { ...this.state, seat: "free" };
    ask("/wish", key, { seen: this.state.tick, leave: true }).catch(() => undefined);
  }
}
