async (a) => {
  const keys = {
    "https://cloud.veen.world": () => window.OC?.currentUser === "walle" && { requesttoken: OC.requestToken },
    "https://video.veen.world": () => localStorage.access_token && { Authorization: `Bearer ${localStorage.access_token}` },
  };
  const key = location.origin === a.origin && keys[a.origin]?.();
  if (!key) return { status: 0, body: "" };
  const bytes = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
  const options = { method: a.method, headers: { ...a.headers, ...key }, cache: "no-store" };
  if (a.data !== null) options.body = bytes(a.data);
  if (a.form !== null) {
    options.body = new FormData();
    for (const [name, value] of a.form.fields) options.body.append(name, value);
    for (const file of a.form.files) options.body.append(file.field, new Blob([bytes(file.data)], { type: file.type }), file.name);
  }
  const answer = await fetch(new URL(a.path, location.origin), options);
  const found = new Uint8Array(await answer.arrayBuffer());
  const heads = { location: answer.headers.get("location"), range: answer.headers.get("range") };
  if (a.digest) {
    const sum = new Uint8Array(await crypto.subtle.digest("SHA-256", found));
    return { status: answer.status, body: Array.from(sum, (b) => b.toString(16).padStart(2, "0")).join(""), ...heads };
  }
  let text = "";
  for (let i = 0; i < found.length; i += 32768) text += String.fromCharCode(...found.subarray(i, i + 32768));
  return { status: answer.status, body: btoa(text), ...heads };
}
