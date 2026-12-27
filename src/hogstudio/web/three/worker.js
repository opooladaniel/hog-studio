// Draws 3D scenes away from the page, so the app stays quick. It asks the local app for work and posts frames back.
import { Stage, W, H } from "./scenes3d.js";
import { loadModels } from "./models3d.js";
import { loadArt } from "./art2d.js";

let stage = null, broken = "";
function ready() {
  if (!stage && !broken) try { stage = new Stage(new OffscreenCanvas(W, H)); } catch (e) { broken = String(e?.message ?? e); }
  return stage;
}
const models = Promise.all([loadModels().catch((e) => console.warn("Using the simple figures:", e)), loadArt().catch((e) => console.warn("Using the drawn figures:", e))]);
const send = { "X-Hog-Studio": "1" };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

onmessage = async ({ data }) => {                                // a small picture for the Scenes tab
  await models;
  try {
    if (!ready()) throw new Error(broken);
    const px = new Uint8Array(W * H * 3); stage.draw(data.scene, data.t ?? 3, 10); stage.read(px, 0);
    const c = new OffscreenCanvas(W, H), g = c.getContext("2d"), img = g.createImageData(W, H);
    for (let i = 0, o = 0; i < px.length; i += 3, o += 4) { img.data[o] = px[i]; img.data[o + 1] = px[i + 1]; img.data[o + 2] = px[i + 2]; img.data[o + 3] = 255; }
    g.putImageData(img, 0, 0); postMessage({ id: data.id, blob: await c.convertToBlob() });
  } catch (e) { postMessage({ id: data.id, error: String(e?.message ?? e) }); }
};

let room = new Uint8Array(0);                                  // one buffer, used again for every piece
async function loop() {
  await models;
  for (;;) {
    try {
      const r = await fetch("/api/draw/next", { method: "POST", headers: send });
      if (r.status === 204) continue;
      if (!r.ok) { await wait(2000); continue; }
      const job = await r.json();
      let body, headers = send;
      try {
        if (!ready()) throw new Error(broken);
        const size = job.count * W * H * 3; if (room.length < size) room = new Uint8Array(size); body = room.subarray(0, size);
        for (let i = 0; i < job.count; i++) { stage.draw(job.scene, job.from + i / job.fps, job.length); stage.read(body, i * W * H * 3); }
      } catch (e) { body = new Uint8Array(0); headers = { ...send, "X-Problem": encodeURIComponent(String(e?.message ?? e)).slice(0, 600) }; }
      const done = await fetch("/api/draw/" + job.id, { method: "POST", headers, body }); await done.arrayBuffer();   // read to the end, or the browser keeps every piece in memory
    } catch { await wait(1500); }
  }
}
loop();
