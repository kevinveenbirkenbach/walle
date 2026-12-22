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
    const answer = await fetch("/photos.json");
    rows = await answer.json();
    box.classList.toggle("empty", rows.length === 0);
  };

  const step = async () => {
    index += 1;
    if (index >= rows.length) {
      await load();
      index = 0;
    }
    if (rows.length > 0) {
      draw();
    }
  };

  const start = async (seconds) => {
    running = true;
    await load();
    index = 0;
    if (rows.length > 0) {
      draw();
    }
    timer = window.setInterval(step, seconds * 1000);
  };

  const stop = () => {
    running = false;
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
