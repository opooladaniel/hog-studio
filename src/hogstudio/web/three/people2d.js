// 2D pixel characters, drawn in code and stood in the scene like paper figures. They use the same looks as the 3D people.
// Sizes are in metres with the feet at 0, so one drawing works at any pixel size.
import * as T from "./three.module.min.js";
import { ART, artHead, artName, stamp } from "./art2d.js";
const { sin, cos, abs, max, min, floor, round, PI } = Math, TAU = PI * 2;

const FINE = { fine: 74, medium: 46, chunky: 27 };            // pixels in a metre
const WIDE = 2.3, TALL = 2.5, FOOT = 0.14;                    // the sheet one figure is drawn on
const shade = (hex, k) => { const c = new T.Color(hex); return "#" + (k < 1 ? c.multiplyScalar(k) : c.lerp(new T.Color("#ffffff"), k - 1)).getHexString(); };
const either = (list, id) => list[id % list.length];
const TROUSERS = ["#33415c", "#3a3a44", "#4a3e34", "#46523e"], EARTH = ["#6a5242", "#56564a", "#4a586c", "#6c5660"];
const LEATHER = "#4a3024", METAL = "#a9b4c8", GOLD = "#d8b04a";

// What each outfit is made of. c is the character's colour, d the second one.
const WEAR = {
  casual: (c, d, id) => ({ top: c, legs: either(TROUSERS, id), belt: "#3a2c26", collar: shade(c, 0.7) }),
  suit: (c, d) => ({ top: d, legs: d, shirt: "#efece4", tie: c, coat: 0.12 }),
  gentleman: (c, d) => ({ top: d, legs: "#33303c", shirt: "#efece4", tie: c, coat: 0.3, hat: "top", hatColour: "#24222c" }),
  uniform: (c, d) => ({ top: c, legs: d, belt: "#2a2430", buttons: GOLD, hat: "cap", hatColour: d, boots: "#1e1a22" }),
  armor: (c) => ({ top: METAL, legs: "#6d7688", plate: true, sash: c, hat: "helm", hatColour: METAL, plume: c, boots: "#58607a" }),
  robe: (c, d, id, name, look) => ({ top: c, legs: d, skirt: [0.06, 0.34], belt: GOLD, wide: true, trim: GOLD, hat: /wizard|witch|mage|sorcer|warlock|magus/i.test(name) ? "wizard" : null, hatColour: d }),
  dress: (c, d) => ({ top: c, legs: d, skirt: [0.1, 0.42], belt: "#efe2b8", bare: true, trim: shade(c, 1.35) }),
  cloak: (c, d, id) => ({ top: either(EARTH, id), legs: "#3a3032", belt: "#8a5c36", cape: c, hood: d, boots: "#3a2820" }),
  rags: () => ({ top: "#8a745c", legs: "#5e5142", belt: "#3c3028", torn: true, bare: true, boots: null }),
  spacesuit: (c) => ({ top: "#e4e8f0", legs: "#d2d8e4", belt: c, stripe: c, glass: true, boots: "#8b93a6", pack: "#aab0c0", gloves: "#8b93a6" }),
  doctor: (c, d) => ({ top: "#eef2f4", legs: d, shirt: c, coat: 0.34, tie: null, tube: "#3a4252" }),
  worker: (c) => ({ top: "#e4ddcc", legs: "#3f5470", vest: c, belt: LEATHER, hat: "hard", hatColour: "#e8bc3e", boots: "#6a4a2c" }),
  cowboy: (c) => ({ top: "#d8c6a0", legs: "#4a3a52", vest: c, belt: LEATHER, scarf: "#b23a3e", hat: "wide", hatColour: "#7a5234", boots: "#5a3820" }),
  pirate: (c, d) => ({ top: "#e8dcc0", legs: d, vest: c, coat: 0.3, coatColour: c, belt: GOLD, hat: "pirate", hatColour: "#2a2430", boots: "#2a2026" }),
  ninja: (c) => ({ top: "#2c2a36", legs: "#2c2a36", belt: c, wrap: "#2c2a36", band: c, boots: "#1c1a24" }),
  chef: (c) => ({ top: "#f2f0ea", legs: "#6a6a76", buttons: "#8a8a92", scarf: c, hat: "chef", hatColour: "#ffffff" }),
  barbarian: (c, d) => ({ top: d, legs: "#5a4636", belt: LEATHER, fur: "#8a7458", bare: true, hat: "fur", hatColour: "#6c5a44", boots: "#6c5a44" }),
};

// ------------------------------------------------------------------ one drawing
class Sheet {
  constructor(px) {
    this.px = px; this.w = round(WIDE * px); this.h = round(TALL * px); this.big = 3;
    this.rough = new OffscreenCanvas(this.w * this.big, this.h * this.big); this.g = this.rough.getContext("2d");
    this.canvas = new OffscreenCanvas(this.w, this.h); this.o = this.canvas.getContext("2d", { willReadFrequently: true });
  }
  start() { const k = this.px * this.big, g = this.g; g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, this.rough.width, this.rough.height); g.setTransform(k, 0, 0, -k, this.rough.width / 2, this.rough.height - FOOT * k); g.lineCap = g.lineJoin = "round"; }
  shape(points, color, lit = true) {                          // filled, with a darker side and a light edge
    const g = this.g, p = new Path2D(); points.forEach(([x, y], i) => (i ? p.lineTo(x, y) : p.moveTo(x, y))); p.closePath(); this.fill(p, color, lit);
  }
  fill(p, color, lit = true) {
    const g = this.g; g.fillStyle = color; g.fill(p); if (!lit) return;
    g.save(); g.clip(p); g.globalCompositeOperation = "source-atop"; g.strokeStyle = shade(color, 0.74); g.lineWidth = 0.1; g.translate(0.035, 0.022); g.stroke(p); g.translate(-0.07, -0.05); g.strokeStyle = shade(color, 1.16); g.lineWidth = 0.022; g.restore();
  }
  round(x, y, rx, ry, color, lit = true, turn = 0) { const p = new Path2D(); p.ellipse(x, y, rx, ry, turn, 0, TAU); this.fill(p, color, lit); }
  limb(points, width, color) {
    const g = this.g, line = (dx, w, c) => { g.strokeStyle = c; g.lineWidth = w; g.beginPath(); points.forEach(([x, y], i) => (i ? g.lineTo(x + dx, y) : g.moveTo(x + dx, y))); g.stroke(); };
    line(0, width, shade(color, 0.76)); line(width * 0.13, width * 0.72, color);
  }
  line(points, width, color) { const g = this.g; g.strokeStyle = color; g.lineWidth = width; g.beginPath(); points.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y))); g.stroke(); }
  finish(ink) {                                               // one sample for each pixel keeps the edges hard, then a drawn outline
    const { w, h, o } = this; o.clearRect(0, 0, w, h); o.imageSmoothingEnabled = false; o.drawImage(this.rough, 0, 0, w, h);
    const img = o.getImageData(0, 0, w, h), d = img.data, solid = new Uint8Array(w * h);
    for (let i = 0; i < w * h; i++) { solid[i] = d[i * 4 + 3] > 110 ? 1 : 0; d[i * 4 + 3] = solid[i] * 255; }
    if (ink) for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = y * w + x; if (solid[i]) continue; if (x && solid[i - 1] || x < w - 1 && solid[i + 1] || y && solid[i - w] || y < h - 1 && solid[i + w]) { d[i * 4] = ink[0]; d[i * 4 + 1] = ink[1]; d[i * 4 + 2] = ink[2]; d[i * 4 + 3] = 255; } }
    o.putImageData(img, 0, 0);
  }
}

// Where every joint is, for what they are doing at time t. All of it follows from the time alone.
function stance(doing, t, ph, up) {
  const breath = 0.008 * sin(t * 1.9 + ph), p = { hip: 0.72 + breath * 0.4, lean: 0, bob: breath, a: [-0.12, 0.1], b: [0.16, 0.22], l: [0.05, 0], r: [-0.07, 0], tilt: 0.02 * sin(t * 0.6 + ph) };
  if (doing === "walk" || doing === "run") {
    const run = doing === "run", w = t * (run ? 10.5 : 5.6) + ph, s = sin(w), k = run ? 0.95 : 0.52;
    Object.assign(p, { hip: 0.71 + (run ? 0.05 : 0.02) * abs(cos(w)), lean: run ? 0.17 : 0.05, l: [s * k, max(0, -cos(w)) * (run ? 1.5 : 0.75)], r: [-s * k, max(0, cos(w)) * (run ? 1.5 : 0.75)], a: [s * k * 0.9, run ? 1.3 : 0.3], b: [-s * k * 0.9, run ? 1.3 : 0.3] });
  } else if (doing === "talk") { const g = max(0, sin(t * 0.9 + ph)) * (0.7 + 0.3 * sin(t * 3.1 + ph)); p.b = [0.16 + 0.75 * g, 0.22 + 0.7 * g]; }
  else if (doing === "sit") Object.assign(p, { hip: 0.5, sit: true, a: [0.42, 0.75], b: [0.5, 0.7] });
  else if (doing === "kneel") Object.assign(p, { hip: 0.42, kneel: true, a: [0.55, 0.6], b: [0.7, 0.5], lean: 0.12 });
  else if (doing === "fight") { const s = sin(t * 4.2 + ph); Object.assign(p, { lean: 0.1 + 0.07 * s, l: [0.5, 0.35], r: [-0.45, 0.1], a: [-0.5, 1.2], b: [1.35 + 0.85 * s, 0.35 - 0.2 * s], hip: 0.66 }); }
  else if (doing === "magic") Object.assign(p, { b: [1.45 + 0.08 * sin(t * 2.3), 0.12], a: [-0.35, 0.5], l: [0.16, 0], r: [-0.16, 0] });
  if (up && ["stand", "talk"].includes(doing)) p.b = up;
  return p;
}
const HOLD = { cup: [0.5, 1.35], phone: [0.55, 1.5], book: [0.5, 1.2], letter: [0.55, 1.3], gun: [1.35, 0.1], torch: [0.7, 0.9], lantern: [0.6, 0.55], sword: [0.35, 0.6], staff: [0.5, 0.75], bag: [0.12, 0.05] };

function paint(sheet, m, t) {                                  // m: everything that stays the same about this person
  const { wear: W, skin, hair, kind, head: H, back, doing } = m, p = stance(doing, t, m.ph, HOLD[m.holds]), S = sheet; S.start();
  const g = S.g, slim = m.female ? 0.9 : 1, skinDark = shade(skin, 0.76), robot = kind === "robot", beast = kind === "creature";
  const hip = [0, p.hip], chest = [p.lean * 0.5 + 0, p.hip + 0.44 + p.bob], neck = [chest[0] + p.lean * 0.12, chest[1] + 0.07], R = 0.2 * H, headAt = [neck[0] + 0.03 + p.lean * 0.1, neck[1] + R * 0.86];
  const bend = (from, a, b, l1, l2) => { const m1 = [from[0] + sin(a) * l1, from[1] - cos(a) * l1]; return [from, m1, [m1[0] + sin(a + b) * l2, m1[1] - cos(a + b) * l2]]; };
  const legLong = 0.36;
  const leg = (side, [a, b], x) => {
    const top = [hip[0] + x, hip[1]], boots = W.boots === undefined ? "#2e2630" : W.boots ?? skin; let pts = p.sit ? [top, [top[0] + 0.36, top[1] + 0.02], [top[0] + 0.38, 0.05]] : p.kneel ? (side ? [top, [top[0] + 0.3, 0.36], [top[0] + 0.28, 0.05]] : [top, [top[0] - 0.02, 0.09], [top[0] - 0.34, 0.08]]) : bend(top, a, -b, legLong, legLong * 0.92);
    const c = side ? W.legs : shade(W.legs, 0.8); S.limb(pts, 0.155 * slim, c); if (W.torn) S.limb([pts[1], pts[2]], 0.1, side ? skin : skinDark);
    const [fx, fy] = pts[2]; if (W.boots !== undefined && W.boots) S.limb([[(pts[1][0] + fx * 2) / 3, (pts[1][1] + fy * 2) / 3], [fx, fy]], 0.16 * slim, boots); S.round(fx + 0.05, fy - 0.005, 0.115, 0.06, side ? boots : shade(boots, 0.8));
  };
  const shoulder = 0.17 * slim, hands = W.gloves ?? (robot ? METAL : skin);
  const arm = (front, [a, b]) => {
    const from = [chest[0] + (front ? 0.02 : 0.03) + (back ? (front ? shoulder : -shoulder) : front ? -shoulder * 0.62 : shoulder * 0.92), chest[1] - 0.05], pts = bend(from, a + p.lean, b, 0.21, 0.2), sleeve = W.coatColour ?? (W.fur ? skin : W.vest ? W.top : W.top), c = front ? sleeve : shade(sleeve, 0.8), s = front ? hands : shade(hands, 0.8);
    if (W.bare) { S.limb(pts, 0.1, front ? skin : skinDark); S.limb([pts[0], [(pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2]], 0.13, W.fur ?? c); } else S.limb(pts, W.wide ? 0.165 : 0.125, c);
    if (W.plate) S.round(from[0], from[1] + 0.02, 0.11, 0.09, front ? METAL : shade(METAL, 0.8)); S.round(pts[2][0], pts[2][1], 0.06, 0.06, s); return pts;
  };

  if (W.cape && !p.sit) { const sway = 0.03 * sin(t * 1.4 + m.ph) + (doing === "run" ? 0.22 : doing === "walk" ? 0.09 : 0); S.shape([[chest[0] - 0.17, chest[1] + 0.05], [chest[0] + 0.15, chest[1] + 0.05], [0.2 - sway, 0.16], [-0.02 - sway, 0.13], [-0.3 - sway * 1.6, 0.19 + sway * 0.4]], shade(W.cape, back ? 1 : 0.82)); }
  if (W.pack) S.round(chest[0] - (back ? 0 : 0.2), chest[1] - 0.1, back ? 0.17 : 0.12, 0.2, W.pack);
  const other = back ? null : arm(false, p.a); leg(0, p.r, back ? -0.08 : 0.055); leg(1, p.l, back ? 0.08 : -0.055);
  // body
  const b = (x, y) => [hip[0] + (chest[0] - hip[0]) * y + x * slim, hip[1] + (chest[1] - hip[1]) * y], waist = m.female ? 0.125 : 0.155;
  const torso = [b(-0.155, -0.12), b(-waist, 0.35), b(-0.185, 0.88), b(-0.11, 1.12), b(0.13, 1.12), b(0.19, 0.88), b(waist, 0.35), b(0.155, -0.12)];
  S.shape(torso, W.shirt && W.coat && !W.coatColour ? W.top : W.top);
  if (W.skirt) { const [low, wide] = W.skirt, y = p.sit ? 0.32 : p.kneel ? 0.05 : low, sw = 0.02 * sin(t * 1.3 + m.ph); S.shape([b(-waist, 0.32), b(waist, 0.32), [wide * 0.85 + sw + (p.sit ? 0.2 : 0), y], [-wide * 0.85 + sw, y]], W.top); if (W.trim) S.line([[wide * 0.8 + sw + (p.sit ? 0.2 : 0), y + 0.03], [-wide * 0.8 + sw, y + 0.03]], 0.035, W.trim); }
  if (W.coat) { const cc = W.coatColour ?? W.top, low = max(0.1, p.hip - W.coat - 0.06); S.shape([b(-0.16, 0.2), b(-0.02, 0.2), [-0.03, low], [-0.23, low]], cc); S.shape([b(0.06, 0.2), b(0.16, 0.2), [0.23, low], [0.1, low]], cc); }
  if (!back) {
    if (W.shirt) S.shape([b(-0.03, 1.12), b(0.13, 1.12), b(0.07, 0.4)], W.shirt, false); if (W.tie) S.line([b(0.055, 1.0), b(0.065, 0.55)], 0.045, W.tie);
    if (W.vest) { S.shape([b(-0.185, 0.88), b(-0.11, 1.12), b(-0.01, 1.1), b(0.0, 0.1), b(-0.155, 0.1)], W.vest); S.shape([b(0.19, 0.88), b(0.13, 1.12), b(0.1, 1.1), b(0.1, 0.1), b(0.155, 0.1)], W.vest); }
    if (W.plate) { S.round(...b(0.03, 0.72), 0.12, 0.12, shade(METAL, 1.15)); S.line([b(-0.12, 0.98), b(0.14, 0.4)], 0.05, W.sash); }
    if (W.buttons) for (const y of [0.42, 0.62, 0.82]) S.round(...b(0.06, y), 0.018, 0.018, W.buttons, false); if (W.stripe) { S.line([b(-0.13, 0.75), b(0.15, 0.75)], 0.05, W.stripe); S.shape([b(-0.02, 0.62), b(0.11, 0.62), b(0.11, 0.42), b(-0.02, 0.42)], "#6d7688", false); S.round(...b(0.02, 0.52), 0.016, 0.016, "#7df0a0", false); S.round(...b(0.07, 0.52), 0.016, 0.016, "#ff8a6a", false); }
    if (W.collar) S.line([b(-0.05, 1.08), b(0.05, 1.0), b(0.13, 1.08)], 0.03, W.collar); if (W.tube) S.line([b(-0.05, 1.08), b(0.0, 0.7), b(0.08, 0.7), b(0.12, 1.08)], 0.022, W.tube);
    if (W.torn) S.shape([b(-0.05, 0.62), b(0.05, 0.62), b(0.05, 0.42), b(-0.05, 0.42)], shade(W.top, 0.72), false);
  } else if (W.vest) S.shape(torso, W.vest);
  if (W.fur) { S.line([b(-0.17, 0.98), b(0.18, 0.98)], 0.13, W.fur); S.line([b(-0.16, 1.02), b(0.17, 1.02)], 0.04, shade(W.fur, 1.2)); }
  if (W.belt) { S.line([b(-waist * 0.96, 0.24), b(waist * 0.96, 0.24)], 0.055, W.belt); if (!back && !W.skirt) S.round(...b(0.05, 0.24), 0.028, 0.026, GOLD, false); }
  if (W.cape) { S.line([b(-0.16, 1.04), b(0.17, 1.04)], 0.1, W.cape); if (!back) { S.shape([b(-0.21, 1.02), b(-0.1, 1.06), b(-0.12, 0.2), b(-0.25, 0.0)], W.cape); S.round(...b(0.07, 1.0), 0.03, 0.03, GOLD, false); } else S.shape([b(-0.2, 1.08), b(0.2, 1.08), [0.27, 0.16], [-0.27, 0.16]], W.cape); }

  // head
  const [hx, hy] = headAt, q = (x, y) => [hx + x * R, hy + y * R], tilt = p.tilt; g.save(); g.translate(hx, hy); g.rotate(tilt); g.translate(-hx, -hy);
  const st = m.hairstyle, covered = W.hood && m.hood, hc = hair, bald = st === "bald" || !hair;
  if (!bald && !covered && !robot) { if (st === "long") S.shape([q(-1.02, 0.35), q(-0.2, 0.9), q(0.45, 0.2), q(0.3, -1.0), q(-0.2, -1.9), q(-1.15, -1.75)], shade(hc, 0.82)); if (st === "ponytail") { const w = 0.12 * sin(t * 2.1 + m.ph) - (doing === "run" ? 0.5 : 0); S.shape([q(-0.8, 0.55), q(-1.35 + w, 0.35), q(-1.55 + w, -0.9), q(-1.2 + w, -1.5), q(-1.05, -0.4)], hc); } if (st === "bun") S.round(...q(-0.85, 0.85), R * 0.42, R * 0.4, hc); if (st === "curly") for (const [x, y, r] of [[-0.95, -0.1, 0.42], [-0.8, -0.6, 0.38], [-1.0, 0.4, 0.42]]) S.round(...q(x, y), R * r, R * r, shade(hc, 0.86)); }
  if (robot) {
    S.shape([q(-0.85, 0.85), q(0.95, 0.85), q(1.0, -0.75), q(-0.8, -0.75)], METAL); S.line([q(0.05, 0.9), q(0.05, 1.4)], 0.03, "#6a7080"); S.round(...q(0.05, 1.45), 0.035, 0.035, m.colour, false); if (!back) { S.shape([q(-0.25, 0.4), q(0.98, 0.4), q(0.98, -0.15), q(-0.25, -0.15)], "#1f2734", false); const eye = (t + m.ph) % 3.7 < 0.13 ? 0.03 : 0.15; for (const x of [0.1, 0.66]) S.round(...q(x, 0.13), R * 0.13, R * eye, "#7fe8ff", false); }
  } else {
    if (beast) for (const k of back ? [-1, 1] : [-1]) { S.shape([q(k * 0.85, 0.35), q(k * 1.75, 0.55), q(k * 0.8, -0.2)], skinDark); }
    S.round(hx, hy, R, R * 0.98, skin); if (!back) S.round(...q(-0.42, -0.08), R * 0.15, R * 0.2, skinDark, false);
    if (!back) {
      const shut = (t + m.ph) % 3.7 < 0.13, eye = beast ? "#ffd84a" : "#241a22";
      for (const x of [0.18, 0.72]) { if (shut) S.line([q(x - 0.1, 0), q(x + 0.1, 0)], 0.014, "#241a22"); else { S.round(...q(x, 0.0), R * 0.12, R * 0.19, eye, false); S.round(...q(x + 0.04, 0.07), R * 0.045, R * 0.055, beast ? "#241a22" : "#ffffff", false); if (m.female) S.line([q(x - 0.13, 0.19), q(x + 0.12, 0.22)], 0.014, "#241a22"); } }
      const brow = { tense: 0.08, sad: -0.1, eerie: -0.08 }[m.mood] ?? 0; for (const [x, k] of [[0.18, 1], [0.72, -1]]) S.line([q(x - 0.15, 0.36 + brow * k * 0.8), q(x + 0.13, 0.36 - brow * k * 0.8)], 0.02, hair ? shade(hair, 0.7) : "#4a3a34");
      const open = doing === "talk" ? max(0, sin(floor(t * 12) * 0.92 + m.ph) * sin(t * 1.3 + m.ph)) : 0; if (!W.wrap) { if (open > 0.25) S.round(...q(0.48, -0.44), R * 0.12, R * 0.12 * (0.6 + open), "#6a2a30", false); else S.line([q(0.36, -0.42 - (m.mood === "sad" ? 0.05 : 0)), q(0.6, -0.42 + (m.mood === "sad" ? -0.02 : 0.03))], 0.016, "#7a3a3a"); }
      if (!beast) for (const x of [-0.02, 0.88]) S.round(...q(x, -0.24), R * 0.1, R * 0.06, shade(skin, 0.9), false); if (m.child) S.round(...q(0.46, -0.16), R * 0.05, R * 0.04, skinDark, false);
      if (beast) for (const x of [0.36, 0.62]) S.shape([q(x - 0.05, -0.42), q(x + 0.05, -0.42), q(x, -0.24)], "#f0ead0", false);
      if (m.beard && hair) { S.shape([q(-0.5, -0.2), q(-0.1, -0.35), q(0.3, -0.27), q(0.7, -0.27), q(0.94, -0.3), q(0.8, -0.95), q(0.42, m.beard === "long" ? -2.0 : -1.15), q(-0.1, -1.0)], hc); S.line([q(0.36, -0.52), q(0.6, -0.5)], 0.016, "#5a2a2a"); }
    }
    if (beast) for (const x of back ? [-0.5, 0.5] : [-0.35, 0.5]) S.shape([q(x - 0.13, 0.8), q(x + 0.15, 0.85), q(x + 0.05, 1.35)], "#d8cfb0");
    if (!bald && !covered && !beast) {
      if (back) S.round(hx, hy + R * 0.1, R * 1.07, R * (st === "short" ? 0.98 : 1.05), hc);
      else { const p2 = new Path2D(), at = (x, y) => p2.lineTo(...q(x, y)); p2.moveTo(...q(-0.62, -0.42)); at(-1.0, -0.35); at(-1.1, 0.2); at(-0.92, 0.75); at(-0.4, 1.12); at(0.25, 1.16); at(0.8, 0.88); at(1.02, 0.42); at(0.85, 0.36); if (st === "curly") { at(0.6, 0.62); at(0.45, 0.42); at(0.2, 0.66); at(0.0, 0.42); } else { at(0.5, 0.6); at(0.02, 0.44); at(-0.14, 0.64); } at(-0.36, 0.28); at(-0.42, -0.1); p2.closePath(); S.fill(p2, hc);
        if (st === "spiky") for (const [x, y, dx, dy] of [[-0.95, 0.3, -0.5, 0.35], [-0.7, 0.85, -0.35, 0.5], [-0.15, 1.1, -0.1, 0.5], [0.4, 1.05, 0.2, 0.45], [0.8, 0.75, 0.35, 0.3]]) S.shape([q(x - 0.25, y - 0.1), q(x + 0.28, y - 0.1), q(x + dx, y + dy)], hc);
        if (st === "curly") for (const [x, y, r] of [[-0.85, 0.65, 0.38], [-0.35, 1.0, 0.4], [0.25, 1.05, 0.38], [0.75, 0.75, 0.32]]) S.round(...q(x, y), R * r, R * r, hc); S.line([q(-0.35, 0.86), q(0.25, 0.92)], 0.026, shade(hc, 1.25)); }
    }
    if (covered) { if (back) S.round(hx - R * 0.05, hy + R * 0.08, R * 1.22, R * 1.2, W.hood); else { const p2 = new Path2D(), at = (x, y) => p2.lineTo(...q(x, y)); p2.moveTo(...q(-0.1, -1.05)); at(-0.95, -0.95); at(-1.25, -0.1); at(-1.2, 0.6); at(-0.75, 1.15); at(0.05, 1.34); at(0.75, 1.02); at(0.95, 0.5); at(0.55, 0.72); at(0.0, 0.7); at(-0.35, 0.3); at(-0.4, -0.4); p2.closePath(); if (!bald) S.shape([q(-0.4, 0.2), q(0.05, 0.75), q(0.7, 0.8), q(0.4, 0.42), q(0.0, 0.5)], hc, false); S.fill(p2, W.hood); } }
    if (W.wrap) { if (back) S.round(hx, hy, R * 1.05, R * 1.03, W.wrap); else { S.shape([q(-0.75, -0.2), q(1.0, -0.2), q(0.75, -0.95), q(-0.5, -1.0)], W.wrap); S.shape([q(-1.02, -0.5), q(-1.06, 0.4), q(-0.5, 1.05), q(0.4, 1.05), q(1.0, 0.4), q(-0.35, 0.36), q(-0.38, -0.3)], W.wrap); } S.line([q(-1.0, 0.45), q(1.0, 0.45)], 0.05, W.band); }
    if (W.scarf) S.line([[neck[0] - 0.12, neck[1]], [neck[0] + 0.14, neck[1] - 0.01]], 0.08, W.scarf);
  }
  if (W.hat && m.hat && !robot) { const c = W.hatColour, cd = shade(c, 0.75);
    ({ top: () => { S.shape([q(-0.7, 0.75), q(0.75, 0.75), q(0.85, 2.0), q(-0.75, 2.0)], c); S.line([q(-1.2, 0.72), q(1.25, 0.72)], 0.06, c); S.line([q(-0.7, 0.92), q(0.75, 0.92)], 0.05, m.colour); },
      cap: () => { S.shape([q(-1.0, 0.45), q(0.98, 0.5), q(1.05, 1.05), q(-0.2, 1.3), q(-1.1, 1.0)], c); if (!back) S.line([q(0.4, 0.5), q(1.4, 0.4)], 0.045, cd); S.round(...q(0.5, 0.82), 0.026, 0.026, GOLD, false); },
      helm: () => { S.shape([q(-1.08, -0.6), q(-1.1, 0.4), q(-0.7, 1.05), q(0.1, 1.2), q(0.8, 0.95), q(1.06, 0.42), q(-0.25, 0.42), q(-0.36, -0.65)], c); if (back) S.round(hx, hy, R * 1.08, R * 1.08, c); S.shape([q(-0.1, 1.1), q(0.35, 1.5), q(-0.5, 1.75), q(-1.35, 1.2), q(-1.5, 0.3), q(-0.9, 0.95)], W.plume); },
      hard: () => { S.shape([q(-1.05, 0.42), q(1.02, 0.42), q(0.95, 0.9), q(0.4, 1.35), q(-0.45, 1.35), q(-1.0, 0.9)], c); S.line([q(-1.12, 0.42), q(1.35, 0.42)], 0.045, shade(c, 0.88)); S.line([q(0.0, 0.6), q(0.0, 1.3)], 0.04, shade(c, 1.3)); },
      wide: () => { S.shape([q(-0.75, 0.6), q(0.8, 0.6), q(0.62, 1.45), q(0.05, 1.25), q(-0.55, 1.45)], c); S.line([q(-1.65, 0.68), q(-0.8, 0.52), q(0.8, 0.52), q(1.7, 0.7)], 0.07, c); S.line([q(-0.72, 0.72), q(0.76, 0.72)], 0.045, cd); },
      pirate: () => { S.shape([q(-1.35, 0.55), q(1.4, 0.55), q(0.9, 1.15), q(0.0, 1.6), q(-0.9, 1.15)], c); S.line([q(-1.3, 0.56), q(1.35, 0.56)], 0.045, GOLD); },
      chef: () => { for (const [x, y] of [[-0.6, 1.5], [0.05, 1.72], [0.65, 1.5]]) S.round(...q(x, y), R * 0.55, R * 0.5, c); S.shape([q(-0.8, 0.6), q(0.85, 0.6), q(0.85, 1.4), q(-0.8, 1.4)], c); },
      fur: () => { S.shape([q(-1.0, 0.4), q(1.0, 0.4), q(0.7, 1.15), q(0.0, 1.35), q(-0.75, 1.15)], METAL); S.line([q(-1.02, 0.46), q(1.02, 0.46)], 0.08, c); },
      wizard: () => { S.shape([q(-0.85, 0.7), q(0.9, 0.7), q(0.25, 1.9), q(-0.75, 2.75), q(-0.35, 1.8)], c); S.line([q(-1.5, 0.62), q(1.55, 0.62)], 0.07, c); S.line([q(-0.8, 0.82), q(0.85, 0.82)], 0.05, GOLD); } }[W.hat])?.(); }
  g.restore();
  if (W.glass) { g.fillStyle = "rgba(190,228,255,.34)"; g.beginPath(); g.ellipse(hx, hy, R * 1.35, R * 1.33, 0, 0, TAU); g.fill(); g.strokeStyle = "#e4f4ff"; g.lineWidth = 0.022; g.beginPath(); g.ellipse(hx, hy, R * 1.33, R * 1.3, 0, 0, TAU); g.stroke(); S.line([q(0.5, 0.95), q(0.95, 0.5)], 0.035, "#ffffff"); }

  if (back) arm(false, p.a); const at = arm(true, p.b)[2], ang = p.b[0] + p.b[1] + p.lean, held = doing === "fight" ? "blade" : doing === "magic" ? "orb" : m.holds;
  held_(S, held, at, ang, m, t);
  S.finish(m.ink); return { hand: at, head: headAt };
}

// Something in the hand. at: where the hand is. ang: where the arm points, 0 is down.
function held_(S, what, at, ang, m, t) {
  const g = S.g, [x, y] = at, dir = (k, side = 0) => [at[0] + sin(ang) * k + cos(ang) * side, at[1] - cos(ang) * k + sin(ang) * side];
  ({ blade: () => { S.line([dir(0.1), dir(0.95)], 0.055, "#dfe8f6"); S.line([dir(0.12, -0.03), dir(0.9, -0.02)], 0.018, "#9fb0c8"); S.line([dir(0.08, -0.12), dir(0.08, 0.12)], 0.05, GOLD); },
    sword: () => { S.line([[x, y], [x + 0.12, y + 0.8]], 0.055, "#dfe8f6"); S.line([[x - 0.09, y + 0.1], [x + 0.13, y + 0.06]], 0.045, GOLD); }, staff: () => { S.line([[x, 0.05], [x, y + 0.75]], 0.05, "#7a5636"); S.round(x, y + 0.82, 0.08, 0.08, "#8ad8f0"); },
    torch: () => { S.line([[x, y - 0.18], [x, y + 0.35]], 0.055, "#6a4630"); const f = 0.03 * sin(floor(t * 12) * 2.1); S.shape([[x - 0.09, y + 0.34], [x + 0.09, y + 0.34], [x + 0.03 + f, y + 0.66 + f]], "#ff9a3c", false); S.shape([[x - 0.05, y + 0.35], [x + 0.05, y + 0.35], [x + f, y + 0.52]], "#fff0a8", false); },
    lantern: () => { S.line([[x, y], [x, y - 0.1]], 0.02, "#3a2c22"); S.shape([[x - 0.09, y - 0.12], [x + 0.09, y - 0.12], [x + 0.09, y - 0.34], [x - 0.09, y - 0.34]], "#3a2c22", false); S.shape([[x - 0.06, y - 0.15], [x + 0.06, y - 0.15], [x + 0.06, y - 0.31], [x - 0.06, y - 0.31]], "#ffdf8e", false); },
    cup: () => { S.shape([[x - 0.02, y + 0.1], [x + 0.13, y + 0.1], [x + 0.11, y - 0.07], [x, y - 0.07]], "#f0e8d8"); }, phone: () => { S.shape([[x - 0.01, y + 0.16], [x + 0.09, y + 0.16], [x + 0.09, y - 0.04], [x - 0.01, y - 0.04]], "#1c1e26", false); S.shape([[x, y + 0.14], [x + 0.03, y + 0.14], [x + 0.03, y - 0.01], [x, y - 0.01]], "#bfe4ff", false); },
    book: () => { S.shape([[x - 0.1, y + 0.13], [x + 0.17, y + 0.16], [x + 0.17, y - 0.1], [x - 0.1, y - 0.12]], "#8a3438"); S.line([[x - 0.08, y - 0.11], [x + 0.16, y - 0.09]], 0.03, "#f4ead0"); }, letter: () => { S.shape([[x - 0.06, y + 0.17], [x + 0.17, y + 0.17], [x + 0.17, y - 0.1], [x - 0.06, y - 0.1]], "#f6eed8"); for (const k of [0.1, 0.04, -0.02]) S.line([[x - 0.01, y + k], [x + 0.12, y + k]], 0.012, "#8a8070"); },
    gun: () => { S.line([dir(0.02), dir(0.32)], 0.06, "#3a3e48"); S.line([dir(0.03), dir(0.0, -0.09)], 0.055, "#5a3a28"); }, bag: () => { S.line([[x, y], [x + 0.05, y - 0.1]], 0.025, "#4a3424"); S.round(x + 0.03, y - 0.24, 0.17, 0.15, "#8a6440"); },
    orb: () => { const k = 0.09 + 0.02 * sin(floor(t * 12) * 0.8), [ox, oy] = dir(0.2); S.round(ox, oy, k * 1.5, k * 1.5, m.magic, false); S.round(ox, oy, k, k, "#ffffff", false); for (let i = 0; i < 6; i++) { const a = floor(t * 12) / 4 + i * 1.05, r = 0.2 + 0.05 * sin(a * 3); S.round(ox + cos(a) * r, oy + sin(a) * r, 0.02, 0.02, m.magic, false); } } }[what])?.();
}

// ------------------------------------------------------------------ standing in the scene
export function paperPerson(s, x, z, face, look, o, info) {    // info: { id, colour, dark, skin, hair, size }
  const st = s.spec.style?.people ?? {}, name = look.name ?? "", kind = look.kind ?? "man", child = kind === "boy" || kind === "girl", female = kind === "woman" || kind === "girl", doing = o.doing ?? "stand", { id } = info;
  const c = "#" + info.colour.getHexString(), d = "#" + info.dark.getHexString(), moving = doing === "walk" || doing === "run", lying = doing === "lie";
  const old = ["white", "grey"].includes(look.hair) && !female && !child, holds = o.lantern && !look.holds ? "lantern" : ["fight", "magic", "lie"].includes(doing) ? null : look.holds;
  const m = { id, name, kind, colour: c, wear: (WEAR[kind === "robot" ? "spacesuit" : look.outfit] ?? WEAR.cloak)(c, d, id, name, look), skin: kind === "creature" ? info.skin : info.skin, hair: look.hair === "none" ? null : info.hair, female, child, doing: lying ? "stand" : doing, holds, mood: s.spec.mood, ph: (id % 60) / 10,
    hairstyle: look.hairstyle ?? (look.hair === "none" ? "bald" : female ? either(["long", "ponytail", "bun", "long", "curly"], id) : either(["short", "short", "spiky", "curly"], id)), beard: look.beard === "none" ? null : look.beard ?? (old ? /wizard|sorcer|magus|mage/i.test(name) ? "long" : "short" : null), hood: look.hat !== "none" && (look.hat === "yes" || id % 3 !== 1), hat: look.hat !== "none",
    head: (child ? 1.12 : 1) * (st.head ?? 100) / 100, magic: either(["#6fd8ff", "#c58aff", "#ffb45c", "#7dffb0"], id), back: false, ink: (st.outline ?? 100) < 15 ? null : [26, 20, 34] };
  const art = st.as === "art" ? artName(kind, look.outfit) : null, deep = ["suit", "gentleman"].includes(look.outfit);
  if (art) Object.assign(m, { art, cloth: deep ? d : c, tone: kind === "creature" && !look.skin ? null : info.skin });
  if (kind === "robot") Object.assign(m.wear, { glass: false, top: METAL, legs: "#7d879c", gloves: "#7d879c" });
  const size = info.size * (child ? 1.02 : 1), sheet = new Sheet(art && (st.pixels ?? "fine") === "fine" ? ART : FINE[st.pixels] ?? FINE.fine), map = new T.CanvasTexture(sheet.canvas); map.magFilter = map.minFilter = T.NearestFilter; map.generateMipmaps = false; map.colorSpace = T.NoColorSpace;
  const g = new T.Group(), card = new T.Group(); g.add(card); s.scene.add(g); g.position.set(x, (o.y ?? s.height(x, z)) - 0.01, z); g.scale.setScalar(size);
  const mat = new T.MeshLambertMaterial({ map, alphaTest: 0.5, side: T.DoubleSide }); mat.emissive = new T.Color("#ffffff"); mat.emissiveMap = map; mat.emissiveIntensity = 0.34;
  const flat = new T.Mesh(new T.PlaneGeometry(WIDE, TALL).translate(0, TALL / 2 - FOOT, 0), mat); flat.castShadow = true; flat.receiveShadow = false; flat.frustumCulled = false; card.add(flat);
  if (art && !lying) for (const [k, dark] of [[1, 0.2], [0.66, 0.26]]) {            // a soft dark patch where the feet meet the ground
    const wide = { sit: 0.4, kneel: 0.5, fight: 0.56, walk: 0.44, run: 0.4 }[doing] ?? 0.3, under = new T.Mesh(new T.CircleGeometry(1, 20).rotateX(-PI / 2), new T.MeshBasicMaterial({ color: "#0a0812", transparent: true, opacity: dark, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4 }));
    under.scale.set(wide * k, 1, 0.17 * k); under.position.set(0, 0.035, 0); under.renderOrder = 1; card.add(under);
  }
  const spot = new T.Object3D(); card.add(spot); if (holds === "lantern" || holds === "torch") s.lamp(0, 0, 0, holds === "torch" ? "#ff9a40" : "#ffb45c", holds === "torch" ? 2.4 : 3, 9, 0.2, spot, holds === "torch" ? 2.6 : 2.2); if (doing === "magic") s.lamp(0, 0, 0, m.magic, 1.2, 6, 0.12, spot, 1.2);
  if (doing === "sit" && !s.seat && !art) s.box(0, 0.23, -0.02, 0.4, 0.46, 0.36, "#6a4630", g); if (lying) { card.rotation.order = "YXZ"; flat.position.set(-0.85, (s.bed ?? 0) / size + 0.16, 0); flat.rotation.z = -PI / 2; }
  const seat = doing === "sit" ? ((s.seat ?? 0.46) - 0.46) / size : 0, half = o.half ?? 4, slow = st.moves === "smooth" ? 24 : st.moves === "snappy" ? 6 : 12, dir = new T.Vector3(cos(face), 0, -sin(face)), right = new T.Vector3(), ahead = new T.Vector3(); let last = "";
  s.step((t, cam) => {
    if (moving) { const k = (t - half) * (doing === "run" ? 0.6 : 0.26); g.position.x = x + cos(face) * k; g.position.z = z - sin(face) * k; g.position.y = (o.y ?? s.height(g.position.x, g.position.z)) - 0.01; }
    ahead.set(g.position.x - cam.position.x, 0, g.position.z - cam.position.z).normalize(); right.set(-ahead.z, 0, ahead.x);
    const turned = dir.dot(right) < -0.02 ? -1 : 1; m.back = !lying && dir.dot(ahead) > 0.75; card.rotation.y = lying ? 0 : Math.atan2(-ahead.x, -ahead.z); card.scale.x = turned;
    const tick = floor(t * slow + 1e-6), key = tick + "|" + m.back; card.position.y = seat;
    if (key !== last) { last = key; const at = art ? stamp(sheet, m, tick / slow, (hand) => held_(sheet, doing === "magic" ? "orb" : doing === "fight" ? null : m.holds, hand, doing === "magic" ? 1.5 : 1.35, m, tick / slow)) : paint(sheet, m, tick / slow); map.needsUpdate = true; spot.position.set(at.hand[0], at.hand[1] - (holds === "lantern" ? 0.22 : holds === "torch" ? -0.5 : 0), 0.75); }
  });
  const R = 0.2 * m.head, low = doing === "sit" ? 0.5 + seat : doing === "kneel" ? 0.42 : doing === "fight" ? 0.66 : 0.72;
  if (art && !lying) { const h = artHead(m, doing); s.faces.push({ x, y: g.position.y + (h[1] + seat) * size + 0.06, z, face, moving, body: g }); return g; }
  s.faces.push({ x: lying ? x + (low + 0.51 + R - 0.85) * size : x, y: lying ? g.position.y + (s.bed ?? 0) + 0.25 : g.position.y + (low + 0.51 + R * 0.86) * size + 0.09, z, face, moving, body: g });
  return g;
}
export const HAIRSTYLES = ["short", "long", "ponytail", "bun", "curly", "spiky", "bald"];
