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

  const clear = () => {
    layers.forEach((layer) => {
      layer.classList.remove("front");
      layer.removeAttribute("src");
    });
    date.textContent = "";
  };

  const present = (row, layer) => {
    layers[front].classList.remove("front");
    layer.classList.add("front");
    front = layers.indexOf(layer);
    date.textContent = day.format(new Date(`${row.date}T00:00:00Z`));
  };

  const draw = (mine) => {
    const row = rows[index];
    const layer = layers[1 - front];
    layer.src = `/photo/${encodeURIComponent(row.name)}`;
    layer.decode().then(
      () => {
        if (mine === turn) {
          present(row, layer);
        }
      },
      () => {
        if (mine === turn) {
          window.console.warn(`photo ${row.name} cannot be drawn`);
        }
      },
    );
  };

  const load = async () => {
    try {
      const answer = await fetch("/photos.json");
      if (!answer.ok) {
        throw new Error(`the page server answers ${answer.status}`);
      }
      rows = await answer.json();
    } catch (error) {
      window.console.warn(`photo list cannot be loaded: ${error}`);
    }
  };

  const show = (mine) => {
    box.classList.toggle("empty", rows.length === 0);
    if (rows.length === 0) {
      clear();
    } else {
      draw(mine);
    }
  };

  const step = async (mine) => {
    index += 1;
    if (index >= rows.length) {
      await load();
      index = 0;
    }
    if (mine === turn) {
      show(mine);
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
    show(mine);
  };

  const stop = () => {
    running = false;
    turn += 1;
    window.clearInterval(timer);
    rows = [];
    box.classList.remove("empty");
    clear();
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
