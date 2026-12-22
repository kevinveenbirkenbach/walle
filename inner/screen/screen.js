"use strict";

(() => {
  const body = document.body;
  const card = document.getElementById("card");
  const cardText = document.getElementById("card-text");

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
  };

  const source = new EventSource("/events");
  source.addEventListener("message", (event) => apply(JSON.parse(event.data)));
})();
