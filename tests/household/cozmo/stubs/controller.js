window.pad = {
  connected: true,
  mapping: "standard",
  index: 0,
  id: "invented",
  timestamp: 1,
  axes: [0, 0, 0, 0],
  buttons: Array.from({ length: 17 }, () => ({ pressed: false, value: 0 })),
};
window.plugged = false;
navigator.getGamepads = () => [null, window.plugged ? window.pad : null];
window.stick = (x, y, lookY) => {
  window.pad.axes = [x, y, 0, lookY];
  window.pad.timestamp += 1;
};
window.button = (at, down) => {
  window.pad.buttons[at] = { pressed: down, value: Number(down) };
  window.pad.timestamp += 1;
};
window.tap = async (at) => {
  window.button(at, true);
  await new Promise((go) => setTimeout(go, 60));
  window.button(at, false);
};
setInterval(() => {
  if (!window.dead) window.pad.timestamp += 1;
}, 50);
