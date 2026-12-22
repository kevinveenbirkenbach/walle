"use strict";

const life = (() => {
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");
  const gaze = document.querySelector(".gaze");
  const blinking = ["idle", "listening", "thinking", "speaking"];
  const glances = [[0, 0], [26, 0], [-26, 0], [16, -14], [-16, -14], [0, 0]];
  const blinkTime = 150;
  let awake = false;
  let timers = [];

  const between = (low, high) => low + Math.random() * (high - low);

  const state = () => document.body.dataset.state;

  const later = (task, low, high) => {
    timers.push(window.setTimeout(task, between(low, high)));
  };

  const look = (x, y) => {
    gaze.style.setProperty("--look-x", String(x));
    gaze.style.setProperty("--look-y", String(y));
  };

  const blink = () => {
    if (blinking.includes(state())) {
      gaze.classList.add("blink");
      window.setTimeout(() => gaze.classList.remove("blink"), blinkTime);
    }
    later(blink, 2600, 6400);
  };

  const glance = () => {
    const [x, y] = state() === "idle" ? glances[Math.floor(Math.random() * glances.length)] : [0, 0];
    look(x, y);
    later(glance, 3800, 8200);
  };

  const rest = () => {
    timers.forEach((timer) => window.clearTimeout(timer));
    timers = [];
    gaze.classList.remove("blink");
    look(0, 0);
    awake = false;
  };

  const sync = (visible) => {
    const moving = visible && !still.matches;
    if (moving && !awake) {
      awake = true;
      later(blink, 1200, 3000);
      later(glance, 2400, 5200);
    }
    if (!moving && awake) {
      rest();
    }
  };

  return { sync };
})();
