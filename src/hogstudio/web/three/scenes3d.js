// 3D pixel-art scenes for Hog Studio, built in code with three.js. No models or pictures are downloaded.
// Everything depends only on the scene's settings, its seed and the time, so every frame can be drawn again exactly.
import * as T from "./three.module.min.js";
import { cast, person, places, things, PEOPLE } from "./cast3d.js";
import { MORE } from "./places3d.js";

export const W = 480, H = 270;
const PW = 560, PH = 316;                                    // a painted background is a little larger than the frame, so it can slide
T.ColorManagement.enabled = false;
const TAU = Math.PI * 2, { sin, cos, abs, min, max, floor, hypot, PI } = Math;
const clamp = (x, a = 0, b = 1) => min(b, max(a, x));
export const mixHex = (a, b, t) => new T.Color(a).lerp(new T.Color(b), t);

function random(seed) {                                    // mulberry32
  let a = (seed + 0x9e3779b9) | 0;
  const r = () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  r.range = (lo, hi) => lo + r() * (hi - lo);
  r.pick = (list) => list[floor(r() * list.length)];
  return r;
}

const TIME = {
  night: { sky: ["#070b22", "#141c4a", "#3a3f78"], sun: "#a9bcff", power: 2.1, hemi: ["#7486d4", "#2c3058", 2.1], fog: "#232a56", lit: 1, disc: "#f2f0dc", at: [-0.35, 0.42, -0.8] },
  dawn: { sky: ["#34437c", "#b9789a", "#ffcf9c"], sun: "#ffd2a0", power: 2.8, hemi: ["#b9a6d8", "#5a4a5c", 1.9], fog: "#cf9fa2", lit: 0.5, disc: "#fff0cc", at: [0.5, 0.13, -0.85] },
  day: { sky: ["#3277c2", "#7fb8e6", "#dceef2"], sun: "#fff4d8", power: 2.9, hemi: ["#cfe4ff", "#7a7a62", 1.9], fog: "#bcd6e4", lit: 0, disc: "#fffbe6", at: [0.45, 0.75, -0.3] },
  dusk: { sky: ["#241a4e", "#a13f63", "#ffa552"], sun: "#ff9a58", power: 2.9, hemi: ["#9a6aa8", "#3c2438", 1.6], fog: "#a4566a", lit: 0.85, disc: "#ffe08c", at: [-0.45, 0.1, -0.88] },
};
export const LAMP = "#ffb45c";

// ------------------------------------------------------------------ textures
export function tex(w, h, draw, rx = 1, ry = 1) {
  const c = new OffscreenCanvas(w, h), g = c.getContext("2d");
  draw(g, w, h);
  const t = new T.CanvasTexture(c);
  t.magFilter = t.minFilter = T.NearestFilter; t.generateMipmaps = false;
  t.wrapS = t.wrapT = T.RepeatWrapping; t.repeat.set(rx, ry); t.colorSpace = T.NoColorSpace;
  return t;
}
export const speckle = (r, amount = 0.16, size = 32) => tex(size, size, (g, w, h) => {
  for (let x = 0; x < w; x++) for (let y = 0; y < h; y++) { const v = floor(255 * (1 - r() * amount * (r() < 0.25 ? 2 : 1))); g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(x, y, 1, 1); }
});
const grit = (r, size = 128) => tex(size, size, (g, w, h) => {   // painted earth: patches, scratches and specks
  g.fillStyle = "#e6e6e6"; g.fillRect(0, 0, w, h); const put = (x, y, a, b, c) => { g.fillStyle = c; for (const i of [0, w]) for (const j of [0, h]) g.fillRect(floor(x) - i, floor(y) - j, a, b); };
  for (let i = 0; i < 26; i++) { const x = r() * w, y = r() * h, k = r.range(6, 20); for (let n = 0; n < 40; n++) put(x + (r() - 0.5) * k * 1.6, y + (r() - 0.5) * k, r.range(2, 6), 1, i % 2 ? "rgba(20,16,41,.09)" : "rgba(255,248,214,.16)"); }
  for (let i = 0; i < 900; i++) put(r() * w, r() * h, 2 + r() * 6, r() < 0.8 ? 1 : 2, r() < 0.55 ? "rgba(20,16,41,.14)" : "rgba(255,240,196,.2)");
});
export const brick = (r, w = 64, h = 64, bw = 16, bh = 8, gap = "#6a6a72") => tex(w, h, (g) => {
  g.fillStyle = gap; g.fillRect(0, 0, w, h);
  for (let j = 0; j < h / bh; j++) for (let i = -1; i < w / bw + 1; i++) {
    const v = floor(r.range(186, 255)); g.fillStyle = `rgb(${v},${v},${v})`;
    g.fillRect(i * bw + (j % 2) * bw / 2, j * bh, bw - 1, bh - 1);
  }
});
export const planks = (r, n = 8) => tex(64, 64, (g, w, h) => {
  for (let i = 0; i < n; i++) {
    const v = floor(r.range(178, 250)); g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(0, i * h / n, w, h / n);
    g.fillStyle = "#5a5a5a"; g.fillRect(0, i * h / n, w, 1); g.fillRect(floor(r() * w), i * h / n, 1, h / n);
    g.fillStyle = `rgba(0,0,0,.12)`; for (let k = 0; k < 4; k++) g.fillRect(floor(r() * w), i * h / n + 2 + floor(r() * (h / n - 3)), 6 + r() * 14, 1);
  }
});
let glowTex;
const softDisc = () => (glowTex ??= tex(64, 64, (g) => {
  const d = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  d.addColorStop(0, "rgba(255,255,255,1)"); d.addColorStop(0.25, "rgba(255,255,255,.45)"); d.addColorStop(0.6, "rgba(255,255,255,.1)"); d.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = d; g.fillRect(0, 0, 64, 64);
}));

const INDOORS = new Set(["room", "hall", "cave", "tavern", "home", "office", "school", "hospital", "vehicle", "dungeon", "spaceship", "control_room", "underwater", "void"]);
// Corners of a room worth a shot of their own, past the people: [camera from, to, looking at, to, lens].
const CORNERS = [[[-0.9, 1.45, -1.0], [-1.25, 1.4, -1.25], [-2.7, 1.15, -4.4], [-2.8, 1.15, -4.4], 50], [[0.9, 1.3, -1.0], [1.3, 1.35, -1.25], [2.6, 1.2, -4.4], [2.8, 1.2, -4.4], 50], [[0.7, 1.9, -0.9], [-0.7, 1.9, -0.9], [0.5, 1.5, -4.4], [-0.5, 1.5, -4.4], 46]];
const DETAILS = {
  control_room: [[[-1.5, 1.42, -1.35], [-1.0, 1.38, -1.4], [-1.25, 0.9, -2.45], [-0.95, 0.9, -2.45], 46], [[2.85, 1.95, -0.8], [2.98, 1.92, -0.8], [3.9, 1.8, -0.8], [3.9, 1.8, -0.8], 66], [[-0.4, 1.5, -1.9], [-0.9, 1.5, -1.95], [-1.5, 1.45, -3.4], [-1.65, 1.45, -3.4], 40], [[1.6, 1.3, -1.5], [1.2, 1.25, -1.6], [1.1, 0.95, -2.3], [1.0, 0.95, -2.3], 40]],
};
const BOXED = new Set([...INDOORS, "castle", "sea", "ship_deck"]);           // rooms and places that must not be mirrored

// ------------------------------------------------------------------ the kit every place uses
class Place {
  constructor(spec) {
    this.spec = spec; this.r = random(spec.seed ?? 0); this.time = TIME[spec.time]; this.t = spec.lights === "off" ? { ...this.time, lit: 0 } : this.time;
    this.scene = new T.Scene(); this.steps = []; this.height = () => 0; this.grain = speckle(this.r, 0.08); this.slots = places(this);
    this.indoor = INDOORS.has(spec.place); this.faces = []; this.shown = [];
    this.lamps = 0; this.back = spec.style?.back ?? {};
  }
  step(f) { f.acting = this.acting; this.steps.push(f); }
  mat(color, o = {}) { return new T.MeshLambertMaterial({ color, map: this.grain, flatShading: true, ...o }); }
  flat(color, o = {}) { return new T.MeshBasicMaterial({ color, ...o }); }
  add(geo, mat, x = 0, y = 0, z = 0, parent = this.scene, shadow = true) {
    const m = new T.Mesh(geo, mat.isMaterial ? mat : this.mat(mat)); m.position.set(x, y, z);
    m.castShadow = m.receiveShadow = shadow; parent.add(m); return m;
  }
  box(x, y, z, w, h, d, mat, parent, shadow) { return this.add(new T.BoxGeometry(w, h, d), mat, x, y, z, parent, shadow); }
  many(geo, mat, list, place) {                              // one draw call for hundreds of copies
    const m = new T.InstancedMesh(geo, mat.isMaterial ? mat : this.mat(mat), list.length), o = new T.Object3D(), c = new T.Color();
    list.forEach((p, i) => { o.position.set(0, 0, 0); o.rotation.set(0, 0, 0); o.scale.set(1, 1, 1); const tint = place(o, p, i); o.updateMatrix(); m.setMatrixAt(i, o.matrix); if (tint) m.setColorAt(i, c.set(tint)); });
    m.castShadow = m.receiveShadow = true; m.frustumCulled = false; this.scene.add(m); return m;
  }
  glow(x, y, z, size, color, strength = 0.6, parent = this.scene, flicker = 0) {
    const s = new T.Sprite(new T.SpriteMaterial({ map: softDisc(), color, blending: T.AdditiveBlending, transparent: true, opacity: strength, depthWrite: false, fog: false }));
    s.position.set(x, y, z); s.scale.setScalar(size); parent.add(s);
    if (flicker) { const ph = this.r() * 9; this.step((t) => { const q = floor(t * 12) / 12; s.material.opacity = strength * (1 - flicker * (0.5 + 0.3 * sin(q * 11 + ph) + 0.2 * sin(q * 23 + ph * 2))); }); }
    return s;
  }
  lamp(x, y, z, color = LAMP, power = 9, reach = 9, flicker = 0.18, parent = this.scene, halo = 2.2) {
    if (this.lamps++ < 7) {                                   // enough light, without slow shaders
      const l = new T.PointLight(color, power, reach, 1.4); l.position.set(x, y, z); parent.add(l);
      const ph = this.r() * 9; if (flicker) this.step((t) => { const q = floor(t * 12) / 12; l.intensity = power * (1 - flicker * (0.5 + 0.5 * sin(q * 9 + ph) * sin(q * 17 + ph))); });
    }
    if (halo) this.glow(x, y, z, halo, color, 0.5, parent, flicker);
  }
  taken(x, z, room = 1) {                                      // where an object stands, and the view to it from the camera
    return this.slots.some((o) => { if (hypot(x - o.x, z - o.z) < o.room + room) return true; const k = (z - o.z) / max(1, o.view.d); return k > 0 && k < 1.15 && abs(x - (o.x + Math.sign(o.x) * o.view.d * 0.3 * k)) < 0.5 + o.room * 0.5 * (1 - k) + room; });
  }
  clear(x, z, wide = 4.6) { return this.taken(x, z) || abs(x) < wide + max(0, z) * 0.25 && z > -2.5; }   // where the camera and people are

  sky(o = {}) {
    const c = this.t, w = this.spec.weather, grey = { rain: ["#59637e", 0.62], snow: ["#aab6cc", 0.6], fog: ["#a3a9b8", 0.6], embers: ["#6e3026", 0.5] }[w];
    const dim = this.spec.time === "night" ? 0.45 : 1;
    const shade = (h) => (grey ? mixHex(h, mixHex("#000000", grey[0], dim), grey[1]) : new T.Color(h));
    const own = /^#[0-9a-f]{6}$/i.test(this.back.sky ?? "") ? new T.Color(this.back.sky) : null, dye = (k) => { if (!own) return k; const l = max(k.r, k.g, k.b), m = max(own.r, own.g, own.b, 0.01); return k.lerp(own.clone().multiplyScalar(l / m), 0.72); };   // the chosen hue at the hour's own brightness
    const [top, middle, low] = c.sky.map(shade).map(dye), at = new T.Vector3(...c.at).normalize();
    this.fogColor = dye(shade(c.fog));
    const far = { fog: [2, 26], rain: [8, 75], snow: [8, 65], embers: [10, 80] }[w] ?? [22, 130];
    const thick = clamp((this.back.haze ?? 100) / 100, 0.05, 3); this.scene.fog = new T.Fog(this.fogColor, ...(o.fog ?? far).map((d) => d / thick)); this.scene.background = this.fogColor;
    const clear = w === "clear" || w === "embers", stars = o.stars ?? (this.spec.time === "night" && clear);
    const m = new T.ShaderMaterial({ side: T.BackSide, depthWrite: false, fog: false,
      uniforms: { top: { value: top }, middle: { value: middle }, low: { value: low }, disc: { value: new T.Color(c.disc) }, at: { value: at }, t: { value: 0 }, seed: { value: this.r() * 90 },
        stars: { value: stars ? 1 : 0 }, sun: { value: o.sun === false ? 0 : clear ? 1 : 0.0 }, size: { value: this.spec.time === "dusk" || this.spec.time === "dawn" ? 0.9975 : 0.9988 }, cloud: { value: o.clouds ?? (clear ? 0.5 : 0.78) },
        light: { value: mixHex(low, this.spec.time === "night" ? "#5a669c" : "#ffffff", this.spec.time === "night" ? 0.3 : 0.45) } },
      vertexShader: "varying vec3 d;void main(){d=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
      fragmentShader: `varying vec3 d;uniform vec3 top,middle,low,disc,at,light;uniform float t,seed,stars,sun,size,cloud;
        float h(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
        float n(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
        float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<5;i++){s+=a*n(p);p=p*2.03+7.1;a*=.5;}return s;}
        void main(){vec3 v=normalize(d);float y=clamp(v.y,0.,1.);
          vec3 c=mix(low,middle,smoothstep(0.,.24,y));c=mix(c,top,smoothstep(.2,.75,y));
          float s=dot(v,at);c+=disc*sun*(pow(max(s,0.),60.)*.28+pow(max(s,0.),9.)*.12);
          if(stars>.5){vec2 g=vec2(atan(v.x,-v.z)*46.,v.y*60.);vec2 k=floor(g);float q=h(k+seed);vec2 o=fract(g)-.5;
            if(q>.93&&y>.03)c+=vec3(.95,.97,1.)*step(length(o),.10+.16*fract(q*71.))*(.55+.45*sin(t*1.5+q*400.));}
          if(sun>.5)c=mix(c,disc,smoothstep(size,size+.0004,s));
          vec2 p=v.xz/(v.y+.16)*1.25+vec2(t*.006,seed);float f=fbm(p*vec2(.8,1.5));
          float a=smoothstep(1.02-cloud,1.18-cloud,f)*smoothstep(.02,.16,v.y);a=floor(a*4.+.5)/4.;
          float b=smoothstep(.0,.25,f-fbm(p*vec2(.8,1.5)+at.xz*.16)+.1);
          c=mix(c,mix(mix(middle,top,.35),light,b),a*.82);gl_FragColor=vec4(c,1.);}` });
    const dome = new T.Mesh(new T.SphereGeometry(300, 32, 20), m); dome.renderOrder = -5; dome.frustumCulled = false; this.scene.add(dome);
    this.step((t, cam) => { m.uniforms.t.value = t; dome.position.copy(cam.position); });

    const strength = clear ? 1 : 0.55;
    this.scene.add(new T.HemisphereLight(...c.hemi.slice(0, 2), c.hemi[2] * (clear ? 1 : 1.05)));
    const sun = new T.DirectionalLight(c.sun, c.power * strength), dir = at.clone(); dir.y = max(dir.y, 0.34);
    if (this.spec.time !== "day") dir.z *= 0.55;                // some light from the side, so faces and walls read
    sun.position.copy(dir.normalize().multiplyScalar(40)); sun.castShadow = true;
    sun.shadow.mapSize.set(1024, 1024); Object.assign(sun.shadow.camera, { left: -20, right: 20, top: 20, bottom: -20, near: 1, far: 90 }); sun.shadow.bias = -0.002; sun.shadow.normalBias = 0.05;
    this.scene.add(sun);
  }
  ground(color, { size = 170, amp = 3, near = 9, rough = 0.12, lift = 0, tint = 0.12, map } = {}) {
    const g = new T.PlaneGeometry(size, size, 84, 84); g.rotateX(-PI / 2);
    const a = this.r() * 50, b = this.r() * 50, p = g.attributes.position, col = [], c = new T.Color(), r = this.r;
    const h = (x, z) => {
      const d = clamp((hypot(x, z * 0.8) - near) / 24);
      return d * d * amp * (sin(x * 0.07 + a) + sin(z * 0.09 + b) * 0.8 + sin((x + z) * 0.16 + b) * 0.4 + lift) + rough * sin(x * 0.9 + a) * sin(z * 1.1 + b) * clamp(hypot(x, z) / 5);
    };
    for (let i = 0; i < p.count; i++) { p.setY(i, h(p.getX(i), p.getZ(i))); c.set(color).multiplyScalar(1 + (r() - 0.5) * 2 * tint); col.push(c.r, c.g, c.b); }
    g.setAttribute("color", new T.Float32BufferAttribute(col, 3)); g.computeVertexNormals();
    const t = map ?? grit(r); t.repeat.set(size / 9, size / 9);
    const m = new T.Mesh(g, new T.MeshLambertMaterial({ vertexColors: true, map: t, flatShading: true })); m.receiveShadow = true; this.scene.add(m);
    this.height = h; return m;
  }
  spots(n, x, z, keep = () => true) {                          // random places on the ground, clear of the camera
    const out = [];
    for (let i = 0; i < n * 6 && out.length < n; i++) { const p = { x: this.r.range(...x), z: this.r.range(...z), s: this.r(), a: this.r() * TAU }; if (!this.clear(p.x, p.z) && keep(p)) { p.y = this.height(p.x, p.z); out.push(p); } }
    return out;
  }
  pines(list, color = "#2f6a47", size = [3, 6.5], snowy = false) {
    const h = (p) => size[0] + p.s * (size[1] - size[0]);
    this.many(new T.CylinderGeometry(0.09, 0.14, 1, 5), "#5a4030", list, (o, p) => { o.position.set(p.x, p.y + h(p) * 0.12, p.z); o.scale.set(h(p) * 0.3, h(p) * 0.3, h(p) * 0.3); });
    for (let k = 0; k < 4; k++) {
      const cone = new T.ConeGeometry(0.27 - k * 0.052, 0.36, 7); const low = new T.Color(color), hi = snowy ? new T.Color("#dfe8f4") : low.clone().offsetHSL(0.015, 0, 0.05);
      this.many(cone, "#ffffff", list, (o, p) => { o.position.set(p.x, p.y + h(p) * (0.3 + k * 0.19), p.z); o.rotation.set(0.03 * sin(p.a * 9), p.a + k, 0); o.scale.setScalar(h(p)); return low.clone().lerp(hi, snowy ? 0.25 + k * 0.2 : p.s * 0.8).offsetHSL(0, 0, (p.s - 0.5) * 0.05); });
    }
  }
  rocks(list, color, size = [0.3, 1.2]) {
    this.many(new T.DodecahedronGeometry(1, 0), color, list, (o, p) => { const s = size[0] + p.s * p.s * (size[1] - size[0]); o.position.set(p.x, p.y + s * 0.15, p.z); o.rotation.set(p.a, p.a * 2, 0); o.scale.set(s, s * 0.7, s * 0.9); return new T.Color(1, 1, 1).multiplyScalar(0.8 + 0.3 * p.s); });
  }
  tufts(n, color) {
    const list = Array.from({ length: n }, () => ({ x: this.r.range(-13, 13), z: this.r.range(-9, 9), s: this.r(), a: this.r() * 3 })).filter((p) => hypot(p.x, p.z) > 0.9);
    this.many(new T.ConeGeometry(0.035, 0.3, 3), color, list, (o, p) => { o.position.set(p.x, this.height(p.x, p.z) + 0.1, p.z); o.rotation.set((p.s - 0.5) * 0.7, p.a, (p.a - 1.5) * 0.25); o.scale.setScalar(0.6 + p.s); }).castShadow = false;
  }
  peaks(n, z, height, color, snow = true) {
    for (let i = 0; i < n; i++) {
      const w = this.r.range(18, 34), h = this.r.range(...height), g = new T.ConeGeometry(w, h, 9, 5), p = g.attributes.position, cols = [], c = new T.Color();
      const j = this.r() * 9;
      for (let k = 0; k < p.count; k++) {
        const y = p.getY(k) / h + 0.5, f = 1 + 0.26 * sin(p.getX(k) * 0.31 + j) * cos(p.getZ(k) * 0.27 + j); if (y < 0.98) { p.setX(k, p.getX(k) * f); p.setZ(k, p.getZ(k) * f); }
        c.set(snow && y > 0.55 + 0.12 * sin(k * 2.1 + j) ? "#e8eef8" : color).multiplyScalar(0.92 + 0.14 * sin(k * 7.7)); cols.push(c.r, c.g, c.b);
      }
      g.setAttribute("color", new T.Float32BufferAttribute(cols, 3)); g.computeVertexNormals();
      const m = new T.Mesh(g, new T.MeshLambertMaterial({ vertexColors: true, flatShading: true })); m.position.set((i - (n - 1) / 2) * 24 + this.r.range(-7, 7), h * 0.36 - 2, z - this.r.range(0, 22)); m.rotation.y = this.r() * 6; this.scene.add(m);
    }
  }
  person(...a) { return person(this, ...a); }
  cast(o) { cast(this, o); things(this); }
  trees(list, color = "#4f8a4c", size = [4, 7]) {              // round, leafy ones
    const h = (p) => size[0] + p.s * (size[1] - size[0]), low = new T.Color(color);
    this.many(new T.CylinderGeometry(0.05, 0.085, 1, 6), "#6a4a34", list, (o, p) => { o.position.set(p.x, p.y + h(p) * 0.26, p.z); o.scale.set(h(p) * 0.6, h(p) * 0.55, h(p) * 0.6); });
    for (let k = 0; k < 5; k++) this.many(new T.IcosahedronGeometry(0.24, 1), "#ffffff", list, (o, p) => { const a = p.a + k * 1.5, r = k ? 0.17 : 0; o.position.set(p.x + cos(a) * r * h(p), p.y + h(p) * (k ? 0.6 + 0.07 * sin(k * 2.3) : 0.78), p.z + sin(a) * r * h(p)); o.rotation.set(a, a, 0); o.scale.setScalar(h(p) * (k ? 0.86 : 1.05)); return low.clone().offsetHSL((p.s - 0.5) * 0.04, 0, (k ? -0.03 : 0.04) + (p.s - 0.5) * 0.06); });
  }
  deadTrees(list, color = "#3a3038", size = [3, 5.5], moss = false) {
    for (const p of list) {
      const g = new T.Group(), h = size[0] + p.s * (size[1] - size[0]), m = this.mat(color); g.position.set(p.x, p.y - 0.1, p.z); g.rotation.set(0, p.a, (p.s - 0.5) * 0.24); this.scene.add(g);
      this.add(new T.CylinderGeometry(0.05, 0.2, h, 6), m, 0, h / 2, 0, g);
      for (let i = 0; i < 7; i++) { const l = h * (0.42 - i * 0.03), b = new T.Group(); b.position.y = h * (0.38 + i * 0.085); b.rotation.set(0, i * 2.4, -0.85 - (i % 3) * 0.16); g.add(b); this.add(new T.CylinderGeometry(0.014, 0.06, l, 5), m, 0, l / 2, 0, b); const t = this.add(new T.CylinderGeometry(0.008, 0.03, l * 0.55, 4), m, l * 0.12, l * 0.72, 0, b); t.rotation.z = -0.8; if (moss && i % 2) { const s = this.add(new T.ConeGeometry(0.1, 0.9, 5), "#6a7a4a", 0, l * 0.7, 0, b); s.rotation.set(PI, 0, 0.9); } }
    }
  }
  fire(x, y, z, s = 1, light = true) {
    const g = new T.Group(); g.position.set(x, y, z); this.scene.add(g);
    const tongues = ["#e8541e", "#ff8d2e", "#ffc44e", "#fff0a8"].flatMap((c, k) => Array.from({ length: 4 - k }, (_, i) => { const m = this.add(new T.ConeGeometry(0.17 - k * 0.028, 0.75 - k * 0.12, 5), this.flat(c, { fog: false }), (i - (3 - k) / 2) * 0.17, 0.3, this.r.range(-0.07, 0.07) + k * 0.03, g, false); m.userData = { h: 0.75 - k * 0.12, p: this.r() * 9 }; return m; }));
    g.scale.setScalar(s);
    this.step((t) => { const q = floor(t * 12) / 12; for (const m of tongues) { const f = 0.8 + 0.32 * sin(q * 9 + m.userData.p) + 0.14 * sin(q * 21 + m.userData.p * 3); m.scale.set(1, f, 1); m.position.y = m.userData.h * f * 0.5; m.rotation.z = 0.16 * sin(q * 7 + m.userData.p); } });
    if (light) this.lamp(x, y + 0.6 * s, z + 0.3, "#ff9440", 14 * s, 13, 0.25, this.scene, 3.4 * s); else this.glow(x, y + 0.5 * s, z, 3 * s, "#ff8a3a", 0.45, this.scene, 0.25);
  }
  mist(n = 7) {                                                // slow fog banks behind the people, never through them
    const c = this.fogColor.clone().lerp(new T.Color(this.t.sky[2]), 0.35), grim = this.spec.tone === "grim" ? 1.7 : 1, a = { clear: 0.13, rain: 0.2, snow: 0.16, fog: 0, embers: 0.2 }[this.spec.weather] * grim;
    if (!a) return;
    for (let i = 0; i < n; i++) { const m = this.glow(this.r.range(-15, 15), this.r.range(0.3, 1.3), this.r.range(-20, -4.5), this.r.range(8, 15), c, a); m.material.blending = T.NormalBlending; m.scale.y *= 0.2; const x = m.position.x, p = this.r() * 6; this.step((t) => { m.position.x = x + 2.4 * sin(t * 0.2 + p); m.material.opacity = a * (0.7 + 0.3 * sin(t * 0.4 + p)); }); }
    if (this.spec.weather === "clear" && this.spec.place !== "ship_deck") { const k = 90, g = new T.BufferGeometry(), pos = new Float32Array(k * 3), sd = Array.from({ length: k }, () => [this.r.range(-8, 8), this.r() * 4, this.r.range(-9, 3), this.r()]); g.setAttribute("position", new T.BufferAttribute(pos, 3)); const m = new T.Points(g, new T.PointsMaterial({ color: this.t.disc, size: 1.2, sizeAttenuation: false, transparent: true, opacity: 0.4, depthWrite: false, fog: false })); m.frustumCulled = false; this.scene.add(m); this.step((t) => { sd.forEach(([x, y, z, q], i) => pos.set([x + 0.4 * sin(t * 0.5 + q * 13), (y + 40 - t * 0.05 * (0.6 + q)) % 4, z], i * 3)); g.attributes.position.needsUpdate = true; }); }
  }
  weather() {
    if (!this.indoor && this.spec.place !== "space") this.mist();
    const w = this.spec.place === "underwater" ? "clear" : this.indoor ? "dust" : this.spec.weather, n = { rain: 620, snow: 900, embers: 170, dust: 70, clear: 0, fog: 0 }[w];
    if (w === "fog") for (let i = 0; i < 16; i++) { const s = this.glow(this.r.range(-16, 16), this.r.range(0.2, 2.6), this.r.range(-16, 1), this.r.range(9, 16), this.fogColor, 0.2); s.material.blending = T.NormalBlending; s.scale.y *= 0.36; const x = s.position.x, v = this.r.range(0.1, 0.35); this.step((t) => { s.position.x = x + sin(t * 0.09 + x) * 3 + t * v * 0.3; }); }
    if (!n) return;
    const seeds = Array.from({ length: n }, () => [this.r.range(-15, 15), this.r() * 13, this.r.range(-15, 9), this.r()]);
    if (w === "rain") {
      const pos = new Float32Array(n * 6), g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(pos, 3));
      const m = new T.LineSegments(g, new T.LineBasicMaterial({ color: this.spec.time === "night" ? "#8ea4d8" : "#d4deee", transparent: true, opacity: 0.5, fog: false })); m.frustumCulled = false; this.scene.add(m);
      this.step((t, cam) => { seeds.forEach(([x, y, z, s], i) => { const h = (((y - t * (13 + s * 5)) % 13) + 13) % 13, X = x + cam.position.x + h * 0.08, Z = z + cam.position.z - 5; pos.set([X, h, Z, X + 0.03, h + 0.42, Z], i * 6); }); g.attributes.position.needsUpdate = true; });
      const rings = this.many(new T.RingGeometry(0.1, 0.13, 8).rotateX(-PI / 2), this.flat("#a9b9dc", { transparent: true, opacity: 0.45, depthWrite: false }), seeds.slice(0, 70), () => {}); rings.castShadow = false; const o = new T.Object3D();
      this.step((t) => { seeds.slice(0, 70).forEach(([x, , z, s], i) => { const k = (t * 1.6 + s * 7) % 1, j = floor(t * 1.6 + s * 7), X = x * 0.6 + sin(j * 12.9 + i) * 2, Z = z * 0.45 + cos(j * 7.7 + i) * 2; o.position.set(X, this.height(X, Z) + 0.03, Z); o.scale.setScalar(0.3 + k * 1.3); if (this.wet === false) o.scale.setScalar(0.0001); o.updateMatrix(); rings.setMatrixAt(i, o.matrix); }); rings.instanceMatrix.needsUpdate = true; });
      return;
    }
    const pos = new Float32Array(n * 3), g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(pos, 3));
    const look = { snow: ["#ffffff", 0.075, -1.1, 0.95], embers: ["#ffa04e", 0.07, 0.9, 1], dust: ["#ffe6b8", 0.028, 0.05, 0.55] }[w];
    const m = new T.Points(g, new T.PointsMaterial({ color: look[0], size: look[1], transparent: true, opacity: look[3], depthWrite: false, fog: false })); m.frustumCulled = false; this.scene.add(m);
    const [hi, wide] = w === "dust" ? [3.4, 0.32] : [11, 1];
    this.step((t) => { seeds.forEach(([x, y, z, s], i) => { const h = (((y + t * look[2] * (0.6 + s)) % hi) + hi) % hi; pos.set([x * wide + 0.5 * sin(t * (0.5 + s) + s * 40), h, z * wide + 0.5 * cos(t * 0.5 + s * 30)], i * 3); }); g.attributes.position.needsUpdate = true; });
  }
}

// ------------------------------------------------------------------ the places
export const OUT = [                                               // [from, to, look from, look to, field of view]
  [[-3.4, 2.3, 9.4], [0.2, 2.0, 7.4], [-0.4, 1.5, -4], [0.2, 1.4, -4], 44],
  [[2.9, 1.45, 5.0], [1.3, 1.4, 4.1], [0, 0.95, 0], [0, 0.98, 0], 42],
  [[-2.9, 0.75, 4.7], [-1.7, 0.9, 4.2], [0.5, 1.45, -2], [0.3, 1.3, -2], 50],
  [[4.6, 3.6, 8.2], [3.0, 1.9, 6.4], [-0.5, 1.2, -3], [-0.2, 1.0, -2], 44],
];
export const IN = [
  [[-1.5, 1.75, 5.1], [0.1, 1.65, 4.2], [-0.1, 1.15, -1], [0.1, 1.1, -1], 46],
  [[1.9, 1.4, 3.7], [0.9, 1.4, 3.2], [-0.1, 1.05, -0.4], [0, 1.05, -0.4], 46],
  [[2.6, 2.3, 4.8], [1.7, 1.7, 4.2], [-0.4, 1.0, -1], [-0.2, 1.0, -1], 46],
];

function steelShip(s, g) {                                    // a modern working ship, with a drilling tower
  const hull = "#a8443a", white = "#e4e8ee", grey = "#7d8696"; s.box(0, 0.7, 0, 11.5, 2.1, 2.7, hull, g); s.box(0, 1.85, 0, 11.7, 0.22, 2.8, grey, g); const bow = s.add(new T.CylinderGeometry(1.36, 0.9, 2.3, 3), hull, 6.1, 0.8, 0, g); bow.scale.set(1.5, 1, 1); bow.rotation.y = PI / 2;
  for (let i = 0; i < 4; i++) { s.box(4.0, 2.4 + i * 0.75, 0, 2.3 - i * 0.2, 0.7, 2.4, white, g); for (let k = 0; k < 5; k++) s.box(3.2 + k * 0.4, 2.45 + i * 0.75, 1.22, 0.22, 0.24, 0.03, s.flat(s.t.lit ? "#ffe0a0" : "#4a5a78"), g, false); } s.box(4.6, 5.4, 0, 3.4, 0.14, 3.2, "#4f8a6a", g);
  for (const x of [-1.1, 1.1]) for (const z of [-0.8, 0.8]) { const m = s.box(x * 0.62, 5.6, z * 0.62, 0.14, 7.4, 0.14, "#d8dce6", g); m.rotation.z = x * 0.09; m.rotation.x = -z * 0.09; } for (let i = 0; i < 6; i++) { const k = 1 - i * 0.12; s.box(0, 2.4 + i * 1.2, 0.8 * k, 2.1 * k, 0.09, 0.09, "#d8dce6", g); const d = s.box(0, 3 + i * 1.2, 0.8 * k, 2.3 * k, 0.07, 0.07, "#d8dce6", g); d.rotation.z = i % 2 ? 0.55 : -0.55; } s.box(0, 9.4, 0, 0.9, 0.3, 0.9, "#c8323a", g);
  s.box(-3.8, 3.2, 0, 0.5, 2.6, 0.5, "#e2b63c", g); s.box(-2.8, 5.0, 0, 3.6, 0.22, 0.22, "#e2b63c", g).rotation.z = 0.5; for (let i = 0; i < 5; i++) s.box(-5 + (i % 3) * 0.95, 2.3 + floor(i / 3) * 0.6, 0.6, 0.85, 0.55, 0.8, ["#3f6f8a", "#c8763a", "#7d8696"][i % 3], g);
  s.glow(0, 9.8, 0, 1.8, "#ff5a4a", 0.7, g, 0.3); if (s.t.lit) { s.glow(0, 4, 1.4, 6, "#ffe6b8", 0.45, g); s.glow(-3.8, 3.4, 1.4, 4, "#ffe6b8", 0.4, g); }
}
const PLACES = {
  forest(s) {
    s.sky(); s.ground("#3f6b45", { amp: 1.6 });
    s.peaks(6, -95, [24, 40], "#5c6a86");
    s.pines(s.spots(190, [-42, 42], [-46, 3])); s.pines(s.spots(9, [-9, 9], [-8, 5]), "#295c40", [6.5, 9]);
    s.rocks(s.spots(26, [-14, 14], [-12, 5]), "#6f7a78"); s.tufts(420, "#5f9450");
    for (let i = 0; i < 26; i++) { const x = s.r.range(-2.4, 2.4) + sin(i) * 0.4, z = 7 - i * 0.7; s.add(new T.CylinderGeometry(s.r.range(0.2, 0.45), 0.4, 0.05, 7), "#7d6a50", x * 0.5, s.height(x * 0.5, z) + 0.01, z, s.scene, false); }
    s.cast(); return OUT;
  },
  mountains(s) {
    s.sky(); s.ground("#5d7a52", { amp: 2.6, lift: -0.8 });
    s.peaks(7, -62, [30, 52], "#747b92"); s.peaks(5, -118, [58, 80], "#8088a4");
    s.pines(s.spots(70, [-34, 34], [-34, 1]), "#3a6a50", [1.8, 4]); s.rocks(s.spots(50, [-16, 16], [-16, 6]), "#868a92", [0.3, 2]); s.tufts(300, "#8aa468");
    s.cast(); return OUT;
  },
  village(s) {
    s.sky(); s.ground("#5f7048", { amp: 1.4 }); s.peaks(6, -92, [18, 34], "#66708a", false);
    const stone = brick(s.r, 64, 64, 12, 8, "#7d7568"); stone.repeat.set(5, 14);
    const road = s.add(new T.PlaneGeometry(5.2, 40).rotateX(-PI / 2), new T.MeshLambertMaterial({ color: "#8d8272", map: stone }), 0, 0.05, -8, s.scene); road.castShadow = false;
    const wood = planks(s.r), wall = ["#c9b48e", "#b8a58a", "#a68b6c", "#c4bcae"], roofs = ["#8a4438", "#5d6078", "#7a5a3c", "#6b3f44"];
    const house = (x, z, turn, w, d, h) => {
      const g = new T.Group(); g.position.set(x, s.height(x, z) - 0.1, z); g.rotation.y = turn; s.scene.add(g);
      const c = s.r.pick(wall), roof = s.r.pick(roofs), beam = "#5a4030";
      s.box(0, h / 2, 0, w, h, d, s.mat(c), g); s.box(0, 0.18, 0, w + 0.12, 0.36, d + 0.12, "#7c7a78", g);
      for (const q of [-1, 1]) { s.box(q * (w / 2 - 0.06), h / 2, d / 2 + 0.03, 0.14, h, 0.08, beam, g); } s.box(0, h - 0.08, d / 2 + 0.03, w, 0.14, 0.08, beam, g); s.box(0, h * 0.52, d / 2 + 0.03, w, 0.1, 0.07, beam, g);
      const rise = w * 0.46, shape = new T.Shape([new T.Vector2(-w / 2, 0), new T.Vector2(w / 2, 0), new T.Vector2(0, rise)]);
      s.add(new T.ExtrudeGeometry(shape, { depth: d, bevelEnabled: false }), s.mat(c), 0, h, -d / 2, g);
      const slope = hypot(w / 2, rise) + 0.45, tile = brick(s.r, 32, 32, 8, 8, "#666"); tile.repeat.set(3, 3);
      for (const q of [-1, 1]) { const m = s.box(q * (w / 4 + 0.09), h + rise / 2 + 0.02, 0, slope, 0.13, d + 0.7, new T.MeshLambertMaterial({ color: roof, map: tile }), g); m.rotation.z = -q * Math.atan2(rise, w / 2); }
      s.box(w * 0.27, h + rise * 0.95, -d * 0.2, 0.42, 1.3, 0.42, "#6d6664", g);
      s.box(-w * 0.18, 0.95, d / 2 + 0.05, 0.85, 1.75, 0.1, new T.MeshLambertMaterial({ color: "#6a472e", map: wood }), g);
      const on = s.r() < s.t.lit;
      for (const [q, y] of [[w * 0.24, h * 0.36], [w * 0.24, h * 0.76], [-w * 0.22, h * 0.8]]) {
        s.box(q, y, d / 2 + 0.06, 0.78, 0.78, 0.06, "#4a3426", g, false);
        const lit = on && s.r() < 0.85; s.box(q, y, d / 2 + 0.1, 0.6, 0.6, 0.04, s.flat(lit ? "#ffcf74" : "#4a5a78"), g, false);
        s.box(q, y, d / 2 + 0.13, 0.05, 0.6, 0.03, "#4a3426", g, false); s.box(q, y, d / 2 + 0.13, 0.6, 0.05, 0.03, "#4a3426", g, false);
        if (lit) s.glow(q, y, d / 2 + 0.3, 1.9, LAMP, 0.32, g);
      }
    };
    for (let i = 0; i < 6; i++) for (const q of [-1, 1]) house(q * s.r.range(5.6, 6.9), 1.4 - i * 6.2 + s.r.range(-0.6, 0.6), -q * (PI / 2) + q * 0.35 + s.r.range(-0.1, 0.1), s.r.range(3.4, 4.4), s.r.range(3.4, 4.6), s.r.range(2.7, 3.7));
    house(-1.6, -29, 0.1, 5, 5, 4); house(4.5, -33, -0.1, 4.6, 5, 3.6);
    const wx = 2.7, wz = -4.6;                                  // the well
    s.add(new T.CylinderGeometry(0.75, 0.8, 0.8, 10, 1, true), new T.MeshLambertMaterial({ color: "#8f8c88", side: T.DoubleSide, map: brick(s.r, 32, 32, 8, 8) }), wx, 0.4, wz);
    for (const q of [-1, 1]) s.box(wx + q * 0.72, 1.15, wz, 0.1, 2, 0.1, "#5a4030"); const top = s.add(new T.ConeGeometry(1.15, 0.7, 4), "#7a4a38", wx, 2.4, wz); top.rotation.y = PI / 4;
    if (s.t.lit) { s.box(-2.9, 1.3, -2.6, 0.1, 2.6, 0.1, "#4a3426"); s.box(-2.9, 2.6, -2.6, 0.24, 0.3, 0.24, s.flat("#ffd98a"), s.scene, false); s.lamp(-2.9, 2.5, -2.4, LAMP, 11, 11, 0.1); }
    s.pines(s.spots(46, [-40, 40], [-60, -4], (p) => abs(p.x) > 12), "#3c6a4a", [3, 6]); s.tufts(180, "#7f9a58"); s.cast();
    return [[[-1.9, 2.1, 8.8], [-0.1, 1.9, 7.0], [0.2, 1.5, -6], [0, 1.4, -6], 46], OUT[1], [[-1.9, 0.7, 4.8], [-1.0, 0.85, 4.2], [0.6, 1.5, -3], [0.4, 1.35, -3], 52]];
  },
  city(s) {
    s.sky({ fog: s.spec.weather === "clear" ? [14, 110] : undefined }); s.height = () => 0;
    const street = speckle(s.r, 0.25, 64); street.repeat.set(30, 30);
    const wet = s.spec.weather === "rain" ? "#343a50" : "#4a4c58";
    s.add(new T.PlaneGeometry(200, 200).rotateX(-PI / 2), new T.MeshLambertMaterial({ color: wet, map: street })).castShadow = false;
    for (const q of [-1, 1]) s.box(q * 7.2, 0.08, -30, 6.4, 0.16, 90, s.mat("#777a88"));
    for (let i = 0; i < 16; i++) s.box(0, 0.02, 6 - i * 4.4, 0.16, 0.02, 1.9, s.flat("#c9b66a"), s.scene, false);
    const windows = () => { const lit = 0.12 + 0.5 * s.t.lit, base = s.r.pick(["#8a8fa6", "#7d7a8c", "#9a8d86", "#6f7f94"]); const f = (glow) => (g, w, h) => { g.fillStyle = glow ? "#000" : base; g.fillRect(0, 0, w, h); for (let y = 2; y < h; y += 8) for (let x = 2; x < w; x += 8) { const on = rnd(x, y) < lit && s.t.lit > 0; g.fillStyle = on ? (rnd(y, x) < 0.75 ? "#ffcf7c" : "#8fdcf0") : glow ? "#000" : "#3b4666"; g.fillRect(x, y, 4, 5); } };
      const k = s.r() * 99, rnd = (a, b) => { const v = sin(a * 12.9 + b * 78.2 + k) * 43758.5; return v - floor(v); }; return [tex(64, 128, f(false)), tex(64, 128, f(true))]; };
    const sets = Array.from({ length: 5 }, windows);
    const tower = (x, z, w, d, h) => {
      const [a, b] = s.r.pick(sets), m = [a, b].map((t) => { const c = t.clone(); c.repeat.set(max(1, Math.round(w / 5)), max(1, Math.round(h / 10))); c.needsUpdate = true; return c; });
      s.box(x, h / 2, z, w, h, d, new T.MeshLambertMaterial({ map: m[0], emissive: "#ffffff", emissiveMap: m[1], emissiveIntensity: 0.7 }));
      s.box(x, h + 0.2, z, w + 0.3, 0.4, d + 0.3, "#5a5e72"); if (s.r() < 0.4) s.box(x, h + 2, z, 0.15, 4, 0.15, "#4a4e60");
    };
    for (let i = 0; i < 9; i++) for (const q of [-1, 1]) { const w = s.r.range(6, 9); tower(q * (10.6 + w / 2 - 1), 3 - i * 8.6, w, s.r.range(6.5, 8.2), s.r.range(9, 26)); }
    for (let i = 0; i < 12; i++) tower((i - 5.5) * 12 + s.r.range(-3, 3), -82 - s.r() * 16, s.r.range(8, 12), 8, s.r.range(26, 56));
    const signs = ["#ff4f8e", "#4fe0e8", "#ffc04f", "#8d6bff", "#5fe88a"];
    for (let i = 0; i < 9; i++) { const q = i % 2 ? 1 : -1, z = 1 - i * 3.9, c = s.r.pick(signs), on = s.t.lit > 0; s.box(q * 9.3, s.r.range(2.8, 5), z, 0.2, s.r.range(0.8, 2.4), s.r.range(0.8, 1.5), on ? s.flat(c) : s.mat(c), s.scene, false); if (on) s.lamp(q * 8.7, 3.5, z, c, i < 4 ? 7 : 0.01, 8, 0.05, s.scene, 4.2); }
    for (let i = 0; i < 5; i++) for (const q of [-1, 1]) { const z = 2 - i * 9; s.box(q * 4.6, 2.3, z, 0.12, 4.6, 0.12, "#3a3e4e"); s.box(q * 4.1, 4.55, z, 1.1, 0.1, 0.12, "#3a3e4e"); s.box(q * 3.7, 4.47, z, 0.4, 0.08, 0.2, s.flat(s.t.lit ? "#ffe6b0" : "#d8d8d0"), s.scene, false); if (s.t.lit) s.glow(q * 3.7, 4.4, z, 2.6, "#ffdf9e", 0.55); }
    if (s.t.lit) s.lamp(-3.4, 4.0, 1.2, "#ffdf9e", 14, 12, 0, s.scene, 0);
    const car = (x, z, c) => { s.box(x, 0.55, z, 1.7, 0.6, 3.8, c); s.box(x, 1.05, z - 0.1, 1.45, 0.5, 2, "#2c3348"); for (const q of [-0.6, 0.6]) { s.box(x + q, 0.6, z + 1.92, 0.28, 0.16, 0.04, s.flat("#ff5a4a"), s.scene, false); for (const k of [-1.2, 1.2]) { const w = s.add(new T.CylinderGeometry(0.32, 0.32, 0.2, 8), "#1c1c22", x + q * 1.3, 0.32, z + k); w.rotation.z = PI / 2; } } };
    car(2.9, -7, "#9a3a40"); car(-3.0, -13, "#3f6a8a"); car(3.0, -21, "#b8a04a");
    s.cast({ lantern: false }); return [[[-2.2, 1.7, 8.4], [-0.3, 1.6, 6.4], [0.2, 2.2, -8], [0, 1.9, -8], 50], OUT[1], [[-2.6, 0.6, 4.6], [-1.6, 0.75, 4.1], [0.7, 2.0, -4], [0.4, 1.7, -4], 55]];
  },
  castle(s) {
    s.sky(); s.ground("#54704c", { amp: 1.4 }); s.peaks(6, -112, [34, 56], "#6a7390");
    const map = brick(s.r); map.repeat.set(4, 6); const stone = new T.MeshLambertMaterial({ color: "#9b9bac", map }), g = new T.Group(); g.position.set(0, 0, -30); s.scene.add(g);
    const slit = (x, y, z) => { const on = s.t.lit && s.r() < 0.75; s.box(x, y, z, 0.5, 1.2, 0.1, s.flat(on ? "#ffcb70" : "#2f3550"), g, false); if (on) s.glow(x, y, z + 0.4, 3.4, LAMP, 0.4, g); };
    const tower = (x, z, rad, h, roof) => {
      s.add(new T.CylinderGeometry(rad, rad * 1.1, h, 12), stone, x, h / 2, z, g); s.add(new T.CylinderGeometry(rad * 1.18, rad * 1.05, 0.9, 12), stone, x, h + 0.3, z, g);
      for (let i = 0; i < 8; i++) s.box(x + cos(i * TAU / 8) * rad * 1.05, h + 1.05, z + sin(i * TAU / 8) * rad * 1.05, 0.6, 0.7, 0.6, stone, g);
      if (roof) { s.add(new T.ConeGeometry(rad * 1.25, rad * 2.9, 12), "#5a4a7a", x, h + 0.8 + rad * 1.45, z, g); const f = s.box(x + 0.7, h + 1.5 + rad * 3.1, z, 1.4, 0.7, 0.05, s.mat("#b83a40", { side: T.DoubleSide }), g); s.box(x, h + 0.9 + rad * 3.1, z, 0.08, 2.2, 0.08, "#4a4a55", g); s.step((t) => { f.rotation.y = 0.35 * sin(t * 2.2 + x); }); }
      for (let y = 3; y < h - 1; y += 3.4) slit(x, y, z + rad * 1.06);
    };
    tower(-11, 4, 2.4, 11, true); tower(11, 4, 2.4, 11, true); tower(-4.6, 0, 2.2, 13, true); tower(5.2, -3, 2.6, 18, true); tower(0, -8, 3.6, 22, true);
    const wall = (x, w, h, z) => { s.box(x, h / 2, z, w, h, 1.6, stone, g); for (let q = -w / 2 + 0.5; q < w / 2; q += 1.5) s.box(x + q, h + 0.35, z + 0.5, 0.8, 0.8, 0.5, stone, g); };
    wall(-7, 7, 7, 4); wall(7, 7, 7, 4); wall(0, 7.6, 9, 4.2); s.box(0, 5, -4, 16, 10, 8, stone, g);
    s.box(0, 2.1, 5.02, 3, 4.2, 0.1, "#1c1826", g); s.add(new T.CylinderGeometry(1.5, 1.5, 0.12, 14, 1, false, 0, PI), "#1c1826", 0, 4.2, 5.02, g).rotation.set(PI / 2, PI / 2, 0, "YXZ");
    for (let q = -1.2; q <= 1.2; q += 0.6) s.box(q, 2.7, 5.1, 0.09, 5.4, 0.06, "#5a5a66", g); for (let y = 0.7; y < 5; y += 0.8) s.box(0, y, 5.1, 2.9, 0.08, 0.06, "#5a5a66", g);
    const stones = brick(s.r, 64, 64, 12, 8, "#7d7568"); stones.repeat.set(3, 12); s.add(new T.PlaneGeometry(3.4, 34).rotateX(-PI / 2), new T.MeshLambertMaterial({ color: "#968b7a", map: stones }), 0, 0.09, -9).castShadow = false;
    if (s.t.lit) for (const q of [-2.4, 2.4]) { s.box(q, 1.1, -7, 0.12, 2.2, 0.12, "#4a3426"); s.fire(q, 2.1, -7, 0.55); }
    s.pines(s.spots(60, [-44, 44], [-50, 0], (p) => abs(p.x) > 7 && (abs(p.x) > 16 || p.z > -19)), "#33624a", [3, 6.5]); s.tufts(320, "#7a9a5c"); s.rocks(s.spots(24, [-14, 14], [-14, 4]), "#83868e");
    s.cast(); return [[[-3.2, 1.9, 9.8], [0, 1.9, 8], [0, 4.4, -16], [0, 3.8, -16], 46], OUT[1], [[-2.4, 0.6, 4.8], [-1.4, 0.8, 4.3], [0.9, 2.6, -8], [0.6, 2.1, -8], 54]];
  },
  sea(s) {
    const open = s.spec.offshore;                                // far from land: water all round, and the ship close
    s.sky({ fog: s.spec.weather === "clear" ? [40, 210] : undefined });
    s.height = (x, z) => open ? -9 : 0.02 - 0.028 * max(0, 1.5 - z) ** 1.6 + 0.05 * sin(x * 0.8) * sin(z);
    const g = new T.PlaneGeometry(70, 24, 60, 30).rotateX(-PI / 2), p = g.attributes.position; for (let i = 0; i < p.count; i++) p.setY(i, s.height(p.getX(i), p.getZ(i))); g.computeVertexNormals();
    const sand = speckle(s.r, 0.2, 64); sand.repeat.set(16, 6); s.add(g, new T.MeshLambertMaterial({ color: "#d8bd8a", map: sand, flatShading: true })).castShadow = false;
    const w = new T.PlaneGeometry(260, 200, 90, 90).rotateX(-PI / 2); w.translate(0, 0, open ? -84 : -96); const wp = w.attributes.position, xs = Float32Array.from({ length: wp.count }, (_, i) => wp.getX(i)), zs = Float32Array.from({ length: wp.count }, (_, i) => wp.getZ(i));
    const low = mixHex(s.t.sky[1], "#0f4a63", 0.62); s.add(w, new T.MeshPhongMaterial({ color: low, specular: s.t.disc, shininess: 46, flatShading: true }), 0, 0, 0, s.scene, false).receiveShadow = true;
    const wave = (x, z, t) => { const f = clamp(-z / 14, 0.15, 1); return -0.16 + f * (0.26 * sin(x * 0.32 + t * 0.9) + 0.22 * sin(z * 0.42 + t * 1.25 + x * 0.1) + 0.12 * sin(x * 0.9 - t * 1.6 + z * 0.7)); };
    s.step((t) => { for (let i = 0; i < wp.count; i++) wp.setY(i, wave(xs[i], zs[i], t)); wp.needsUpdate = true; w.computeVertexNormals(); });
    if (!open) { const foam = s.add(new T.PlaneGeometry(70, 0.5).rotateX(-PI / 2), s.flat("#ffffff", { transparent: true, opacity: 0.5 }), 0, 0.02, -2, s.scene, false); s.step((t) => { const k = 0.5 + 0.5 * sin(t * 0.7); foam.position.set(0, 0.0 - 0.03 * k, -1.7 - 1.1 * k); foam.material.opacity = 0.2 + 0.4 * (1 - k); }); }
    const ship = new T.Group(); s.scene.add(ship);
    if (s.spec.era === "now") steelShip(s, ship); else {
    const wood = new T.MeshLambertMaterial({ color: "#7a5238", map: planks(s.r), side: T.DoubleSide });
    const hull = new T.CylinderGeometry(1, 0.45, 1, 14, 4, false), hp = hull.attributes.position; for (let i = 0; i < hp.count; i++) { const x = hp.getX(i), y = hp.getY(i); hp.setX(i, x * 5.6 + (x > 0 ? y * 1.4 : 0)); hp.setY(i, y * 2 + 0.05 * (x * 5) ** 2 * 0.6); hp.setZ(i, hp.getZ(i) * 1.55); } hull.computeVertexNormals();
    s.add(hull, wood, 0, 0.6, 0, ship); s.box(-4.1, 2.9, 0, 2.5, 1.6, 2.3, wood, ship); s.box(-4.1, 3.75, 0, 2.8, 0.14, 2.6, "#5a3a28", ship);
    if (s.t.lit) { for (const q of [-4.6, -3.6]) s.box(q, 3, 1.17, 0.5, 0.5, 0.05, s.flat("#ffcf74"), ship, false); s.glow(-4.1, 3, 1.6, 4, LAMP, 0.55, ship); }
    const cloth = new T.MeshLambertMaterial({ color: "#efe4c8", side: T.DoubleSide });
    for (const [x, h, k] of [[-2.1, 7.4, 1.5], [0.7, 9, 1.8], [3.3, 6.8, 1.3]]) { s.box(x, h / 2 + 1, 0, 0.16, h, 0.16, "#5a3a28", ship); for (let j = 0; j < 3; j++) { const sw = k * (1.7 - j * 0.33), sh = h * 0.24, sail = new T.PlaneGeometry(0.01 + sw * 2, sh, 8, 4), q = sail.attributes.position; for (let i = 0; i < q.count; i++) q.setZ(i, 0.55 * cos(q.getX(i) / sw * 1.4) * cos(q.getY(i) / sh * 2.4)); sail.computeVertexNormals(); const m = s.add(sail, cloth, x + 0.1, 2.6 + j * h * 0.27 + sh / 2, 0, ship); m.rotation.y = PI / 2 - 0.62; } }
    }
    const side = s.r() < 0.5 ? -1 : 1; s.step((t) => { ship.position.set(side * (open ? 2.5 : 7.5) + t * 0.05, -0.1 + 0.18 * sin(t * 0.8), open ? -15 : -25); ship.rotation.set(0.035 * sin(t * 0.7), 0.25 * side, 0.03 * sin(t * 0.9)); });
    if (!open) s.rocks(s.spots(26, [-16, 16], [-3, 2.5]).concat([{ x: -6, z: -2, y: -0.2, s: 1, a: 1 }, { x: 7, z: -3, y: -0.3, s: 1.1, a: 3 }]), "#6c6e78", [0.2, 1.3]);
    s.wet = false; s.cast({ z: 0.6 });
    if (open) return [[[-7 * side, 3.4, 5], [-4 * side, 3.0, 3.2], [side * 2, 3.2, -15], [side * 2.4, 3.2, -15], 50], [[0, 2, 4], [0, 2, 3], [side * 2, 3, -15], [side * 2, 3, -15], 44], [[7 * side, 1.3, -1], [5.5 * side, 1.2, -2], [side * 1.5, 3.6, -15], [side * 1.8, 3.6, -15], 56]];
    return [[[-3.2, 2.1, 9.2], [0, 2.0, 7.6], [0.4 * side, 1.7, -12], [side, 1.6, -12], 46], [[2.8, 1.5, 5.6], [1.4, 1.4, 4.9], [0.1, 1.05, 0], [0.1, 1.05, 0], 44], [[-2.6 * side, 0.8, 5.4], [-1.6 * side, 0.9, 5], [side * 1.4, 1.7, -8], [side * 1.1, 1.5, -8], 54]];
  },
  desert(s) {
    s.sky(); s.ground("#dba765", { amp: 3.2, rough: 0.06, tint: 0.04, lift: 0.2 });
    const map = brick(s.r); map.repeat.set(10, 8); const stone = new T.MeshLambertMaterial({ color: "#d9b27c", map });
    for (const [x, z, k] of [[-22, -60, 17], [13, -80, 25], [38, -66, 13]]) { const m = s.add(new T.ConeGeometry(k, k * 1.05, 4), stone, x, k * 0.42, z); m.rotation.y = PI / 4 + 0.15; }
    const col = new T.MeshLambertMaterial({ color: "#cfa877", map: speckle(s.r, 0.25) });
    for (let i = 0; i < 10; i++) { const q = i % 2 ? 1 : -1, z = -2 - floor(i / 2) * 3.4, h = s.r.range(1.2, 5), x = q * 4.4; if (s.taken(x, z)) continue; s.add(new T.CylinderGeometry(0.45, 0.52, h, 10), col, x, s.height(x, z) + h / 2, z); s.box(x, s.height(x, z) + 0.15, z, 1.4, 0.4, 1.4, col); if (h > 3.6) s.box(x, s.height(x, z) + h + 0.15, z, 1.3, 0.35, 1.3, col); }
    const fallen = s.add(new T.CylinderGeometry(0.45, 0.45, 3.4, 10), col, 2.6, 0.35, -3.6); fallen.rotation.set(0, 0.5, PI / 2);
    s.rocks(s.spots(40, [-18, 18], [-18, 5]), "#c08f5c", [0.15, 0.9]); s.cast(); return OUT;
  },
  snow(s) {
    s.sky(); s.ground("#e2eaf6", { amp: 2.2, tint: 0.03 }); s.peaks(7, -66, [30, 54], "#8693ae");
    s.pines(s.spots(110, [-38, 38], [-44, 2]), "#3f6f66", [2.6, 6], true); s.rocks(s.spots(24, [-14, 14], [-12, 5]), "#a8b2c6");
    const steps = Array.from({ length: 16 }, (_, i) => ({ x: 0.3 * sin(i * 0.6) + (i % 2 ? 0.13 : -0.13), z: 0.8 + i * 0.5 })); s.many(new T.CylinderGeometry(0.09, 0.09, 0.02, 6), "#a9bad6", steps, (o, p) => { o.position.set(p.x, s.height(p.x, p.z) + 0.02, p.z); o.scale.z = 1.6; }).castShadow = false;
    s.cast(); return OUT;
  },
  battlefield(s) {
    if (s.spec.weather === "clear") s.spec = { ...s.spec, weather: "embers" };
    s.sky(); s.ground("#6a5544", { amp: 1.8, rough: 0.2 }); s.peaks(6, -90, [16, 32], "#5a5060", false);
    const list = s.spots(240, [-34, 34], [-44, -4]);
    s.many(new T.CylinderGeometry(0.025, 0.035, 2.8, 4), "#4a3628", list, (o, p) => { o.position.set(p.x, p.y + 1.1, p.z); o.rotation.set((p.s - 0.5) * 0.7, 0, (p.a / TAU - 0.5) * 0.8); });
    s.many(new T.CylinderGeometry(0.34, 0.34, 0.06, 9), "#8a5a4a", s.spots(60, [-16, 16], [-20, 4]), (o, p) => { o.position.set(p.x, p.y + 0.12, p.z); o.rotation.set(p.s * 1.2, 0, p.a * 0.2); return s.r.pick(["#ffffff", "#b8c4d8", "#e0c890"]); });
    for (let i = 0; i < 9; i++) { const x = s.r.range(-15, 15), z = s.r.range(-24, -4), y = s.height(x, z), c = i % 2 ? "#a8323a" : "#3a4f86"; s.box(x, y + 1.9, z, 0.09, 3.8, 0.09, "#3e2e24"); const g = new T.PlaneGeometry(1.5, 1, 8, 1), p = g.attributes.position, X = Float32Array.from({ length: p.count }, (_, k) => p.getX(k)); s.add(g, new T.MeshLambertMaterial({ color: c, side: T.DoubleSide }), x + 0.78, y + 3.2, z); s.step((t) => { for (let k = 0; k < p.count; k++) p.setZ(k, 0.14 * (X[k] + 0.75) * sin(X[k] * 4 - t * 5 + i)); p.needsUpdate = true; g.computeVertexNormals(); }); }
    s.rocks(s.spots(40, [-16, 16], [-18, 5]), "#5e5250", [0.2, 1]);
    for (const [x, z, k] of [[-5.4, -3.4, 0.9], [5.8, -5.6, 1.2], [-9, -13, 1.6], [3.4, -17, 1.5], [12, -15, 1.7]]) { const y = s.height(x, z); s.fire(x, y, z, k); for (let i = 0; i < 6; i++) { const m = s.glow(x, y, z, 2, "#3a302e", 0.3); m.material.blending = T.NormalBlending; const ph = i / 6; s.step((t) => { const q = (t * 0.13 + ph) % 1; m.position.set(x + q * 2.4, y + 1 + q * 7 * k, z); m.scale.setScalar((1.2 + q * 4) * k); m.material.opacity = 0.42 * sin(q * PI); }); } }
    s.cast(); return OUT;
  },
  space(s) {
    s.t = TIME.night; const hue = s.r.pick([["#7a3aa8", "#2f7ab8"], ["#b0523f", "#4a3a9c"], ["#2f8f86", "#4a4aa8"]]);
    s.scene.background = new T.Color("#070716"); s.scene.fog = new T.Fog("#0c0c22", 40, 170); s.fogColor = new T.Color("#0c0c22");
    const m = new T.ShaderMaterial({ side: T.BackSide, depthWrite: false, fog: false, uniforms: { a: { value: new T.Color(hue[0]) }, b: { value: new T.Color(hue[1]) }, seed: { value: s.r() * 40 }, t: { value: 0 } }, vertexShader: "varying vec3 d;void main(){d=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
      fragmentShader: `varying vec3 d;uniform vec3 a,b;uniform float seed,t;float h(vec3 p){p=fract(p*.3183+.1);p*=17.;return fract(p.x*p.y*p.z*(p.x+p.y+p.z));}
        float n(vec3 x){vec3 i=floor(x),f=fract(x);f=f*f*(3.-2.*f);return mix(mix(mix(h(i),h(i+vec3(1,0,0)),f.x),mix(h(i+vec3(0,1,0)),h(i+vec3(1,1,0)),f.x),f.y),mix(mix(h(i+vec3(0,0,1)),h(i+vec3(1,0,1)),f.x),mix(h(i+vec3(0,1,1)),h(i+vec3(1,1,1)),f.x),f.y),f.z);}
        float fb(vec3 p){float s=0.,k=.5;for(int i=0;i<5;i++){s+=k*n(p);p=p*2.1+3.;k*=.5;}return s;}
        void main(){vec3 v=normalize(d);float x=fb(v*2.4+seed),y=fb(v*3.1-seed);vec3 c=vec3(.025,.025,.075)+a*smoothstep(.42,.8,x)*.95+b*smoothstep(.45,.8,y)*.8;
          vec2 g=vec2(atan(v.x,-v.z)*50.,v.y*66.);vec2 k=floor(g);float q=h(vec3(k,seed));if(q>.9)c+=vec3(.9,.93,1.)*step(length(fract(g)-.5),.08+.2*fract(q*91.))*(.6+.4*sin(t*1.4+q*300.));gl_FragColor=vec4(c,1.);}` });
    const dome = new T.Mesh(new T.SphereGeometry(300, 32, 20), m); dome.renderOrder = -5; s.scene.add(dome); s.step((t, cam) => { m.uniforms.t.value = t; dome.position.copy(cam.position); });
    s.scene.add(new T.HemisphereLight("#8a90d8", "#2a2440", 1.5)); const sun = new T.DirectionalLight("#fff0dc", 3.4); sun.position.set(-26, 16, 12); sun.castShadow = true; Object.assign(sun.shadow.camera, { left: -16, right: 16, top: 16, bottom: -16, far: 80 }); sun.shadow.bias = -0.002; sun.shadow.normalBias = 0.05; s.scene.add(sun);
    s.ground("#8a84a6", { amp: 2.4, rough: 0.16, tint: 0.06 });
    const side = s.r() < 0.5 ? -1 : 1, band = tex(64, 64, (g, w, h) => { for (let y = 0; y < h; y++) { const k = 0.5 + 0.5 * sin(y * 0.42 + sin(y * 0.17) * 3); g.fillStyle = "#" + mixHex(hue[1], "#f0d2a6", k * 0.75).getHexString(); g.fillRect(0, y, w, 1); } });
    const planet = s.add(new T.SphereGeometry(20, 40, 28), new T.MeshLambertMaterial({ map: band, fog: false }), side * 26, 27, -95, s.scene, false); planet.rotation.z = 0.35; s.step((t) => { planet.rotation.y = t * 0.02; }); s.glow(side * 26, 27, -96, 62, hue[1], 0.4);
    const ring = s.add(new T.RingGeometry(26, 37, 64), new T.MeshBasicMaterial({ color: "#d8c4b0", side: T.DoubleSide, transparent: true, opacity: 0.45, fog: false }), side * 26, 27, -95, s.scene, false); ring.rotation.set(1.25, 0.25, 0);
    s.add(new T.SphereGeometry(3, 16, 12), new T.MeshLambertMaterial({ color: "#b0a8b8", fog: false }), -side * 24, 30, -90, s.scene, false);
    for (const p of s.spots(16, [-20, 20], [-30, 2])) { const k = 0.7 + p.s * 1.7, c = s.add(new T.TorusGeometry(k, k * 0.2, 5, 14), "#8a84a6", p.x, p.y + 0.02, p.z); c.rotation.x = PI / 2; c.scale.z = 0.7; }
    s.rocks(s.spots(60, [-22, 22], [-26, 5]), "#7a7494", [0.15, 1.3]);
    const pod = new T.Group(); pod.position.set(-side * 5.4, s.height(-side * 5.4, -6) + 1.5, -6); s.scene.add(pod);            // a small lander
    s.add(new T.CylinderGeometry(1, 1.5, 1.7, 8), "#c8ccd8", 0, 0, 0, pod); s.add(new T.ConeGeometry(1, 1.1, 8), "#b85a4a", 0, 1.4, 0, pod); s.add(new T.SphereGeometry(0.42, 10, 8), s.flat("#9fe8ff"), 0, 0.15, 1.02, pod, false); for (let i = 0; i < 4; i++) { const l = s.box(cos(i * PI / 2 + 0.8) * 1.3, -1.1, sin(i * PI / 2 + 0.8) * 1.3, 0.12, 1.3, 0.12, "#6a6e80", pod); l.rotation.z = -cos(i * PI / 2 + 0.8) * 0.4; } s.glow(0, 0.15, 1.3, 2.6, "#8fe0ff", 0.45, pod); s.lamp(0, 0.2, 2, "#8fe0ff", 6, 7, 0, pod, 0);
    s.spec = { ...s.spec, weather: "clear" }; s.cast({ lantern: false });
    return [[[-3.2, 1.9, 9.4], [0, 1.9, 7.8], [0, 4.2, -12], [0, 3.6, -12], 52], OUT[1], [[-2.6, 0.6, 4.7], [-1.6, 0.8, 4.3], [0.8, 2.5, -6], [0.5, 2.1, -6], 56]];
  },
  room(s) {
    s.scene.background = new T.Color("#140e10"); s.scene.fog = new T.Fog("#1a1214", 10, 30); s.fogColor = new T.Color("#1a1214");
    s.scene.add(new T.HemisphereLight("#d8aa88", "#4a322c", s.spec.time === "day" ? 2.0 : 1.5));
    const wood = planks(s.r), wall = planks(s.r, 6); wood.repeat.set(4, 4); wall.repeat.set(3, 2); wall.rotation = PI / 2;
    const wm = new T.MeshLambertMaterial({ color: "#96694a", map: wall }), boards = new T.MeshLambertMaterial({ color: "#8a5c3e", map: wood });
    s.box(0, -0.05, 0, 9, 0.1, 9, boards); s.box(0, 1.7, -3, 9, 3.6, 0.2, wm); s.box(-4.2, 1.7, 0, 0.2, 3.6, 9, wm); s.box(4.2, 1.7, 0, 0.2, 3.6, 9, wm);
    for (let i = -3; i < 4; i++) s.box(i * 1.35, 3.3, -0.4, 0.2, 0.24, 6, "#5a3c2a"); s.box(0, 0.12, -2.86, 9, 0.24, 0.08, "#5a3c2a");
    const side = s.r() < 0.5 ? -1 : 1, fx = side * 2.3;                                        // fireplace
    const st = brick(s.r, 32, 32, 8, 8, "#4a4648"); st.repeat.set(2, 3); const sm = new T.MeshLambertMaterial({ color: "#a39a98", map: st });
    s.box(fx - 0.72, 0.75, -2.65, 0.46, 1.5, 0.7, sm); s.box(fx + 0.72, 0.75, -2.65, 0.46, 1.5, 0.7, sm); s.box(fx, 2.45, -2.7, 1.5, 1.9, 0.55, sm); s.box(fx, 1.5, -2.6, 2.2, 0.16, 0.95, "#6a4630"); s.box(fx, 0.7, -2.88, 1, 1.4, 0.05, "#171012"); s.box(fx, 0.03, -2.2, 2.3, 0.08, 0.8, sm);
    for (const q of [-0.16, 0.14]) { const l = s.add(new T.CylinderGeometry(0.08, 0.08, 0.7, 6), "#4a3020", fx + q, 0.12, -2.5); l.rotation.set(0, q * 3, PI / 2); }
    s.fire(fx, 0.12, -2.5, 0.8); s.add(new T.CylinderGeometry(0.06, 0.09, 0.22, 6), "#c8b070", fx + 0.7, 1.7, -2.5); s.box(fx - 0.5, 1.75, -2.5, 0.3, 0.34, 0.08, "#8a7a5a");
    const wx = -side * 1.5, sky = s.t.sky, view = tex(24, 24, (g) => { for (let y = 0; y < 24; y++) { g.fillStyle = "#" + mixHex(sky[y < 12 ? 0 : 1], sky[y < 12 ? 1 : 2], (y % 12) / 12).getHexString(); g.fillRect(0, y, 24, 1); } if (s.spec.time === "night" && s.spec.weather === "clear") { g.fillStyle = "#e8ecff"; for (let i = 0; i < 9; i++) g.fillRect(floor(s.r() * 24), floor(s.r() * 14), 1, 1); } g.fillStyle = "#" + mixHex(sky[0], "#000000", 0.5).getHexString(); for (let x = 0; x < 24; x++) { const h = 4 + 3 * sin(x * 0.5) + 2 * sin(x * 1.3); g.fillRect(x, 24 - h, 1, h); } });
    s.box(wx, 1.85, -2.87, 1.5, 1.35, 0.08, "#5a3c2a"); s.box(wx, 1.85, -2.82, 1.28, 1.13, 0.04, new T.MeshBasicMaterial({ map: view }), s.scene, false); s.box(wx, 1.85, -2.78, 0.06, 1.13, 0.04, "#5a3c2a"); s.box(wx, 1.85, -2.78, 1.28, 0.06, 0.04, "#5a3c2a"); s.box(wx, 1.13, -2.7, 1.7, 0.08, 0.3, "#5a3c2a");
    for (const q of [-1, 1]) s.box(wx + q * 0.9, 1.75, -2.72, 0.36, 1.7, 0.1, "#7a3436");
    if (s.spec.weather === "rain" || s.spec.weather === "snow") { const n = 26, g = new T.BufferGeometry(), pos = new Float32Array(n * 3), sd = Array.from({ length: n }, () => [s.r(), s.r()]); g.setAttribute("position", new T.BufferAttribute(pos, 3)); const p = new T.Points(g, new T.PointsMaterial({ color: "#cfdcf4", size: 0.035, transparent: true, opacity: 0.8 })); p.frustumCulled = false; s.scene.add(p); const v = s.spec.weather === "rain" ? 2.4 : 0.3; s.step((t) => { sd.forEach(([a, b], i) => pos.set([wx - 0.6 + a * 1.2, 2.38 - ((b + t * v) % 1) * 1.08, -2.77], i * 3)); g.attributes.position.needsUpdate = true; }); }
    if (s.t.lit < 1) { const l = new T.PointLight(sky[2], s.spec.time === "day" ? 14 : 7, 8, 1.3); l.position.set(wx, 1.9, -1.9); s.scene.add(l); }
    const bx = -side * 3.72, books = ["#8e3a38", "#3a5f86", "#8a7a3a", "#4a6f4c", "#6a4a7a"]; for (let j = 0; j < 4; j++) { s.box(bx, 0.55 + j * 0.62, -1.2, 0.5, 0.06, 1.9, "#5a3c2a"); let z = -2.05; while (z < -0.4) { const w = s.r.range(0.06, 0.13), h = s.r.range(0.3, 0.48); s.box(bx, 0.58 + j * 0.62 + h / 2, z, 0.34, h, w * 0.9, s.r.pick(books)); z += w; } }
    const rug = s.add(new T.CylinderGeometry(1.7, 1.7, 0.02, 20), new T.MeshLambertMaterial({ color: "#8a3a3e", map: tex(32, 32, (g) => { g.fillStyle = "#fff"; g.fillRect(0, 0, 32, 32); g.fillStyle = "#c8a868"; for (let i = 0; i < 32; i += 4) { g.fillRect(i, 0, 2, 32); } }) }), 0, 0.01, -0.1); rug.castShadow = false;
    const tz = s.spec.people === 1 ? -1.25 : -0.55, tx = s.spec.people === 1 ? 0.6 * side : 0; s.add(new T.CylinderGeometry(0.55, 0.55, 0.07, 12), new T.MeshLambertMaterial({ color: "#a8744a", map: wood }), tx, 0.78, tz); s.add(new T.CylinderGeometry(0.07, 0.1, 0.76, 6), "#6a4630", tx, 0.38, tz); s.add(new T.CylinderGeometry(0.3, 0.34, 0.06, 8), "#6a4630", tx, 0.04, tz);
    s.add(new T.CylinderGeometry(0.03, 0.035, 0.2, 6), s.mat("#f4ead0"), tx - 0.12, 0.92, tz); const flame = s.add(new T.ConeGeometry(0.022, 0.09, 5), s.flat("#ffe690"), tx - 0.12, 1.07, tz, s.scene, false); s.step((t) => { flame.scale.y = 1 + 0.25 * sin(floor(t * 12) * 0.9); }); s.lamp(tx - 0.12, 1.15, tz + 0.05, "#ffc46a", 3.4, 6, 0.14, s.scene, 1.1); s.add(new T.CylinderGeometry(0.06, 0.05, 0.1, 7), "#8fa3b8", tx + 0.22, 0.87, tz + 0.1); s.box(tx + 0.05, 0.835, tz + 0.25, 0.36, 0.03, 0.24, "#efe4c8");
    s.cast({ gap: 1.05, x: -0.3 * side, z: 0.1 }); return IN;
  },
  hall(s) {
    s.scene.background = new T.Color("#100e1c"); s.scene.fog = new T.Fog("#1a1830", 14, 48); s.fogColor = new T.Color("#1a1830");
    s.scene.add(new T.HemisphereLight("#b4b0dc", "#4a4054", 1.9));
    const map = brick(s.r); map.repeat.set(3, 4); const stone = new T.MeshLambertMaterial({ color: "#8c88a0", map }), fm = brick(s.r, 64, 64, 32, 32, "#55526a"); fm.repeat.set(7, 16);
    s.add(new T.PlaneGeometry(17, 44).rotateX(-PI / 2), new T.MeshLambertMaterial({ color: "#8a86a2", map: fm }), 0, 0, -14).castShadow = false;
    const rug = s.add(new T.PlaneGeometry(2.6, 34).rotateX(-PI / 2), new T.MeshLambertMaterial({ map: tex(32, 32, (g) => { g.fillStyle = "#a02c3a"; g.fillRect(0, 0, 32, 32); g.fillStyle = "#d8ac58"; g.fillRect(1, 0, 2, 32); g.fillRect(29, 0, 2, 32); g.fillStyle = "#8a2230"; for (let y = 0; y < 32; y += 8) g.fillRect(12, y, 8, 4); }, 1, 13) }), 0, 0.02, -12.5); rug.castShadow = false;
    for (const q of [-1, 1]) s.box(q * 7.4, 5, -14, 0.4, 10, 44, stone); s.box(0, 5, -31, 15, 10, 0.4, stone);
    const c = s.r() < 0.5 ? "#a8323e" : "#34508e";
    for (let i = 0; i < 7; i++) for (const q of [-1, 1]) {
      const z = 1.6 - i * 4.6; s.add(new T.CylinderGeometry(0.5, 0.56, 8, 10), stone, q * 4.6, 4, z); s.box(q * 4.6, 0.25, z, 1.5, 0.5, 1.5, stone); s.box(q * 4.6, 7.9, z, 1.5, 0.5, 1.5, stone);
      const arch = s.add(new T.TorusGeometry(2.3, 0.22, 5, 12, PI), stone, q * 4.6, 7.9, z - 2.3); arch.rotation.y = PI / 2;
      if (i < 6) { const g = new T.PlaneGeometry(1.2, 2.7, 1, 6); const b = s.add(g, new T.MeshLambertMaterial({ color: "#ffffff", side: T.DoubleSide, map: tex(24, 48, (x) => { x.fillStyle = c; x.fillRect(0, 0, 24, 48); x.fillStyle = "#e0b45c"; x.fillRect(0, 0, 24, 2); x.fillRect(1, 0, 1, 48); x.fillRect(22, 0, 1, 48); x.beginPath(); x.moveTo(12, 14); x.lineTo(18, 22); x.lineTo(12, 30); x.lineTo(6, 22); x.fill(); }) }), q * 7.0, 4.4, z - 2.3); b.rotation.y = -q * PI / 2; s.step((t) => { b.rotation.z = 0.015 * sin(t * 0.9 + z); });
        s.box(q * 4.0, 2.7, z, 0.1, 0.5, 0.1, "#3a2c26"); if (i < 3) s.fire(q * 3.96, 2.9, z, 0.42); else s.fire(q * 3.96, 2.9, z, 0.42, false); }
    }
    for (let i = 0; i < 4; i++) s.box(0, 0.12 + i * 0.22, -23.6 - i * 0.7, 8 - i * 0.9, 0.24, 6 - i * 1.0, stone);
    s.box(0, 2.3, -27.4, 1.8, 2.9, 0.4, "#7a5a34"); s.box(0, 1.4, -26.8, 1.6, 0.4, 1.3, "#a8323e"); for (const q of [-1, 1]) { s.box(q * 0.95, 1.9, -26.8, 0.24, 0.9, 1.3, "#c8a050"); s.add(new T.ConeGeometry(0.2, 0.9, 5), "#c8a050", q * 0.85, 4.1, -27.4); }
    const win = tex(32, 64, (g) => { g.fillStyle = "#2a2840"; g.fillRect(0, 0, 32, 64); const pal = [s.t.sky[1], s.t.sky[2], "#d86a6a", "#e8c46a", "#6a9ad8"]; for (let y = 2; y < 62; y += 6) for (let x = 2; x < 30; x += 6) { g.fillStyle = s.r.pick(pal); g.fillRect(x, y, 5, 5); } });
    for (const x of [-3.6, 0, 3.6]) { s.box(x, 6.3, -30.75, 1.8, 4.6, 0.1, new T.MeshBasicMaterial({ map: win, fog: false }), s.scene, false); s.glow(x, 6.3, -30, 7, s.t.sky[2], 0.3); }
    const beam = new T.SpotLight(s.t.sky[2], 60, 40, 0.5, 0.6, 1); beam.position.set(5, 11, -10); beam.target.position.set(0, 0, 0); beam.castShadow = true; s.scene.add(beam, beam.target);
    s.cast(); return [[[-2.2, 1.9, 7.2], [0, 1.8, 5.8], [0, 2.5, -10], [0, 2.2, -10], 52], [[2.4, 1.45, 4.6], [1.2, 1.4, 4.0], [0, 1.0, 0], [0, 1.0, 0], 44], [[-2.0, 0.6, 4.4], [-1.2, 0.75, 4.0], [0.6, 2.0, -5], [0.4, 1.7, -5], 58]];
  },
  cave(s) {
    const glow = s.r.pick(["#58dce0", "#b078ff", "#6ef09a"]); s.scene.background = new T.Color("#08070f"); s.scene.fog = new T.Fog("#12101f", 5, 34); s.fogColor = new T.Color("#12101f");
    s.scene.add(new T.HemisphereLight("#8e8cc8", "#3c3450", 2.0)); const key = new T.DirectionalLight("#a8b0e8", 1.0); key.position.set(-5, 9, 8); s.scene.add(key);
    s.ground("#6a627e", { size: 60, amp: 1.6, near: 6, rough: 0.22 });
    const g = new T.SphereGeometry(16, 40, 24), p = g.attributes.position, a = s.r() * 9; for (let i = 0; i < p.count; i++) { const x = p.getX(i), y = p.getY(i), z = p.getZ(i), k = 1 + 0.13 * sin(x * 0.7 + a) * sin(y * 0.9 + z * 0.5) + 0.07 * sin(x * 1.9 + z * 1.7 + a); p.setXYZ(i, x * k * 0.8, y * k * 0.5, z * k * 2); } g.computeVertexNormals();
    s.add(g, new T.MeshLambertMaterial({ color: "#5e5674", side: T.BackSide, map: speckle(s.r, 0.25, 64), flatShading: true }), 0, 0.5, -14, s.scene, false).material.map.repeat.set(20, 12);
    const spikes = Array.from({ length: 90 }, () => ({ x: s.r.range(-10, 10), z: s.r.range(-28, 4), s: s.r(), a: s.r() * 6 })), up = spikes.filter((q) => !s.clear(q.x, q.z, 3.6));
    s.many(new T.ConeGeometry(0.4, 1, 6), "#625a78", spikes.filter((q) => q.z < 1), (o, q) => { const h = 1 + q.s * 3; o.position.set(q.x, 7.6 - abs(q.x) * 0.26 - h / 2, q.z); o.rotation.set(PI, q.a, 0); o.scale.set(0.6 + q.s, h, 0.6 + q.s); });
    s.many(new T.ConeGeometry(0.45, 1, 6), "#6a627e", up.slice(0, 44), (o, q) => { const h = 0.5 + q.s * 2.2; o.position.set(q.x, s.height(q.x, q.z) + h / 2 - 0.1, q.z); o.scale.set(0.6 + q.s, h, 0.6 + q.s); });
    s.rocks(up.slice(44), "#6e6684", [0.2, 1]);
    const spots = [[-3.3, -2.2], [3.6, -3.4], [-4.8, -8], [4.4, -10], [-2.6, -14], [2.4, -18], [5, 0.6], [-5, 1.4]];
    spots.forEach(([x, z], i) => { const y = s.height(x, z); for (let k = 0; k < 5; k++) { const h = s.r.range(0.4, 1.25), m = s.add(new T.CylinderGeometry(0.02, 0.12, h, 5), new T.MeshLambertMaterial({ color: glow, emissive: glow, emissiveIntensity: 0.62, flatShading: true }), x + s.r.range(-0.35, 0.35), y + h * 0.4, z + s.r.range(-0.3, 0.3), s.scene, false); m.rotation.set(s.r.range(-0.5, 0.5), 0, s.r.range(-0.5, 0.5)); } s.lamp(x, y + 0.7, z + 0.5, glow, 7, 8, i % 2 ? 0.05 : 0.09, s.scene, 3); });
    const pool = s.add(new T.CircleGeometry(2.6, 20).rotateX(-PI / 2), new T.MeshPhongMaterial({ color: mixHex(glow, "#0c1430", 0.72), specular: glow, shininess: 90 }), 1.2, s.height(1.2, -8) + 0.12, -8, s.scene, false); pool.scale.z = 1.5; s.step((t) => { pool.position.y = s.height(1.2, -8) + 0.12 + 0.01 * sin(t); });
    s.cast(); if (s.spec.people) s.lamp(0, 1.5, 1.9, "#ffc890", 5, 6, 0.1, s.scene, 0);
    return [[[-1.6, 1.9, 6.4], [0, 1.8, 5.2], [0.2, 1.5, -6], [0.2, 1.4, -6], 52], [[2.2, 1.45, 4.4], [1.1, 1.4, 3.8], [0, 1.0, 0], [0, 1.0, 0], 46], [[-1.9, 0.75, 4.2], [-1.1, 0.85, 3.8], [0.6, 1.5, -4], [0.4, 1.3, -4], 58]];
  },
};
Object.assign(PLACES, MORE);
export const PLACE_NAMES = Object.keys(PLACES);

// ------------------------------------------------------------------ drawing
const FULL = "varying vec2 v;void main(){v=uv;gl_Position=vec4(position.xy,0.,1.);}";
export class Stage {
  constructor(canvas) {
    this.gl = new T.WebGLRenderer({ canvas, antialias: false, preserveDrawingBuffer: true, powerPreference: "high-performance" });
    this.gl.setPixelRatio(1); this.gl.setSize(W, H, false); this.gl.outputColorSpace = T.LinearSRGBColorSpace;
    this.gl.shadowMap.enabled = true; this.gl.shadowMap.type = T.PCFShadowMap;
    const near = { minFilter: T.NearestFilter, magFilter: T.NearestFilter }, soft = { minFilter: T.LinearFilter, magFilter: T.LinearFilter };
    this.main = new T.WebGLRenderTarget(W, H, near); this.main.depthTexture = new T.DepthTexture(W, H); this.soft = new T.WebGLRenderTarget(W / 2, H / 2 | 0, soft); this.soft2 = this.soft.clone(); this.b1 = new T.WebGLRenderTarget(W / 4, H / 4 | 0, soft); this.b2 = this.b1.clone(); this.out = new T.WebGLRenderTarget(W, H, near);
    this.quad = new T.Mesh(new T.PlaneGeometry(2, 2)); this.quad.frustumCulled = false; this.flat = new T.Scene().add(this.quad); this.eye = new T.Camera();
    const pass = (uniforms, fragmentShader) => new T.ShaderMaterial({ uniforms, vertexShader: FULL, fragmentShader, depthTest: false, depthWrite: false });
    this.bright = pass({ a: { value: this.main.texture } }, "varying vec2 v;uniform sampler2D a;void main(){vec3 c=texture2D(a,v).rgb;gl_FragColor=vec4(c*smoothstep(.62,1.05,max(c.r,max(c.g,c.b))),1.);}");
    this.blur = pass({ a: { value: null }, d: { value: new T.Vector2() } }, "varying vec2 v;uniform sampler2D a;uniform vec2 d;void main(){vec3 c=texture2D(a,v).rgb*.227;for(int i=1;i<5;i++){float w=i==1?.195:i==2?.122:i==3?.054:.016;c+=(texture2D(a,v+d*float(i)).rgb+texture2D(a,v-d*float(i)).rgb)*w;}gl_FragColor=vec4(c,1.);}");
    // Thin dark outlines from depth, then few colour steps with an ordered dither: the pixel-art look.
    this.copy = pass({ a: { value: this.main.texture } }, "varying vec2 v;uniform sampler2D a;void main(){gl_FragColor=vec4(texture2D(a,v).rgb,1.);}");
    this.who = new T.WebGLRenderTarget(W, H, near); this.who.depthTexture = new T.DepthTexture(W, H); this.white = new T.MeshBasicMaterial({ color: "#ffffff", side: T.DoubleSide });
    this.pic = new T.WebGLRenderTarget(PW, PH, near); this.pic.depthTexture = new T.DepthTexture(PW, PH); this.painted = new T.WebGLRenderTarget(PW, PH, near);
    this.last = pass({ s: { value: this.soft.texture }, dof: { value: 0.5 }, grim: { value: 0 }, sat: { value: 1 }, vig: { value: 0.94 }, bloom: { value: 0.55 }, tint: { value: new T.Vector3(1, 1, 1) }, a: { value: this.main.texture }, b: { value: this.b1.texture }, z: { value: this.main.depthTexture },
      w: { value: this.who.depthTexture }, apart: { value: 0 }, fore: { value: new T.Vector4(1, 1, 1, 1) }, rear: { value: new T.Vector4(1, 1, 1, 1) }, warm: { value: new T.Vector2() }, steps: { value: 26 }, cell: { value: 1 }, grain: { value: 0.85 } }, `varying vec2 v;uniform sampler2D a,b,z,s,w;uniform float dof,grim,sat,vig,bloom,apart,steps,cell,grain;uniform vec3 tint;uniform vec4 fore,rear;uniform vec2 warm;vec2 at;
      float L(float d){return .1*400./(400.-d*(400.-.1));}
      float D(vec2 o){return L(texture2D(z,at+o*cell/vec2(${W}.,${H}.)).r);}
      float B(vec2 p){ivec2 q=ivec2(mod(p,4.));int i=q.x+q.y*4;float m[16]=float[16](0.,8.,2.,10.,12.,4.,14.,6.,3.,11.,1.,9.,15.,7.,13.,5.);return (m[i]+.5)/16.;}
      float P(vec2 o){vec2 p=at+o*cell/vec2(${W}.,${H}.);float d=texture2D(w,p).r;return apart>.5&&d<.99999&&abs(L(d)-L(texture2D(z,p).r))<.02?1.:0.;}
      void main(){vec2 px=floor(gl_FragCoord.xy/cell);at=cell>1.?(px*cell+floor(cell*.5)+.5)/vec2(${W}.,${H}.):v;
        vec3 c=texture2D(a,at).rgb;float d=D(vec2(0)),me=P(vec2(0));float e=max(max(D(vec2(1,0)),D(vec2(-1,0))),max(D(vec2(0,1)),D(vec2(0,-1))))-d;vec4 k=mix(rear,fore,me);
        float ink=.42*k.w;if(me>.5&&k.w>1.02){float out1=min(min(P(vec2(1,0)),P(vec2(-1,0))),min(P(vec2(0,1)),P(vec2(0,-1))));c*=1.-.75*(k.w-1.)*(1.-out1);}
        c*=1.-min(.95,ink)*step((.12+d*.05)/max(1.,k.w),e)*(1.-smoothstep(18.,60.,d));c=mix(c,texture2D(s,at).rgb,smoothstep(.26,.52,abs(at.y-.52))*dof);
        c*=k.x;c=(c-.42)*k.y+.42;float g=dot(c,vec3(.3,.59,.11));c=max(mix(vec3(g),c,k.z),0.);float h=mix(warm.y,warm.x,me);c*=vec3(1.+.22*h,1.+.02*h,1.-.24*h);
        c+=texture2D(b,at).rgb*bloom;c=c/(1.+max(max(c.r,max(c.g,c.b))-1.,0.)*.8);
        c=mix(c,pow(max(c,0.)*1.12,vec3(1.45))*vec3(.96,.98,1.)+vec3(.004,.006,.01),grim);c=mix(vec3(dot(c,vec3(.3,.59,.11))),c,sat)*tint;
        vec2 q=v-.5;c*=1.06-vig*dot(q,q);c=floor(clamp(c,0.,1.)*steps+B(px)*grain)/steps;gl_FragColor=vec4(c,1.);}`);
    // A 2D background: one still view of the place, painted flat, that slides behind the people.
    this.brush = pass({ a: { value: this.pic.texture }, z: { value: this.pic.depthTexture }, kind: { value: 0 }, line: { value: 1 }, n: { value: 9 } }, `varying vec2 v;uniform sampler2D a,z;uniform float kind,line,n;const vec2 S=vec2(${PW}.,${PH}.);
      float D(vec2 p){float d=texture2D(z,p).r;return .1*400./(400.-d*(400.-.1));}
      float B(vec2 p){ivec2 q=ivec2(mod(p,4.));int i=q.x+q.y*4;float m[16]=float[16](0.,8.,2.,10.,12.,4.,14.,6.,3.,11.,1.,9.,15.,7.,13.,5.);return (m[i]+.5)/16.;}
      vec3 K(vec2 p,float w){vec3 best=vec3(0);float low=9.;for(int k=0;k<4;k++){vec2 s=vec2(k==0||k==2?-1.:1.,k<2?-1.:1.);vec3 m=vec3(0);float q=0.;for(int i=0;i<4;i++)for(int j=0;j<4;j++){vec3 c=texture2D(a,p+s*vec2(i,j)*w/S).rgb;m+=c;q+=dot(c,c);}m/=16.;q=q/16.-dot(m,m);if(q<low){low=q;best=m;}}return best;}
      void main(){float cell=kind>1.5&&kind<2.5?3.:1.;vec2 px=floor(gl_FragCoord.xy/cell),p=(px*cell+floor(cell*.5)+.5)/S;vec2 o=cell/S;
        vec3 c=cell>1.?K(p,1.):K(p,kind<.5?1.35:2.7);float d=D(p),e=max(max(D(p+vec2(o.x,0)),D(p-vec2(o.x,0))),max(D(p+vec2(0,o.y)),D(p-vec2(0,o.y))))-d;
        float l=max(c.r,max(c.g,c.b)),m=kind<.5?n*1.7:kind<1.5?n*.6:n,q=(floor(l*m+(kind>1.5&&kind<2.5?B(px):.5)))/m;if(kind<2.5)c*=clamp(max(q,.5/m)/max(l,.004),0.,3.);
        float edge=step(.1+d*.045,e)*(1.-smoothstep(30.,90.,d));
        if(kind>2.5){float g=dot(c,vec3(.3,.59,.11));vec3 r=texture2D(a,p+vec2(o.x,0)).rgb,u=texture2D(a,p+vec2(0,o.y)).rgb;float t=dot(abs(r-texture2D(a,p).rgb)+abs(u-texture2D(a,p).rgb),vec3(.34));float h=mod(gl_FragCoord.x+gl_FragCoord.y,g<.12?3.:g<.24?5.:g<.38?8.:999.)<1.?1.:0.;vec3 paper=mix(vec3(.93,.89,.8),c*1.5+.18,.42);c=paper*(1.-.45*h)*(1.-min(.9,line)*max(edge,step(.2,t)*.6));}
        else c*=1.-min(.95,(kind<.5?.5:.72)*line)*edge;gl_FragColor=vec4(c,1.);}`);
    this.lay = new T.ShaderMaterial({ uniforms: { a: { value: this.painted.texture }, z: { value: this.pic.depthTexture }, o: { value: new T.Vector2() } }, vertexShader: FULL, depthTest: true, depthWrite: true, depthFunc: T.AlwaysDepth,
      fragmentShader: `uniform sampler2D a,z;uniform vec2 o;void main(){vec2 p=(gl_FragCoord.xy+o)/vec2(${PW}.,${PH}.);gl_FragColor=vec4(texture2D(a,p).rgb,1.);gl_FragDepth=texture2D(z,p).r;}` });
    this.kept = new Map(); this.pixels = new Uint8Array(W * H * 4);
  }
  build(spec) {
    const { shot, start, cut, where, mood, aim, lens, corner, style, tone, ...set } = spec, p = style?.people ?? {}, b = style?.back ?? {}, key = JSON.stringify([set, tone, p.as, p.pixels, p.moves, p.head, p.size, p.as === "2d" && (p.outline ?? 100) < 15, b.as, b.sky, b.light, b.haze, p.as === "2d" ? mood : ""]);
    if (this.kept.has(key)) return this.kept.get(key);
    const s = new Place({ ...spec }); s.views = PLACES[spec.place](s); s.weather(); if (spec.lights === "off") s.scene.traverse((l) => { if (l.isLight) l.intensity *= s.indoor ? 0.5 : 0.8; });
    s.scene.traverse((l) => { if (l.isLight) { l.layers.enableAll(); if (/^#[0-9a-f]{6}$/i.test(b.light ?? "")) { const own = new T.Color(b.light), k = max(l.color.r, l.color.g, l.color.b); l.color.lerp(own.multiplyScalar(k / max(own.r, own.g, own.b, 0.01)), 0.65); } } });
    if (b.as === "2d") for (const f of s.faces) { const m = new T.Mesh(new T.CircleGeometry(0.42, 16).rotateX(-PI / 2), new T.MeshBasicMaterial({ color: "#0c0a16", transparent: true, opacity: 0.42, depthWrite: false })); m.scale.z = 0.5; m.layers.set(PEOPLE); s.scene.add(m); const under = () => m.position.set(f.body.position.x, f.body.position.y + 0.035, f.body.position.z); under(); s.step(under); }
    s.flip = ((spec.seed ?? 0) >> 4) % 2 ? -1 : 1; s.camera = new T.PerspectiveCamera(46, W / H, 0.1, 400); s.camera.layers.enable(PEOPLE);
    this.kept.set(key, s);
    if (this.kept.size > 5) { const [old, v] = this.kept.entries().next().value; this.kept.delete(old); this.free(v); }
    return s;
  }
  // The camera list for a scene: first the whole place, then the people together, faces and objects in turn.
  shot(s, n) {
    if (!s.list) {
      const f = BOXED.has(s.spec.place) ? 1 : s.flip, turn = (v) => [...v.slice(0, 4).map(([x, y, z]) => [x * f, y, z]), v[4]], v = s.views.map(turn);
      const face = (p, near) => { const toward = clamp(cos(p.face) * 1.2, -1, 1), x = p.x + toward * near, z = p.z + near * 0.85, eye = [p.x + toward * 0.12, p.y - 0.09, p.z]; return [[x + 0.14, p.y + 0.05, z], [x - 0.06, p.y + 0.03, z - 0.18], eye, eye, 38, p.moving ? p : null]; };
      const thing = (o) => { const { d, y, up } = o.view, sx = o.x > 0 ? -1 : 1, at = [o.x, y + up, o.z]; const by = o.x ? o.x - sx * d * 0.3 : 0; return [[by, y + 0.5, o.z + d], [by + sx * d * 0.1, y + 0.4, o.z + d * 0.88], at, at, 46]; };
      const seenNow = !s.faces[0]?.moving; const faces = s.faces.slice(0, s.faces[0]?.moving ? 1 : 3).map((p) => face(p, 1.75)), seen = s.shown.filter((o) => seenNow && o.view.d && !["bird", "aircraft"].includes(o.name)).map(thing);
      s.list = s.faces.length ? [v[0], ...(seen.length ? [seen[0]] : []), v[1], ...faces.slice(0, 1), v[2], ...faces.slice(1, 2), ...seen.slice(1), ...v.slice(3), ...faces.slice(2)] : [v[0], ...seen, v[2] ?? v[0], ...v.slice(3)];
    }
    return s.list[n % s.list.length];
  }
  // One shot the storyboard asked for: the place, everybody, one person (by number) or a thing, seen through a lens.
  aimed(s, spec) {
    const { aim, lens = "normal", shot: n = 0 } = spec, f = BOXED.has(spec.place) ? 1 : s.flip, inside = s.indoor && !["underwater", "void", "cave", "hall"].includes(spec.place), top = inside ? 2.75 : 99;
    const side = n % 2 ? -1 : 1, away = (at, [x, y, z], pull = 0.92) => { y = min(top, y); return [[at[0] + x, y, at[2] + z], [at[0] + x * pull, at[1] + (y - at[1]) * (pull + 1) / 2, at[2] + z * pull], at, at]; };
    if (aim === "detail") { const v = DETAILS[spec.place] ?? CORNERS; return v[(spec.corner ?? n) % v.length]; }
    const o = s.shown.find((o) => o.name === aim), p = s.faces[+aim];
    if (aim === "computer" && spec.place === "control_room") { const x = side * 0.5, k = lens === "close" ? 0.75 : 0; return [[x, 1.75, -1.62 - k * 0.4], [-x * 0.4, 1.85, -1.8 - k * 0.4], [x * 0.7, 1.86, -3.4], [-x * 0.3, 1.88, -3.4], 66]; }   // the wall of screens
    if (o) {
      const { d, y, up } = o.view, sx = o.x ? Math.sign(o.x) : side, at = [o.x, y + up, o.z], big = d > 6, k = lens === "close" ? (big ? 0.8 : 0.72) : 1, ground = s.height(o.x + sx * d * 0.3, o.z + d * k);
      return [...away(at, [sx * d * 0.3 * k, lens === "low" ? ground + (big ? 0.6 : 0.4) : lens === "high" ? y + d * 0.55 : y + 0.5, d * k], lens === "close" ? 0.82 : 0.9), inside ? 50 : 46];
    }
    if (p && aim !== "people" && aim !== "place") {
      const toward = clamp(cos(p.face) * 1.2, -1, 1) || 0.4, eye = [p.x + toward * 0.1, p.y - 0.09, p.z], walk = p.moving ? p : null;
      if (lens === "behind" && !inside) { const b = [cos(p.face), -sin(p.face)]; return [[p.x - b[0] * 2.1 + 0.5, p.y + 0.35, p.z - b[1] * 2.1 + 0.9], [p.x - b[0] * 1.8 + 0.5, p.y + 0.3, p.z - b[1] * 1.8 + 0.8], [p.x + b[0] * 4, p.y - 0.35, p.z + b[1] * 4 - 1.5], [p.x + b[0] * 4, p.y - 0.35, p.z + b[1] * 4 - 1.5], 50, walk]; }
      if (lens === "low") return [...away([eye[0], eye[1] - 0.12, eye[2]], [toward * 1.3, max(0.3, p.y - 1.05), 2.3]), 42, walk];
      if (lens === "high") return [...away([eye[0], eye[1] - 0.45, eye[2]], [toward * 1.7, p.y + 1.7, inside ? 2.5 : 3.1]), 44, walk];
      const near = lens === "close" ? 1.22 : lens === "behind" ? 1.6 : 2.35;
      const lean = toward * [1, 0.62, 1.15][n % 3], far = near * 1.24 / hypot(lean, 0.85);     // the same distance from every face, from slightly different sides
      return [...away([eye[0], eye[1] - (near > 2 ? 0.2 : 0), eye[2]], [lean * far, p.y + 0.04, 0.85 * far], 0.88), lens === "close" ? 40 : 38, walk];
    }
    const turn = ([x, y, z]) => [x * f, y, z], v = s.views[aim === "people" && s.faces.length ? 1 : n && s.views.length > 2 ? [0, 2, 3][n % 3] ?? 0 : 0] ?? s.views[0], [a, b, la, lb] = v.slice(0, 4).map(turn);
    if (lens === "high") return [[a[0], min(top, a[1] + 3.2), a[2] + (inside ? 0 : 1)], [b[0], min(top, b[1] + 2.9), b[2] + (inside ? 0 : 1)], [la[0], 0.6, la[2]], [lb[0], 0.6, lb[2]], v[4]];
    if (lens === "low") return [[a[0], max(-0.1, s.height(a[0], a[2])) + (spec.offshore ? 1.1 : 0.45), a[2]], [b[0], max(-0.1, s.height(b[0], b[2])) + (spec.offshore ? 1.1 : 0.45), b[2]], [la[0], la[1] + 0.7, la[2]], [lb[0], lb[1] + 0.7, lb[2]], v[4]];
    return [a, b, la, lb, v[4]];
  }
  free(s) {
    s.scene.traverse((o) => { o.geometry?.dispose(); o.dispose?.(); for (const m of [o.material].flat()) if (m) { for (const k of ["map", "emissiveMap"]) if (m[k] && m[k] !== glowTex) m[k].dispose(); m.dispose(); } });
  }
  draw(spec, t, length) {
    const s = this.build(spec), n = spec.shot ?? 0, [a, b, la, lb, fov, walker] = spec.aim ? this.aimed(s, spec) : this.shot(s, n);
    let k = clamp(t / max(length, 0.1)); k = k * k * (3 - 2 * k);
    const reach = clamp(length / 16, 0.3, 1), q = 0.5 + (k - 0.5) * reach, L = (u, v, i) => u[i] + (v[i] - u[i]) * q;
    if (!s.fill) { s.fill = new T.PointLight("#ffe9d2", 0, 11, 1.1); s.fill.layers.enableAll(); s.scene.add(s.fill); }
    s.camera.fov = fov; s.camera.updateProjectionMatrix(); s.camera.position.set(L(a, b, 0), L(a, b, 1), L(a, b, 2)); s.camera.lookAt(L(la, lb, 0), L(la, lb, 1), L(la, lb, 2)); s.camera.updateMatrixWorld();
    s.fill.position.set(s.camera.position.x * 0.6 - 1.2, 2.4, max(2.6, s.camera.position.z * 0.62)); s.fill.intensity = { night: 6, dusk: 5, dawn: 4, day: 0 }[spec.time] + (s.indoor ? 2 : 0) + (spec.place === "city" ? 4 : 0);
    const st = { ...spec.style }, people = st.people ?? {}, back = st.back ?? {}, flat = back.as === "2d", on = flat ? floor(t * 8 + 1e-6) / 8 : t;   // painted places move on threes
    if (flat) { const mid = (u, v) => u.map((x, i) => (x + v[i]) / 2); s.camera.position.set(...mid(a, b)); s.camera.lookAt(...mid(la, lb)); s.camera.updateMatrixWorld(); }
    for (const step of s.steps) step(step.acting ? t : on, s.camera);
    if (walker) { const dx = walker.body.position.x - walker.x, dz = walker.body.position.z - walker.z; s.camera.position.x += dx; s.camera.position.z += dz; s.camera.updateMatrixWorld(); }   // walk along with them
    const g = this.gl, run = (m, to) => { this.quad.material = m; g.setRenderTarget(to); g.render(this.flat, this.eye); };
    if (flat) {
      const cam = s.camera, key = [spec.start, n, on, spec.aim, spec.lens, spec.corner, back.paint, back.outline, back.steps, back.haze].join(), way = Math.sign(b[0] - a[0]) || (n % 2 ? 1 : -1), near = Math.sign(hypot(a[0] - la[0], a[2] - la[2]) - hypot(b[0] - lb[0], b[2] - lb[2]));
      const wide = Math.atan(Math.tan(fov * PI / 360) * PH / H) * 360 / PI, ox = Math.round((PW - W) / 2 + way * (q - 0.5) * 46), oy = Math.round((PH - H) / 2 - near * (q - 0.5) * 16);
      if (s.pictured !== key || this.last_ !== s) {
        s.pictured = key; this.last_ = s; cam.fov = wide; cam.aspect = PW / PH; cam.updateProjectionMatrix(); cam.layers.set(0); g.setRenderTarget(this.pic); g.render(s.scene, cam);
        const u = this.brush.uniforms; u.kind.value = { painted: 0, flat: 1, pixel: 2, ink: 3 }[back.paint] ?? 0; u.line.value = (back.outline ?? 100) / 100; u.n.value = 4 + (back.steps ?? 50) / 10; run(this.brush, this.painted);
      }
      this.lay.uniforms.o.value.set(ox, oy); run(this.lay, this.main);
      const paper = s.scene.background; s.scene.background = null; g.autoClear = false; cam.fov = wide; cam.aspect = PW / PH; cam.setViewOffset(PW, PH, ox, PH - H - oy, W, H); cam.layers.set(PEOPLE);
      g.setRenderTarget(this.main); g.render(s.scene, cam);
      g.autoClear = true; s.scene.background = paper;
    } else { g.setRenderTarget(this.main); g.render(s.scene, s.camera); }
    const dial = (x, y = 100) => (x ?? y) / 100, pw = [dial(people.bright), dial(people.contrast), dial(people.colour), dial(people.outline)], bw = [dial(back.bright), dial(back.contrast), dial(back.colour), flat ? 0 : dial(back.outline)], apart = s.faces.length > 0 && (String(pw) !== String(bw) || (people.warmth ?? 0) !== (back.warmth ?? 0));
    if (apart) { const paper = s.scene.background; s.scene.background = null; s.scene.overrideMaterial = this.white; s.camera.layers.set(PEOPLE); g.shadowMap.autoUpdate = false; g.setRenderTarget(this.who); g.render(s.scene, s.camera); g.shadowMap.autoUpdate = true; s.scene.overrideMaterial = null; s.scene.background = paper; }
    if (flat) { s.camera.clearViewOffset(); s.camera.aspect = W / H; } s.camera.layers.enableAll();
    run(this.bright, this.b1); this.blur.uniforms.a.value = this.b1.texture; this.blur.uniforms.d.value.set(4 / W, 0); run(this.blur, this.b2); this.blur.uniforms.a.value = this.b2.texture; this.blur.uniforms.d.value.set(0, 4 / H); run(this.blur, this.b1);
    run(this.copy, this.soft); for (const [from, to, x, y] of [[this.soft, this.soft2, 1.5 / (W / 2), 0], [this.soft2, this.soft, 0, 1.5 / (H / 2)]]) { this.blur.uniforms.a.value = from.texture; this.blur.uniforms.d.value.set(x, y); run(this.blur, to); }
    const grim = spec.tone === "grim", u = this.last.uniforms, tint = { warm: [1.05, 0.98, 0.88], sad: [0.84, 0.94, 1.06], tense: [1.14, 0.86, 0.8], eerie: [0.88, 1.05, 0.86], grand: [1.05, 1.01, 0.96], memory: [1.12, 0.98, 0.78] }[spec.mood] ?? [1, 1, 1];
    u.grim.value = grim ? (s.indoor ? 0.62 : 0.5) : 0; u.sat.value = (grim ? 0.74 : 1) * (spec.mood === "sad" ? 0.82 : spec.mood === "memory" ? 0.62 : 1); u.vig.value = grim ? 1.5 : 0.94; u.bloom.value = grim ? 0.5 : 0.55; u.tint.value.set(...tint);
    const both = st.all ?? {}; u.apart.value = apart ? 1 : 0; u.fore.value.set(...pw); u.rear.value.set(...bw); u.warm.value.set((people.warmth ?? 0) / 100, (back.warmth ?? 0) / 100); u.dof.value = flat ? 0 : 0.5 * dial(back.blur); u.cell.value = { fine: 1, medium: 2, chunky: 3 }[both.pixels] ?? 1; u.steps.value = 6 + 20 * dial(both.colours); u.grain.value = 0.85 * dial(both.dither); u.bloom.value *= dial(both.glow); u.vig.value *= dial(both.edges);
    run(this.last, this.out);
  }
  read(into, at) {                                              // rows come out top to bottom, three bytes a pixel
    const p = this.pixels; this.gl.readRenderTargetPixels(this.out, 0, 0, W, H, p);
    for (let y = 0; y < H; y++) { let i = (H - 1 - y) * W * 4, o = at + y * W * 3; for (let x = 0; x < W; x++, i += 4, o += 3) { into[o] = p[i]; into[o + 1] = p[i + 1]; into[o + 2] = p[i + 2]; } }
  }
}
