"use strict";

const fs = require("node:fs");
const vm = require("node:vm");

const element = () => {
  const names = new Set();
  const node = {
    textContent: "",
    decodes: [],
    classList: {
      add: (name) => names.add(name),
      remove: (name) => names.delete(name),
      contains: (name) => names.has(name),
      toggle: (name, on) => (on ? names.add(name) : names.delete(name)),
    },
    removeAttribute: (name) => delete node[name],
    decode: () => new Promise((resolve, reject) => node.decodes.push({ resolve, reject })),
  };
  return node;
};

const page = (source) => {
  const parts = { ".photos": element(), "photo-a": element(), "photo-b": element(), "photo-date": element() };
  const world = { rows: [], status: 200, ticks: [], warnings: [] };
  const window = {
    setInterval: (task) => world.ticks.push(task),
    clearInterval: () => world.ticks.splice(0),
    console: { warn: (text) => world.warnings.push(text) },
  };
  const context = vm.createContext({
    window,
    Intl,
    Date,
    Promise,
    encodeURIComponent,
    document: { documentElement: { lang: "en" }, querySelector: (name) => parts[name], getElementById: (name) => parts[name] },
    fetch: async () => ({ ok: world.status === 200, status: world.status, json: async () => world.rows.slice() }),
  });
  vm.runInContext(source, context);
  const layers = [parts["photo-a"], parts["photo-b"]];
  return {
    world,
    sync: (wanted) => vm.runInContext(`photos.sync(${wanted}, 20)`, context),
    settle: () => new Promise((resolve) => setTimeout(resolve, 5)),
    decoded: () => layers.forEach((layer) => layer.decodes.splice(0).forEach((pending) => pending.resolve())),
    seen: () => ({
      fronts: layers.filter((layer) => layer.classList.contains("front")).length,
      held: layers.filter((layer) => "src" in layer).length,
      date: parts["photo-date"].textContent,
      empty: parts[".photos"].classList.contains("empty"),
    }),
  };
};

const scenes = {
  shown: async (view) => {
    view.world.rows = [{ name: "a.jpg", date: "2020-01-02" }];
    view.sync(true);
    await view.settle();
    view.decoded();
    await view.settle();
  },
  stoppedWhileDrawing: async (view) => {
    view.world.rows = [{ name: "a.jpg", date: "2020-01-02" }];
    view.sync(true);
    await view.settle();
    view.sync(false);
    view.decoded();
    await view.settle();
  },
  reopenedOnAnEmptyFolder: async (view) => {
    await scenes.stoppedWhileDrawing(view);
    view.world.rows = [];
    view.sync(true);
    await view.settle();
  },
  emptiedWhileRunning: async (view) => {
    await scenes.shown(view);
    view.world.rows = [];
    view.world.ticks.forEach((task) => task());
    await view.settle();
  },
  closedByTheServer: async (view) => {
    await scenes.shown(view);
    view.sync(false);
    view.world.status = 404;
    view.sync(true);
    await view.settle();
  },
};

const run = async () => {
  const source = fs.readFileSync(process.argv[2], "utf8");
  const results = {};
  for (const [name, scene] of Object.entries(scenes)) {
    const view = page(source);
    await scene(view);
    results[name] = view.seen();
  }
  process.stdout.write(JSON.stringify(results));
};

run();
