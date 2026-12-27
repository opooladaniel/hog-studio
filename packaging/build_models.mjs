// Makes the small model files in src/hogstudio/web/three/models from the original CC0 packs. Only needed when the models change.
//   npm i @gltf-transform/core @gltf-transform/functions @gltf-transform/extensions meshoptimizer ndarray-pixels sharp
//   node build_models.mjs <people folder> <animals folder> <extras folder> <output folder>
// People:  Ultimate Animated Character Pack, Nov 2019, https://quaternius.com/packs/ultimatedanimatedcharacter.html
// Animals: Ultimate Animated Animal Pack, July 2021, https://quaternius.com/packs/ultimateanimatedanimals.html
// Extras:  Animated Monster Pack and Animated Robot (Quaternius), KayKit Skeletons 1.0 (Kay Lousberg)
import { Logger, NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { prune, dedup, weld, simplify, quantize, resample } from "@gltf-transform/functions";
import { MeshoptSimplifier } from "meshoptimizer";
import { getPixels } from "ndarray-pixels";
import fs from "node:fs";
import path from "node:path";

const [people, animals, extras, out] = process.argv.slice(2);
const io = new NodeIO().setLogger(new Logger(Logger.Verbosity.SILENT)).registerExtensions(ALL_EXTENSIONS);
await MeshoptSimplifier.ready;
const CLIPS = { Idle: "idle", Walk: "walk", Run: "run", SitDown: "sit", SwordSlash: "fight", Punch: "punch", PickUp: "kneel", Death: "lie", Shoot_OneHanded: "aim" };
const BEASTS = { Idle: "idle", Idle_2: "idle2", Walk: "walk", Gallop: "run", Eating: "eat" };

async function bake(doc) {                                   // turn small colour-chart pictures into one colour per corner
  for (const mesh of doc.getRoot().listMeshes()) for (const p of mesh.listPrimitives()) {
    const m = p.getMaterial(), t = m?.getBaseColorTexture(), uv = p.getAttribute("TEXCOORD_0");
    if (t && uv) {
      const px = await getPixels(t.getImage(), t.getMimeType()), [w, h] = px.shape, n = uv.getCount(), c = new Float32Array(n * 3), e = [];
      for (let i = 0; i < n; i++) { uv.getElement(i, e); const x = Math.min(w - 1, Math.max(0, Math.floor((e[0] % 1 + 1) % 1 * w))), y = Math.min(h - 1, Math.max(0, Math.floor((e[1] % 1 + 1) % 1 * h))); for (let k = 0; k < 3; k++) c[i * 3 + k] = px.get(x, y, k) / 255; }
      p.setAttribute("COLOR_0", doc.createAccessor().setType("VEC3").setArray(c).setBuffer(doc.getRoot().listBuffers()[0]));
    }
    m?.setBaseColorTexture(null).setNormalTexture(null).setMetallicRoughnessTexture(null).setEmissiveTexture(null).setOcclusionTexture(null);
    for (const a of ["TEXCOORD_0", "TEXCOORD_1", "NORMAL", "TANGENT"]) p.setAttribute(a, null);
  }
}
async function make(file, name, clips, { ratio = 0.5, mesh = true } = {}) {
  const doc = (await io.read(file)).setLogger(new Logger(Logger.Verbosity.SILENT)), seen = new Set();
  for (const a of doc.getRoot().listAnimations()) { const short = clips?.[a.getName().split("|").pop()]; if (!short || seen.has(short)) { for (const c of a.listChannels()) c.dispose(); for (const q of a.listSamplers()) q.dispose(); a.dispose(); } else { seen.add(short); a.setName(short); } }
  if (!mesh) for (const n of doc.getRoot().listNodes()) if (n.getMesh()) { n.setMesh(null); }
  await bake(doc);
  await doc.transform(resample(), prune({ keepLeaves: true, keepAttributes: false }), dedup(), weld(), ...(ratio < 1 ? [simplify({ simplifier: MeshoptSimplifier, ratio, error: 0.004 })] : []), quantize({ quantizePosition: 12, quantizeColor: 8 }));
  await io.write(path.join(out, name + ".glb"), doc);
  console.log(name.padEnd(24), (fs.statSync(path.join(out, name + ".glb")).size / 1024 | 0) + " KB", [...seen].join(" "));
}
const skip = /^(BaseCharacter|Cow|Pug|Knight_Golden_Male|Chef_Hat|VikingHelmet|Ninja_Sand|Ninja_Sand_Female|Cowboy_Hair)\./;
await make(path.join(people, "BaseCharacter.glb"), "clips", CLIPS, { mesh: false, ratio: 1 });
for (const f of fs.readdirSync(people).filter((f) => f.endsWith(".glb") && !skip.test(f)).sort()) await make(path.join(people, f), f.replace(".glb", "").toLowerCase(), {});
for (const [f, n] of [["Wolf", "wolf"], ["Horse", "horse"], ["Husky", "dog"], ["Fox", "fox"], ["Stag", "stag"], ["Cow", "cow"], ["Donkey", "donkey"]]) await make(path.join(animals, f + ".gltf"), n, BEASTS, { ratio: 0.8 });
await make(path.join(extras, "skeleton_minion.glb"), "skeleton", { Idle: "idle" });
await make(path.join(extras, "dragon.glb"), "dragon", {}, { ratio: 1 });
await make(path.join(extras, "robot.glb"), "robot", {}, { ratio: 1 });
