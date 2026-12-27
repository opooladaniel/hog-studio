"use strict";
// The Look screen: 2D or 3D people, 2D or 3D backgrounds, and how each of them looks, with a live picture.
const PARTS = {
  people: { title: "Characters", names: { "3d": "3D figures", art: "Detailed 2D", "2d": "Simple 2D", fine: "Fine", medium: "Medium", chunky: "Chunky", drawn: "Like drawn animation", smooth: "Smooth", snappy: "Snappy" },
    rows: [["pixels", "Pixel size", "2d art"], ["moves", "Movement", "2d art"], ["size", "Body size"], ["head", "Head size", "3d 2d"], ["outline", "Outline", "3d 2d"], ["bright", "Brightness"], ["contrast", "Contrast"], ["colour", "Colour strength"], ["warmth", "Cool to warm"]] },
  back: { title: "Backgrounds", names: { "3d": "3D sets", "2d": "2D pictures", painted: "Painted", flat: "Flat colours", pixel: "Chunky pixels", ink: "Pen and ink" },
    rows: [["paint", "Drawn as", "2d"], ["steps", "Shades of colour", "2d"], ["outline", "Outline"], ["bright", "Brightness"], ["contrast", "Contrast"], ["colour", "Colour strength"], ["warmth", "Cool to warm"], ["haze", "Haze"], ["blur", "Blur in the distance", "3d"], ["sky", "Sky colour"], ["light", "Light colour"]] },
  all: { title: "The whole picture", names: { fine: "Fine", medium: "Medium", chunky: "Chunky" },
    rows: [["pixels", "Pixel size"], ["colours", "Number of colours"], ["dither", "Dotted shading"], ["glow", "Glow"], ["edges", "Dark corners"]] },
};
const PRESETS = [
  ["3D storybook", {}], ["Detailed 2D people", { people: { as: "art" } }], ["2D people, 3D sets", { people: { as: "2d" } }], ["2D painted", { people: { as: "2d" }, back: { as: "2d" } }],
  ["Cartoon", { people: { as: "2d", outline: 180, colour: 125 }, back: { as: "2d", paint: "flat", colour: 125 } }], ["Retro game", { people: { as: "2d", pixels: "medium", moves: "snappy" }, back: { as: "2d", paint: "pixel" }, all: { colours: 35, edges: 40 } }],
  ["Pen and ink", { people: { as: "2d", colour: 60 }, back: { as: "2d", paint: "ink" }, all: { edges: 40 } }], ["3D people, 2D sets", { back: { as: "2d" } }], ["Black and white", { people: { colour: 0 }, back: { colour: 0, contrast: 125 } }],
];
const LOOK_NAMES = { kind: "Kind", outfit: "Clothes", colour: "Main colour", colour2: "Second colour", hair: "Hair colour", hairstyle: "Hairstyle", beard: "Beard", skin: "Skin", height: "Height", hat: "Hat or hood", holds: "Carries" };
const SHADES = { red: "#b23a3e", blue: "#3f6fb0", green: "#3f8656", purple: "#7a4a9c", black: "#3a3844", white: "#dcd8cc", brown: "#86603f", gold: "#c99a3a", grey: "#84889a", teal: "#2f8c8c", pink: "#cc6f92", orange: "#cc7434", blond: "#d9b45e" };
const deep = (x) => JSON.parse(JSON.stringify(x ?? {}));
const dressed = (scenes, style = book.style, looks = book.looks) => api(`/api/books/${book.id}/dress`, "POST", { style, looks, scenes });

async function lookStep(box) {
  const id = book.id, style = deep(book.style), looks = deep(book.looks), names = Object.keys(book.cast ?? {}), rules = state.settings;
  let who = names[0] ?? state.unnamed[0], place = "village", time = "day", here = false, view = "together", lens = "normal";
  const called = (n) => (n === "narrator" ? "The storyteller (I)" : cap(n));
  const cast = () => [who, ...[...names, ...state.unnamed].filter((n) => n !== who)].slice(0, 2).map((n) => ({ ...(book.cast?.[n] ?? { colour: SHADES.red, kind: "man", outfit: "casual", hair: "brown" }), name: n }));
  const scene = () => { const c = view === "empty" ? [] : view === "alone" ? cast().slice(0, 1) : cast(); return { start: 0, place, time, weather: "clear", people: c.length, seed: 77, doing: view === "together" ? "talk" : "stand", cast: c, shot: 0, aim: view === "empty" ? "place" : view === "alone" ? "0" : "people", lens: view === "alone" ? lens : "normal" }; };

  const img = el("img", { alt: "How it will look", class: "preview" }), note = el("p", { class: "soft", role: "status" }, "Drawing…");
  let wait, turn = 0, playing = false;
  const play = el("button", { type: "button", onclick: guard(async () => {
    playing = !playing; play.textContent = playing ? "Stop" : "Play"; if (!playing) return;
    const began = performance.now(); let shot = null, seen = -1;
    try { while (playing && img.isConnected) { if (seen !== turn) { seen = turn; shot = { ...(await dressed([scene()], style, looks))[0], tone: book.tone_now }; } const url = await sketch(shot, ((performance.now() - began) / 1000) % 10); if (img.src.startsWith("blob:")) URL.revokeObjectURL(img.src); img.src = url; } }
    finally { playing = false; play.textContent = "Play"; }
  }) }, "Play");
  const paint = (now = false) => { clearTimeout(wait); wait = setTimeout(guard(async () => {
    const mine = ++turn; note.textContent = "Drawing…";
    const url = await sketch({ ...(await dressed([scene()], style, looks))[0], tone: book.tone_now });
    if (mine !== turn) return URL.revokeObjectURL(url);
    if (img.src.startsWith("blob:")) URL.revokeObjectURL(img.src); img.src = url; note.textContent = `${view === "empty" ? "" : cast().slice(0, view === "alone" ? 1 : 2).map((c) => called(c.name)).join(" and ") + ", "}${view === "empty" ? cap(place.replaceAll("_", " ")) : place.replaceAll("_", " ")}, ${time}`;
  }), now ? 0 : 140); };
  let saving = null;
  const store_ = async () => { clearTimeout(saving); if (saving === null) return; saving = null; await api(`/api/books/${id}/look`, "PUT", { style, looks }); await refresh(); said.textContent = "Saved"; };
  const changed = () => { said.textContent = "Saving"; clearTimeout(saving); saving = setTimeout(guard(store_), 500); settle = store_; paint(); };

  // one setting: a list, a slider or a colour. Setting it back to normal forgets it.
  const store = (part) => (part === "back" && here ? ((style.places ??= {})[place] ??= {}) : (style[part] ??= {}));
  const tidy = () => { for (const p of Object.keys(style.places ?? {})) if (!Object.keys(style.places[p]).length) delete style.places[p]; };
  const value = (part, k) => { const rule = rules[part][k], normal = Array.isArray(rule) ? (typeof rule[0] === "string" ? rule[0] : rule[1]) : ""; const base = style[part]?.[k] ?? normal; return part === "back" && here ? style.places?.[place]?.[k] ?? base : base; };
  const control = (part, k, label) => {
    const rule = rules[part][k], set = (v) => { const normal = Array.isArray(rule) ? (typeof rule[0] === "string" ? rule[0] : rule[1]) : "", s = store(part); if (v === normal && !(part === "back" && here)) delete s[k]; else if (v === "") delete s[k]; else s[k] = v; tidy(); changed(); };
    if (rule === "colour") { const v = value(part, k), box = el("input", { type: "color", value: v || "#6aa0e0", "aria-label": label, oninput: (e) => { set(e.target.value); clear.hidden = false; same.hidden = true; } }), same = el("span", { class: "soft", hidden: Boolean(v) }, "Normal for the hour"), clear = el("button", { type: "button", class: "link", hidden: !v, onclick: () => { set(""); clear.hidden = true; same.hidden = false; } }, "Use the normal one"); return el("div", { class: "dial" }, el("span", {}, label), el("span", { class: "row" }, box, same, clear)); }
    if (typeof rule[0] === "string") return el("label", { class: "dial" }, label, el("select", { onchange: (e) => set(e.target.value) }, rule.map((v) => el("option", { value: v, selected: v === value(part, k) }, PARTS[part].names[v] ?? cap(v)))));
    const [least, normal, most] = rule, now = value(part, k), out = el("output", {}, now), bar = el("input", { type: "range", min: least, max: most, step: 5, value: now, "aria-label": label, oninput: (e) => { out.textContent = e.target.value; set(+e.target.value); }, ondblclick: () => { bar.value = normal; out.textContent = normal; set(normal); } });
    return el("div", { class: "dial" }, el("span", {}, label), bar, out);
  };
  const kind = (part) => { const v = style[part]?.as ?? "3d"; return el("div", { class: "pair", role: "radiogroup", "aria-label": PARTS[part].title }, (part === "people" ? ["3d", "art", "2d"] : ["3d", "2d"]).map((x) => el("button", { type: "button", role: "radio", "aria-checked": String(v === x), class: v === x ? "on" : "", onclick: () => { style[part] ??= {}; if (x === "3d") delete style[part].as; else style[part].as = x; changed(); draw(); } }, PARTS[part].names[x]))); };
  const dials = (part) => PARTS[part].rows.filter(([k, , only]) => (!only || only.split(" ").includes(style[part]?.as ?? "3d")) && !(part === "back" && here && ["paint", "steps"].includes(k))).map(([k, label]) => control(part, k, label));

  // one character
  const wearing = () => ({ ...(book.cast?.[who] ?? {}), ...(looks[who] ?? {}) });
  const person = (k) => {
    const now = wearing()[k], own = book.cast?.[who]?.[k], set = (v) => { looks[who] ??= {}; if (v === "" || v === own) delete looks[who][k]; else looks[who][k] = v; if (!Object.keys(looks[who]).length) delete looks[who]; changed(); };
    const flat = (style.people?.as ?? "3d") === "2d", dye = ["colour", "colour2", "hair"].includes(k), custom = /^#/.test(now ?? "");
    const list = el("select", { "aria-label": LOOK_NAMES[k], onchange: (e) => { if (e.target.value === "own") { box.hidden = false; set(box.value); } else { if (dye) box.hidden = true; set(e.target.value); } } }, own ? null : el("option", { value: "", selected: !now }, k === "holds" ? "What the story says" : "Automatic"),
      state.looks[k].filter((v) => !(k === "hat" && v === "auto") && !(k === "height" && v === "normal" && own)).map((v) => el("option", { value: v, selected: v === now }, cap(v === "armor" ? "armour" : v))), dye ? el("option", { value: "own", selected: custom }, "Choose any colour…") : null);
    const box = dye ? el("input", { type: "color", hidden: !custom, value: custom ? now : SHADES[now] ?? "#7a5a48", "aria-label": `${LOOK_NAMES[k]}, any colour`, oninput: (e) => set(e.target.value) }) : null;
    return el("div", { class: "dial" }, el("span", {}, LOOK_NAMES[k], ["hairstyle", "beard"].includes(k) && !flat ? el("small", { class: "soft" }, " 2D only") : null), el("span", { class: "row" }, list, box));
  };

  const said = el("span", { class: "soft", role: "status" }), body = el("div", { class: "look-side" });
  const everywhere = el("button", { type: "button", onclick: guard(async () => { await store_(); await api(`/api/books/${id}/look`, "PUT", { style, looks, everywhere: true }); toast("New books will start with this look."); }) }, "Use for new books too");
  const choose = (label, options, now, set) => el("label", {}, label, el("select", { onchange: (e) => { set(e.target.value); paint(); } }, options.map(([v, name]) => el("option", { value: v, selected: v === now }, name))));
  const plain = (x) => JSON.stringify(Object.fromEntries(Object.entries(x).filter(([k, v]) => k !== "places" && Object.keys(v).length).sort()));
  const presets = el("div", { class: "presets", role: "group", "aria-label": "Ready-made styles" }, PRESETS.map(([name, p]) => { const pic = el("img", { alt: "" }); return Object.assign(el("button", { type: "button", onclick: () => { const places = style.places; for (const k of Object.keys(style)) delete style[k]; Object.assign(style, deep(p), places ? { places } : {}); changed(); draw(); } }, pic, name), { pic, style_: p }); }));
  const samples = guard(async () => { for (const b of presets.children) { if (!b.isConnected || !book) return; b.pic.src = await sketch({ ...(await dressed([{ ...scene(), place: "village", time: "dusk", people: 2, cast: cast(), doing: "talk", aim: "people", lens: "normal" }], b.style_, looks))[0], tone: book.tone_now }); } });
  // what the scene AI thinks the book is, and a way to put it right
  const about = () => {
    if (book.planner_now === "words" || book.look !== "3d") return null;
    const panel = (...x) => el("section", { class: "panel" }, el("h2", {}, "The story"), ...x);
    if (!book.studied && !book.brief) {
      const mine = (j) => j.book === id && j.what === "brief", ask = el("button", { type: "button", disabled: jobs.some((j) => mine(j) && live(j)), onclick: guard(async () => { ask.disabled = true; await store_(); await api(`/api/books/${id}/study`, "POST"); await poll(); }) }, "Read the book for its story and characters");
      return panel(el("p", {}, "The scene AI first finds out what kind of story this is and who is in it. The colours and the characters' clothes follow from that. It does this by itself before the first video, or you can start it now and choose the look afterwards."), ask, board(mine, { onEnd: guard(async (all) => { ask.disabled = false; if (all.findLast(mine)?.state === "done" && step === "look" && book?.id === id) { await store_(); await refresh(); await go("look", false); } }) }));
    }
    const now = { ...book.brief }, note = el("span", { class: "soft", role: "status" });
    const save = guard(async () => { note.textContent = "Saving"; await api(`/api/books/${id}/brief`, "PUT", now); await refresh(); note.textContent = "Saved"; paint(); samples(); });
    const pick = (k, name) => el("label", {}, name, el("select", { onchange: (e) => { now[k] = e.target.value; save(); } }, now[k] ? null : el("option", { value: "" }, "Not sure"), state.story[k].map((v) => el("option", { value: v, selected: v === now[k] }, cap(v)))));
    return panel(el("p", { class: "soft" }, "How the scene AI understands your book. Change anything it got wrong. The colours follow the feeling, and new characters' clothes follow the rest. If you change when it happens, chapters are planned again the next time you make them."),
      el("div", { class: "row" }, pick("genre", "Kind of story"), pick("era", "When it happens"), pick("tone", "Feeling"), note),
      el("label", { class: "world" }, "What the world looks like", el("textarea", { rows: 2, maxlength: 200, onchange: (e) => { now.world = e.target.value; save(); } }, now.world ?? "")));
  };
  const draw = () => { for (const b of presets.children) { const on = plain(style) === plain(b.style_); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); } controls(); };
  const controls = () => body.replaceChildren(
    el("section", { class: "panel" }, el("h2", {}, "Characters"), kind("people"), dials("people")),
    el("section", { class: "panel" }, el("h2", {}, "One character"),
      names.length ? "" : el("p", { class: "soft" }, "The story's own characters appear here after the scene AI has read a chapter. Until then you can change the stand-ins."),
      el("label", { class: "dial" }, "Who", el("select", { onchange: (e) => { who = e.target.value; draw(); paint(); } }, names.length ? el("optgroup", { label: "In the story" }, names.map((n) => el("option", { value: n, selected: n === who }, called(n) + (looks[n] ? " (changed)" : "")))) : null, el("optgroup", { label: "People without a name" }, state.unnamed.map((n) => el("option", { value: n, selected: n === who }, n + (looks[n] ? " (changed)" : "")))))),
      Object.keys(LOOK_NAMES).map(person),
      looks[who] ? el("button", { type: "button", onclick: () => { delete looks[who]; changed(); draw(); } }, "Undo my changes to " + called(who)) : ""),
    el("section", { class: "panel" }, el("h2", {}, "Backgrounds"), kind("back"),
      el("label", { class: "dial" }, "Change", el("select", { onchange: (e) => { here = e.target.value === "here"; draw(); } }, el("option", { value: "all", selected: !here }, "Every place"), el("option", { value: "here", selected: here }, `Only this place: ${place.replaceAll("_", " ")}`))), dials("back"),
      here && style.places?.[place] ? el("button", { type: "button", onclick: () => { delete style.places[place]; changed(); draw(); } }, "Undo my changes to this place") : ""),
    el("section", { class: "panel" }, el("h2", {}, "The whole picture"), dials("all")),
    el("section", { class: "panel" }, el("button", { type: "button", onclick: () => { if (!confirm("Put every setting on this screen back to normal, characters included?")) return; for (const x of [style, looks]) for (const k of Object.keys(x)) delete x[k]; changed(); draw(); } }, "Reset everything")));
  const kinds = el("select", { onchange: guard(async () => { await change({ look: kinds.value }); await go("look", false); }) }, [["3d", "Full, 3D or 2D"], ["2d", "Simple, for very slow computers"]].map(([v, name]) => el("option", { value: v, selected: v === book.look }, name)));
  const tones = el("select", { onchange: guard(async () => { await change({ tone: tones.value }); paint(); samples(); }) }, [["auto", "Match the story"], ["storybook", "Storybook"], ["grim", "Grim"]].map(([v, name]) => el("option", { value: v, selected: v === book.tone }, name)));
  const top = el("div", { class: "row" }, el("label", {}, "Drawing", kinds), book.look === "3d" ? [el("label", {}, "Colours", tones), everywhere, said] : null);
  const on = onward("make", "Next: make it", el("button", { type: "button", onclick: guard(() => go("voice")) }, "Back"));
  if (book.look !== "3d") return box.append(el("section", { class: "panel" }, el("h2", {}, "How should it look?"), top, el("p", {}, "Simple drawings are painted without the graphics chip. They have no characters of their own and no settings.")), on);
  box.append(...[about()].filter(Boolean), el("section", { class: "panel" }, el("h2", {}, "How should it look?"), el("p", { class: "soft" }, "Choose a ready-made style. Change the details only if you want to."), top, presets,
    el("div", { class: "look" }, el("div", { class: "look-view" }, img, note, el("div", { class: "row" },
      choose("Place", state.places.map((p) => [p, cap(p.replaceAll("_", " "))]), place, (v) => { place = v; draw(); }), choose("Time", state.times.map((t) => [t, cap(t)]), time, (v) => (time = v)),
      choose("Show", [["together", "Two people"], ["alone", "This character, close"], ["full", "This character, whole"], ["empty", "Only the place"]], view, (v) => { view = v === "full" ? "alone" : v; lens = v === "full" ? "normal" : "close"; }), play)), body)), on);
  draw(); paint(true); samples();
}
