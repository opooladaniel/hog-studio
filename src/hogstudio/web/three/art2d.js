// Detailed 2D people. The pictures were generated once and come with the app, so they need no graphics card. Clothes, hair and skin are
// recoloured here for each character. Every frame follows from the time alone, like everything else in a scene.
const { sin, floor, round, max, min } = Math;
let index = null, pic = null, part = null, wide = 0;
export async function loadArt(base = new URL("./people/", import.meta.url)) {
  const get = async (name) => { const r = await fetch(new URL(name, base)); if (!r.ok) throw new Error(name); return r; };
  const pixels = async (name) => { const b = await createImageBitmap(await (await get(name)).blob(), { colorSpaceConversion: "none", premultiplyAlpha: "none" }), c = new OffscreenCanvas(b.width, b.height), g = c.getContext("2d", { willReadFrequently: true }); g.drawImage(b, 0, 0); wide = b.width; return g.getImageData(0, 0, b.width, b.height).data; };
  const [list, a, b] = await Promise.all([get("people.json").then((r) => r.json()), pixels("people.png"), pixels("parts.png")]); pic = a; part = b; index = list;
}
const BOY = { rags: "rags", cloak: "cloak", robe: "cloak", armor: "cloak", barbarian: "cloak", pirate: "cloak", ninja: "cloak", cowboy: "cloak", suit: "uniform", gentleman: "uniform", uniform: "uniform" };
const GIRL = { rags: "rags", cloak: "cloak", armor: "cloak", barbarian: "cloak", pirate: "cloak", ninja: "cloak", cowboy: "cloak", dress: "dress", robe: "dress", suit: "dress", gentleman: "dress", uniform: "dress" };
export function artName(kind, outfit) {                       // which set of pictures fits this character, or null when they aren't there
  const name = kind === "robot" || kind === "creature" ? kind : kind === "boy" ? "boy_" + (BOY[outfit] ?? "casual") : kind === "girl" ? "girl_" + (GIRL[outfit] ?? "casual") : (kind === "woman" ? "woman_" : "man_") + (outfit ?? "cloak");
  return index?.[name + "/stand"] ? name : index?.[(kind === "woman" ? "woman" : "man") + "_cloak/stand"] ? (kind === "woman" ? "woman_cloak" : "man_cloak") : null;
}
export const ART = 68;                                        // pixels in a metre: somebody standing is about 119 pixels tall
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

function dyed(m, pose) {                                       // one pose in this character's colours, made once
  m.kept ??= new Map(); const name = `${m.art}/${pose}`, at = index[name] ?? index[m.art + "/stand"]; if (m.kept.has(name)) return m.kept.get(name);
  const [x0, y0, w, h, middle, hx, hy, ax, ay] = at, c = new OffscreenCanvas(w, h), g = c.getContext("2d"), img = g.createImageData(w, h), d = img.data, level = [null, [], [], []];
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = ((y0 + y) * wide + x0 + x) * 4, k = round(part[i] / 80); if (k) level[k].push(max(pic[i], pic[i + 1], pic[i + 2])); }
  const usual = level.map((v) => (v?.length ? v.sort((a, b) => a - b)[floor(v.length * 0.7)] : 1)), want = [null, m.cloth, m.hair, m.tone].map((v) => (v ? rgb(v) : null));
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = ((y0 + y) * wide + x0 + x) * 4, o = (y * w + x) * 4, k = round(part[i] / 80), to = want[k]; d[o + 3] = pic[i + 3];
    if (!to) { d[o] = pic[i]; d[o + 1] = pic[i + 1]; d[o + 2] = pic[i + 2]; continue; }
    const f = max(pic[i], pic[i + 1], pic[i + 2]) / usual[k], light = min(0.6, max(0, f - 1)) * 0.55; for (let j = 0; j < 3; j++) { const v = to[j] * min(1, f); d[o + j] = v + (255 - v) * light; }
  }
  g.putImageData(img, 0, 0); const got = { c, w, h, middle, head: [hx - middle, h - hy], hand: [ax - middle, h - ay] }; m.kept.set(name, got); return got;
}
function pose(m, t) {                                         // which picture, and how far it is moved, in pixels
  const { doing } = m, p = t + m.ph;
  if (doing === "walk") { const k = floor(p * 4.2); return [m.back ? "back" : k % 2 && index[m.art + "/walkb"] ? "walkb" : "walk", 0, k % 2]; }
  if (doing === "run") { const k = floor(p * 7.4); return [m.back ? "back" : k % 2 && index[m.art + "/runb"] ? "runb" : "run", 0, k % 2 ? 2 : 0]; }
  if (m.back) return ["back", 0, 0];
  if (doing === "fight") { const s = sin(p * 4.2); return ["fight", round(s * 5), 0]; }
  if (doing === "magic" || doing === "sit" || doing === "kneel") return [doing, 0, 0];
  if (doing === "talk") { const g = sin(p * 0.9); return [g > 0.25 ? (floor(p * 0.9 / 6.283) % 3 === 2 && !m.holds ? "point" : "talk") : m.holds ? "talk" : "stand", 0, 0]; }
  if (m.holds && !["sword", "staff", "bag"].includes(m.holds)) return ["talk", 0, 0];
  if (doing === "stand" && !m.holds) { if (m.mood === "sad") return ["sad", 0, 0]; if (["calm", "eerie"].includes(m.mood) && m.id % 4 === 1) return ["think", 0, 0]; if (m.mood === "grand" && m.id % 3 === 0 && p % 7 < 2.4) return ["up", 0, 0]; }
  return ["stand", 0, 0];
}
export function stamp(S, m, t, item) {                        // the same job as paint() in people2d.js
  const [name, dx, up] = pose(m, t), a = dyed(m, name), o = S.o, k = S.px / ART, breath = ["walk", "run", "fight"].includes(m.doing) ? 0 : sin((t + m.ph) * 1.9) > 0.2 ? 1 : 0;
  const hand = [(a.hand[0] + dx) / ART, (a.hand[1] + up - breath) / ART], head = [(a.head[0] + dx) / ART, (a.head[1] + up - breath) / ART];
  S.start(); item?.(hand); S.finish(m.ink ?? [26, 20, 34]); o.save(); o.globalCompositeOperation = "destination-over"; o.imageSmoothingEnabled = false;
  const left = S.w / 2 + (dx - a.middle) * k, foot = S.h - round(0.14 * S.px) - up * k, cut = floor(a.h * 0.52);
  o.drawImage(a.c, 0, 0, a.w, cut, round(left), round(foot - a.h * k + breath * k), round(a.w * k), round(cut * k)); o.drawImage(a.c, 0, cut, a.w, a.h - cut, round(left), round(foot - (a.h - cut) * k), round(a.w * k), round((a.h - cut) * k)); o.restore();
  return { hand, head };
}
export const artHead = (m, doing) => { const a = dyed(m, ["sit", "kneel", "fight", "magic", "run"].includes(doing) ? doing : "stand"); return [a.head[0] / ART, a.head[1] / ART]; };
