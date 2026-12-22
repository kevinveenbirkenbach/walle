"use strict";

const photos = (() => {
  const box = document.querySelector(".photos");
  const layers = [document.getElementById("photo-a"), document.getElementById("photo-b")];
  const date = document.getElementById("photo-date");
  const day = new Intl.DateTimeFormat(document.documentElement.lang, { dateStyle: "long", timeZone: "UTC" });
  let rows = [];
  let index = 0;
  let front = 0;
  let timer = 0;
  let running = false;
  let turn = 0;

  const present = (row, layer) => {
    layers[front].classList.remove("front");
    layer.classList.add("front");
    front = layers.indexOf(layer);
    date.textContent = day.format(new Date(`${row.date}T00:00:00Z`));
  };

  const draw = () => {
    const row = rows[index];
    const layer = layers[1 - front];
    layer.src = `/photo/${encodeURIComponent(row.name)}`;
    layer.decode().then(() => present(row, layer), () => window.console.warn(`photo ${row.name} cannot be drawn`));
  };

  const load = async () => {
    try {
      const answer = await fetch("/photos.json");
      rows = await answer.json();
    } catch (error) {
      window.console.warn(`photo list cannot be loaded: ${error}`);
    }
    box.classList.toggle("empty", rows.length === 0);
  };

  const step = async (mine) => {
    index += 1;
    if (index >= rows.length) {
      await load();
      index = 0;
    }
    if (mine === turn && rows.length > 0) {
      draw();
    }
  };

  const start = async (seconds) => {
    running = true;
    turn += 1;
    const mine = turn;
    await load();
    if (mine !== turn) {
      return;
    }
    index = 0;
    timer = window.setInterval(() => step(mine), seconds * 1000);
    if (rows.length > 0) {
      draw();
    }
  };

  const stop = () => {
    running = false;
    turn += 1;
    window.clearInterval(timer);
    layers.forEach((layer) => layer.classList.remove("front"));
    date.textContent = "";
  };

  const sync = (wanted, seconds) => {
    if (wanted && !running) {
      start(seconds);
    }
    if (!wanted && running) {
      stop();
    }
  };

  return { sync };
})();
