window.clickWhileStalled = ([chosen, milliseconds]) => {
  const real = window.fetch;
  window.fetch = async (path, options) => {
    window.fetch = real;
    document.querySelector(chosen).click();
    await new Promise((go) => setTimeout(go, milliseconds));
    return real(path, options);
  };
};
window.countLocks = () => {
  window.locks = 0;
  const request = async () => {
    window.locks += 1;
  };
  Object.defineProperty(navigator, "wakeLock", { value: { request } });
};
window.putAside = (hidden) => {
  Object.defineProperty(document, "hidden", { value: hidden, configurable: true });
  document.dispatchEvent(new Event("visibilitychange"));
};
window.sayOnBody = (name) => document.body.dispatchEvent(new Event(name, { bubbles: true }));
window.holdButton = ([at, down]) => window.button(at, down);
window.takeControllerNumber = (index) => {
  window.pad = { ...window.pad, index };
};
window.lockCount = () => window.locks;
window.stoppedTexts = (language) => WORDS[language].stopped;
