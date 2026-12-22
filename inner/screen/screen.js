"use strict";

(() => {
  const body = document.body;
  const card = document.getElementById("card");
  const cardText = document.getElementById("card-text");
  const stage = document.getElementById("stage");
  const sign = document.getElementById("guest-sign");

  const fit = () => {
    const unit = stage.offsetHeight / 100;
    if (unit === 0) {
      return;
    }
    const plain = !card.hidden && card.dataset.alarm === "";
    const banner = body.dataset.state === "guest" && (plain || body.dataset.show === "photos");
    card.classList.remove("long");
    card.classList.toggle("long", card.scrollHeight > card.clientHeight);
    stage.style.setProperty("--free-top", banner ? String((sign.offsetTop + sign.offsetHeight) / unit) : "0");
    stage.style.setProperty("--free-bottom", plain ? String(card.offsetTop / unit) : "100");
  };

  const apply = (frame) => {
    const dark = frame.blank || frame.show === "off";
    const pictures = frame.show === "photos";
    body.dataset.state = frame.state;
    body.dataset.show = pictures ? "photos" : "face";
    body.classList.toggle("dark", dark);
    body.classList.toggle("carded", frame.card !== "");
    body.classList.toggle("alarmed", frame.alarm !== "");
    cardText.textContent = frame.card;
    card.dataset.alarm = frame.alarm;
    card.hidden = frame.card === "";
    photos.sync(pictures && !dark, frame.photo_seconds);
    life.sync(!pictures && !dark);
    fit();
  };

  window.addEventListener("resize", fit);

  const source = new EventSource("/events");
  source.addEventListener("message", (event) => apply(JSON.parse(event.data)));
})();
