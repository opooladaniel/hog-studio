// People and animals from Quaternius and KayKit packs (CC0), recoloured to fit each character.
// If the files can't be read, cast3d.js draws its own simple figures instead.
import * as T from "./three.module.min.js";
import { GLTFLoader } from "./GLTFLoader.js";
import { clone } from "./SkeletonUtils.js";
const { sin, cos, abs, max, floor, PI } = Math;

const PEOPLE = `bluesoldier_female bluesoldier_male casual2_female casual2_male casual3_female casual3_male casual_bald casual_female casual_male chef_female chef_male cowboy_female cowboy_male doctor_female_old
  doctor_female_young doctor_male_old doctor_male_young elf goblin_female goblin_male kimono_female kimono_male knight_golden_female knight_male ninja_female ninja_male ninja_male_hair oldclassy_female
  oldclassy_male pirate_female pirate_male soldier_female soldier_male suit_female suit_male viking_female viking_male witch wizard worker_female worker_male zombie_female zombie_male`.split(/\s+/);
const BEASTS = { wolf: 0.36, horse: 0.44, dog: 0.25, fox: 0.25, stag: 0.37, cow: 0.37, donkey: 0.36 };   // sizes in metres
const kept = new Map();
let clips = null;

export async function loadModels(base = new URL("./models/", import.meta.url)) {
  const loader = new GLTFLoader(), get = async (n) => [n, await loader.loadAsync(new URL(n + ".glb", base).href)];
  const all = await Promise.all(["clips", ...PEOPLE, ...Object.keys(BEASTS), "skeleton", "dragon", "robot"].map(get));
  for (const [n, g] of all) {
    if (n === "clips") { clips = Object.fromEntries(g.animations.map((a) => [a.name, a]));
      // Gestures move only the right arm, so feet stay on the ground while somebody talks.
      const arm = (from, name) => { const c = clips[from].clone(); c.name = name; c.tracks = c.tracks.filter((t) => /^(Shoulder|UpperArm|LowerArm|Fist)R\./.test(t.name)); return c; };
      clips.point = arm("aim", "point"); clips.rest = arm("idle", "rest"); clips.still = clips.idle.clone(); clips.still.name = "still"; clips.still.tracks = clips.still.tracks.filter((t) => !/^(Shoulder|UpperArm|LowerArm|Fist)R\./.test(t.name));
      continue; }
    g.scene.traverse((o) => { if (o.isMesh) for (const m of [o.material].flat()) if (!m.userData.done) { m.userData.done = true; m.color.convertLinearToSRGB(); } });
    kept.set(n, { scene: g.scene, clips: Object.fromEntries(g.animations.map((a) => [a.name, a])) });
  }
}
export const ready = () => Boolean(clips);

// Everything is posed from the time alone, so any frame can be drawn on its own.
function player(root, set) {
  const mixer = new T.AnimationMixer(root), on = {};
  const use = (name) => { if (!on[name] && set[name]) { const a = mixer.clipAction(set[name]); a.play(); a.paused = true; a.setEffectiveWeight(0); on[name] = a; } return on[name]; };
  return { pose(list) { for (const a of Object.values(on)) a.setEffectiveWeight(0); for (const [name, time, weight = 1] of list) { const a = use(name); if (a) { a.setEffectiveWeight(weight); const d = a.getClip().duration; a.time = time < 0 ? d * -time : time % d; } } mixer.update(0); } };
}
function copy(name, paint) {
  const root = clone(kept.get(name).scene), made = new Map();
  root.traverse((o) => {
    if (!o.isMesh) return; o.castShadow = o.receiveShadow = true; o.frustumCulled = false;
    const dress = (m) => { if (!made.has(m)) { const want = paint?.(m.name, m.color), c = want ? new T.Color(want) : m.color.clone(); const n = new T.MeshLambertMaterial({ color: c, flatShading: true, vertexColors: Boolean(o.geometry.attributes.color), side: T.DoubleSide }); n.emissive = c.clone().multiplyScalar(m.name === "Skin" ? 0.16 : 0.06); n.visible = want !== null; made.set(m, n); } return made.get(m); };
    o.material = Array.isArray(o.material) ? o.material.map(dress) : dress(o.material);
  });
  return root;
}
const bone = (root, name) => root.getObjectByName(T.PropertyBinding.sanitizeNodeName(name));

// ------------------------------------------------------------------ people
const either = (list, id) => list[id % list.length], EARTH = ["#5a4636", "#4a4a3e", "#3e4a5c", "#5c4a52"], TROUSERS = ["#33415c", "#3a3a44", "#4a3e34", "#46523e"];
const OUTFIT = {                                             // file for men and women, and which parts take the character's colour
  casual: (f, l, id) => ({ file: f ? either(["casual_female", "casual2_female", "casual3_female"], id) : l.hair === "none" ? "casual_bald" : either(["casual_male", "casual2_male", "casual3_male"], id), paint: (c) => ({ Shirt: c, Pants: either(TROUSERS, id), Belt: "#3a2c26" }) }),
  suit: (f) => ({ file: f ? "suit_female" : "suit_male", paint: (c, d) => ({ Black: d, Details: c, Shirt: "#efece4" }) }),
  gentleman: (f) => ({ file: f ? "oldclassy_female" : "oldclassy_male", paint: (c, d) => ({ Shirt: "#ece6d8", Pants: d, Detail: c, Hat: "#24222c", Belt: "#3a2c26" }) }),
  uniform: (f, l) => ({ file: (["green", "brown", "grey"].includes(l.colour) ? "soldier_" : "bluesoldier_") + (f ? "female" : "male"), paint: (c, d) => ({ Main: c, Black: d, Grey: "#5a6072", DarkGreen: d, Helmet: d }) }),
  armor: (f) => ({ file: f ? "knight_golden_female" : "knight_male", paint: (c) => ({ Armor: "#a4aebf", Armor_Dark: "#6d7688", Detail: "#3a3e4a", Red: c }) }),
  robe: (f, l, id, name) => /wizard|witch|mage|sorcer|warlock|magus/i.test(name) || !f && ["white", "grey"].includes(l.hair) ? { file: f ? "witch" : "wizard", skirt: true, hat: /wizard|witch|mage|sorcer|warlock|magus/i.test(name), paint: (c, d) => ({ Clothes: c, Hat: d, Belt: "#5a3c2a", Gold: "#d8b04a" }) }
    : { file: f ? "kimono_female" : l.hair === "none" ? "kimono_male" : "ninja_male_hair", skirt: true, paint: (c, d) => ({ Clothes: c, Main: c, Band: "#d8b04a", Details: d, Grey: d }) },
  dress: (f, l, id) => ({ file: either(["casual_female", "casual2_female"], id), skirt: true, paint: (c, d) => ({ Shirt: c, Pants: d, Belt: "#e8d8a8" }) }),
  cloak: (f, l, id) => ({ file: f ? either(["casual_female", "casual2_female"], id) : either(["casual_male", "casual2_male"], id), cape: true, paint: () => ({ Shirt: either(EARTH, id), Pants: "#352c2c", Belt: "#7a5230" }) }),
  rags: (f) => ({ file: f ? "casual3_female" : "casual3_male", paint: () => ({ Shirt: "#7d6a54", Pants: "#55493c", Belt: "#3c3028" }) }),
  spacesuit: (f) => ({ file: f ? "bluesoldier_female" : "bluesoldier_male", helmet: true, paint: (c) => ({ Main: "#e4e8f0", Black: "#c4cbd8", Grey: c, Helmet: null }) }),
  doctor: (f, l) => ({ file: `doctor_${f ? "female" : "male"}_${["white", "grey"].includes(l.hair) ? "old" : "young"}`, paint: (c, d) => ({ Main: "#eef2f4", Black: d, Brown: "#4a3a34" }) }),
  worker: (f) => ({ file: f ? "worker_female" : "worker_male", paint: (c) => ({ Shirt: "#e4ddcc", Vest: c, Pants: "#3f5470", Hat: "#e2b63c" }) }),
  cowboy: (f) => ({ file: f ? "cowboy_female" : "cowboy_male", paint: (c, d) => ({ Jacket: c, Top: d, Scarf: "#b23a3e", Pants: "#4a3a30", HatBrown: "#7a5234", HatLightBrown: "#94683f" }) }),
  pirate: (f) => ({ file: f ? "pirate_female" : "pirate_male", paint: (c, d) => ({ Clothes: c, Black: d, Beige: "#e0d2b0", Gold: "#d8b04a", Brown: "#5a3e2c", Red: "#b23a3e" }) }),
  ninja: (f, l) => ({ file: f ? "ninja_female" : "ninja_male", paint: (c, d) => ({ Main: "#2c2a36", Details: c, Grey: "#5a5a68", Beige: "#5a5a68" }) }),
  chef: (f) => ({ file: f ? "chef_female" : "chef_male", paint: (c) => ({ Clothes: "#f0eee8", Band: c, DarkClothes: "#8a8a92" }) }),
  barbarian: (f) => ({ file: f ? "viking_female" : "viking_male", paint: (c, d) => ({ Main: d, Light: c, Pants: "#4a3a30" }) }),
};
export const OUTFITS = Object.keys(OUTFIT);

function carried(s, root, hand, what) {                     // something small in the right hand, turned upright
  const g = new T.Group(); root.updateWorldMatrix(true, true); g.position.copy(root.worldToLocal(hand.getWorldPosition(new T.Vector3()))); root.add(g);
  const make = {
    torch: () => { s.box(0, 0.3, 0, 0.11, 1.1, 0.11, "#5a3c26", g); s.add(new T.ConeGeometry(0.2, 0.55, 6), s.flat("#ffb040"), 0, 1.08, 0, g, false); s.lamp(0, 1.1, 0, "#ff9a40", 9, 9, 0.25, g, 3); },
    sword: () => { s.box(0, 0.95, 0, 0.11, 1.6, 0.04, s.flat("#e2ecfa"), g); s.box(0, 0.16, 0, 0.42, 0.08, 0.1, "#c8a050", g); s.box(0, -0.06, 0, 0.08, 0.34, 0.08, "#4a3024", g); },
    staff: () => { s.box(0, 0.7, 0, 0.1, 3.0, 0.1, "#6a4a30", g); s.add(new T.IcosahedronGeometry(0.16), "#8ab8d8", 0, 2.25, 0, g); },
    book: () => { s.box(0, 0.08, 0.1, 0.46, 0.6, 0.14, "#7a2f34", g); s.box(0.03, 0.08, 0.1, 0.44, 0.54, 0.1, "#f0e6cc", g); },
    cup: () => { s.add(new T.CylinderGeometry(0.15, 0.12, 0.3, 9), "#e4dcc8", 0, 0.12, 0.12, g); },
    phone: () => { s.box(0, 0.2, 0.1, 0.24, 0.46, 0.05, "#1c1e26", g); s.box(0, 0.2, 0.06, 0.2, 0.4, 0.01, s.flat("#bfe4ff"), g, false); s.glow(0, 0.2, 0, 1, "#9fd0ff", 0.4, g); },
    gun: () => { s.box(0, 0.1, 0.3, 0.09, 0.13, 0.7, "#3a3e48", g); s.box(0, -0.06, 0.02, 0.09, 0.3, 0.13, "#5a3a28", g); },
    letter: () => { s.box(0, 0.16, 0.12, 0.42, 0.5, 0.02, "#f4ead0", g); },
    bag: () => { s.box(0, -0.48, 0, 0.3, 0.55, 0.66, "#7a5a38", g); s.box(0, -0.12, 0, 0.05, 0.2, 0.36, "#4a3424", g); },
  }[what]; if (make) make(); hand.attach(g); (root.userData.late ??= []).push(() => { const q = hand.getWorldQuaternion(new T.Quaternion()).invert(), r = root.getWorldQuaternion(new T.Quaternion()); g.quaternion.copy(q.multiply(r)); });
}

export function modelPerson(s, x, z, face, look, o, info) {   // info: { id, colour, dark, skin, hair, size }
  const name = look.name ?? "", f = look.kind === "woman" || look.kind === "girl", doing = o.doing ?? "stand", { id } = info;
  let pick, skin = info.skin;
  if (look.kind === "robot") return null;
  if (look.kind === "creature") {
    const dead = /zombie|undead|ghoul|corpse|vampire/i.test(name), elf = /\belf|elves|fairy|sprite|gnome|dwar/i.test(name);
    pick = elf ? { file: "elf", paint: (c, d) => ({ Clothes: c, Hat: d, Belt: "#5a3c2a" }) } : dead ? { file: id % 2 ? "zombie_male" : "zombie_female", paint: (c) => ({ Clothes: c }) } : { file: id % 2 ? "goblin_male" : "goblin_female", paint: (c) => ({ Shirt: c, Pants: "#4a3a30", Hair: "#2a2430" }) };
    if (!elf && !info.own) skin = dead ? "#7d9468" : either(["#7d9a4e", "#5f8a86", "#8a6a9a", "#6f8a4a"], id >> 2);
  } else pick = (OUTFIT[look.outfit] ?? OUTFIT.cloak)(f, look, id, name);
  if (!kept.has(pick.file)) return null;
  const parts = { Skin: skin, Face: new T.Color(skin).getHSL({}).l < 0.3 ? "#f2eee6" : "#231d26", Hair: info.hair, Moustache: info.hair, ...pick.paint(info.colour, info.dark) };
  if (pick.hat === false || look.hat === "none") for (const k of ["Hat", "Helmet", "HatBrown", "HatLightBrown"]) if (!["robe"].includes(look.outfit) || k === "Hat") parts[k] = null;
  const root = copy(pick.file, (part) => (part in parts ? parts[part] : undefined)), g = new T.Group(), hip = new T.Group();
  const size = info.size * 1.75 / 3.1; g.position.set(x, (o.y ?? s.height(x, z)) - 0.01, z); g.rotation.y = face; g.scale.setScalar(size); g.add(hip); root.rotation.y = PI / 2; hip.add(root); s.scene.add(g);
  const soft = (c) => new T.MeshLambertMaterial({ color: c, side: T.DoubleSide, flatShading: true });
  const wear = (geo, mat, px, py, pz, to, turn = 0) => { const m = new T.Mesh(geo, mat); m.castShadow = true; m.position.set(px, py, pz); m.rotation.x = turn; root.add(m); root.updateWorldMatrix(true, true); bone(root, to)?.attach(m); return m; };
  const round = (list, from = 0, sweep = PI * 2) => new T.LatheGeometry(list.map(([a, b]) => new T.Vector2(a, b)), 11, from, sweep);
  if (pick.skirt && doing !== "lie") { const k = doing === "sit" || doing === "kneel"; const m = wear(round(k ? [[0.62, 0.72], [0.5, 1.0], [0.36, 1.36]] : [[0.62, 0.12], [0.52, 0.6], [0.36, 1.36]]), soft(info.colour), 0, 0, 0, "Hips"); m.scale.z *= 0.9; }
  if (pick.cape) {
    wear(round([[0.6, 0.35], [0.54, 0.9], [0.46, 1.5], [0.36, 1.98]], PI * 0.42, PI * 1.16), soft(info.colour), 0, 0, -0.02, "Torso"); wear(new T.TorusGeometry(0.34, 0.11, 5, 11), soft(info.dark), 0, 1.93, 0, "Torso", PI / 2);
    if (look.hat === "yes" || look.hat !== "none" && id % 3 !== 1) { const h = wear(new T.SphereGeometry(0.62, 11, 7, 0, PI * 2, 0, PI * 0.62), soft(info.dark), 0, 2.5, -0.07, "Head", -0.98); h.scale.set(1.02, 1.05, 1.02); }   // hood
  }
  if (pick.helmet) { const glass = new T.MeshPhongMaterial({ color: "#bfe4ff", transparent: true, opacity: 0.36, specular: "#ffffff", shininess: 90, depthWrite: false }); wear(new T.SphereGeometry(0.72, 14, 10), glass, 0, 2.52, 0.02, "Head").castShadow = false; wear(new T.TorusGeometry(0.42, 0.09, 6, 14), soft("#8b93a6"), 0, 1.95, 0, "Torso", PI / 2); wear(new T.BoxGeometry(0.7, 0.85, 0.36), soft("#aab0c0"), 0, 1.5, -0.42, "Torso"); }
  const hand = bone(root, "Fist.R");
  if (doing === "fight" && hand) { const w = new T.Group(); root.updateWorldMatrix(true, true); const at = root.worldToLocal(hand.getWorldPosition(new T.Vector3())); w.position.copy(at); root.add(w); s.box(0, 0, 0.85, 0.09, 0.03, 1.5, s.flat("#e2ecfa"), w); s.box(0, 0, 0.13, 0.36, 0.07, 0.07, "#c8a050", w); s.box(0, 0, -0.06, 0.07, 0.07, 0.3, "#4a3024", w); hand.attach(w); }
  if (doing === "magic" && hand) { const hue = either(["#6fd8ff", "#c58aff", "#ffb45c", "#7dffb0"], id), orb = new T.Group(); root.add(orb); root.updateWorldMatrix(true, true); orb.position.copy(root.worldToLocal(hand.getWorldPosition(new T.Vector3()))); orb.position.z += 0.35; hand.attach(orb); const ball = s.add(new T.IcosahedronGeometry(0.16, 1), s.flat("#ffffff"), 0, 0, 0, orb, false); s.lamp(0, 0, 0, hue, 1.1, 6, 0.12, orb, 1.5); for (let i = 0; i < 9; i++) { const m = s.box(0, 0, 0, 0.06, 0.06, 0.06, s.flat(hue), orb, false); s.step((t) => { const a = t * 3 + i * 0.7, k = (t * 0.7 + i / 9) % 1; m.position.set(cos(a) * 0.7 * (1 - k), sin(a) * 0.7 * (1 - k), (k - 0.5) * 0.7); }); } s.step((t) => ball.scale.setScalar(1 + 0.2 * sin(floor(t * 12) * 0.75))); }
  if (look.holds && !["lantern"].includes(look.holds) && hand && !["fight", "magic", "lie"].includes(doing)) carried(s, root, hand, look.holds);
  if ((o.lantern || look.holds === "lantern") && hand) { const l = new T.Group(); root.updateWorldMatrix(true, true); const at = root.worldToLocal(hand.getWorldPosition(new T.Vector3())); l.position.set(at.x, at.y - 0.42, at.z + 0.05); root.add(l); for (const y of [0.17, -0.19]) s.box(0, y, 0, 0.27, 0.05, 0.27, "#3a2c22", l); s.box(0, 0, 0, 0.18, 0.32, 0.18, s.flat("#ffdf8e"), l, false); s.lamp(0, 0, 0, "#ffb45c", 4.2, 8, 0.16, l, 2.7); hand.attach(l); (root.userData.late ??= []).push(() => { l.quaternion.copy(hand.getWorldQuaternion(new T.Quaternion()).invert()); }); }

  const play = player(root, clips), ph = (id % 60) / 10, half = o.half ?? 4, moving = doing === "walk" || doing === "run", seat = s.seat ?? 0.46;
  if (doing === "sit") { if (!s.seat) s.box(-0.1 / size, seat / size / 2, 0, 0.42 / size, seat / size, 0.42 / size, "#6a4630", g); }
  if (doing === "lie") hip.position.y = (s.bed ?? 0) / size;
  const up = { cup: 0.75, phone: 0.8, book: 0.75, letter: 0.8, gun: 0.85, torch: 0.7, lantern: 0.55, sword: 0.35, staff: 0.4 }[look.holds] ?? 0;
  const act = (t) => {
    const wave = max(0, sin(t * 0.9 + ph)) * (0.75 + 0.25 * sin(t * 3.1 + ph));
    if (moving) return [[doing, t * (doing === "run" ? 1 : 1) + (o.offset ?? 0)]];
    if (doing === "sit") return [["sit", -0.999]];
    if (doing === "lie") return [["lie", -0.999]];
    if (doing === "kneel") return [["kneel", -0.45]];
    if (doing === "fight") return [["fight", t * 0.8 + (o.offset ?? 0)]];
    if (doing === "magic") return [["still", t + ph], ["point", -0.12, 0.92], ["rest", t + ph, 0.08]];
    if (up && (doing === "stand" || doing === "talk")) return [["still", t + ph], ["point", -0.25, up]];
    if (doing === "talk") return [["still", t + ph], ["rest", t + ph, 1 - 0.6 * wave], ["point", -0.05, 0.6 * wave]];
    return [["idle", t + ph]];
  };
  const nod = bone(root, "Head"), level = new T.Quaternion(); if (nod) level.copy(nod.quaternion);
  s.step((t) => {
    if (nod) nod.quaternion.copy(level);                       // undo our own turn first: the animation leaves a still head alone
    play.pose(act(t)); if (nod) level.copy(nod.quaternion);
    if (moving) { const d = (t - half) * (doing === "run" ? 0.6 : 0.26); g.position.x = x + cos(face) * d; g.position.z = z - sin(face) * d; g.position.y = (o.y ?? s.height(g.position.x, g.position.z)) - 0.01; }
    const head = bone(root, "Head"); if (head && info.head !== 1) head.scale.setScalar(info.head ?? 1); if (head && !moving && doing !== "lie") head.rotateY(0.14 * sin(t * 0.43 + ph));
    for (const f of root.userData.late ?? []) f();             // what they carry follows the hand of this very frame
  });
  play.pose(act(0)); g.updateWorldMatrix(true, true);
  const top = bone(root, "Head").localToWorld(new T.Vector3()); s.faces.push({ x: moving ? x : top.x, y: top.y + 0.42 * size, z: moving ? z : top.z, face, moving, body: g });
  if (doing === "lie") { const h = hip.worldToLocal(bone(root, "Hips").getWorldPosition(new T.Vector3())); hip.position.x -= h.x; hip.position.z -= h.z; s.faces.at(-1).x -= cos(face) * h.x * size; }
  if (doing === "sit") { const low = bone(root, "Hips").getWorldPosition(new T.Vector3()).y - g.position.y; hip.position.y = (seat + 0.05 - low) / size; s.faces.at(-1).y += seat + 0.05 - low; }
  return g;
}

// ------------------------------------------------------------------ animals and others
export function modelBeast(s, name, x, z, turn, y) {
  if (!kept.has(name)) return null;
  const k = kept.get(name), root = copy(name, name === "skeleton" ? (part, c) => (part === "Glow" ? "#ff8a4a" : "#a8a08c") : undefined), g = new T.Group(); g.position.set(x, y ?? s.height(x, z), z); g.rotation.y = turn; root.rotation.y = PI / 2; g.add(root); s.scene.add(g);
  const scale = BEASTS[name] ?? { skeleton: 0.83, dragon: 1.15, robot: 0.37 }[name]; root.scale.setScalar(scale);
  if (Object.keys(k.clips).length) { const p = player(root, k.clips), ph = s.r() * 5; s.step((t) => { const w = max(0, sin(t * 0.35 + ph)); p.pose(k.clips.idle2 ? [["idle", t + ph, 1 - w], ["idle2", t + ph, w]] : [["idle", t + ph]]); }); }
  else { const ph = s.r() * 5; s.step((t) => { root.position.y = 0.05 * scale * (1 + sin(t * 1.7 + ph)); root.rotation.z = 0.035 * sin(t * 1.1 + ph); root.scale.y = scale * (1 + 0.015 * sin(t * 2.2 + ph)); }); }
  return g;
}
