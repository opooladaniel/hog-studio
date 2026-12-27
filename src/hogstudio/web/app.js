"use strict";
const $ = (id) => document.getElementById(id);
const main = $("main");
let state = null, book = null, open = null, tab = "video", chosen = new Set(), dirty = false;

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (v === null || v === undefined) continue;
    else if (k in e && k !== "list") e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
  return e;
}
async function api(path, method = "GET", body) {
  const form = body instanceof FormData;
  const r = await fetch(path, { method, headers: { "X-Hog-Studio": "1", ...(body && !form ? { "Content-Type": "application/json" } : {}) },
    body: form ? body : body ? JSON.stringify(body) : undefined });
  if (!r.ok) {
    let msg = "Something went wrong.";
    try { const d = (await r.json()).detail; msg = typeof d === "string" ? d : "Some of those values can't be used."; } catch {}
    throw new Error(msg);
  }
  return r.headers.get("content-type")?.includes("json") ? r.json() : r.blob();
}
let toastTimer;
function toast(text) {
  $("toast").textContent = text; $("toast").hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => ($("toast").hidden = true), 7000);
}
const guard = (f) => async (...a) => { try { await f(...a); } catch (e) { toast(e.message); } };
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const megabytes = (n) => (n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : Math.round(n / 1e6) + " MB");
const cap = (s) => s[0].toUpperCase() + s.slice(1);
const leave = () => !dirty || confirm("You have unsaved changes. Leave without saving?");
window.addEventListener("beforeunload", (e) => { if (dirty) e.preventDefault(); });

// ---- 3D scenes are drawn by a worker, which also draws the pictures in the Scenes tab
const artist = new Worker("/web/three/worker.js", { type: "module" }), asked = new Map();
let askId = 0;
artist.onmessage = ({ data }) => { asked.get(data.id)?.(data); asked.delete(data.id); };
const sketch = (scene, t = 3) => new Promise((done, fail) => { asked.set(++askId, (d) => (d.blob ? done(URL.createObjectURL(d.blob)) : fail(new Error("This computer can't draw 3D scenes. Choose 2D scenes instead.")))); artist.postMessage({ id: askId, scene, t }); });

// ---- the stage: a scene drawn on the spot, behind the title of a page
const OUTSIDE = ["village", "forest", "sea", "castle", "mountains", "garden", "farm", "snow"];
const hash = (text) => [...text].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);
const hour = () => { const h = new Date().getHours(); return h < 6 || h > 20 ? "night" : h < 9 ? "dawn" : h < 17 ? "day" : "dusk"; };
const backdrop = (seed, time) => ({ start: 0, place: OUTSIDE[seed % OUTSIDE.length], time, weather: "clear", people: 0, seed: seed & 0xffffff, shot: 0, aim: "place", lens: "normal", tone: "storybook" });
const opening = (b) => (b.opening ? { ...b.opening, beats: undefined, shot: 0, aim: "place", lens: "normal" } : backdrop(hash(b.id), ["dusk", "night", "dawn"][hash(b.id) % 3]));
function stage(scene, words, kind = "") {
  const img = el("img", { alt: "" }), box = el("div", { class: "stage " + kind }, img, el("div", { class: "stage-words" }, words));
  const show = (url) => { const old = img.src; img.src = url; img.classList.add("on"); if (old.startsWith("blob:")) URL.revokeObjectURL(old); };
  (async () => {                                              // it moves only where drawing is quick, and rests while the studio works
    try {
      show(await sketch(scene)); const still = matchMedia("(prefers-reduced-motion: reduce)").matches, began = performance.now(); show(await sketch(scene, 3.05));
      if (still || performance.now() - began > 45) return;
      const from = performance.now();
      while (box.isConnected && performance.now() - from < 60000) { if (document.hidden || !$("work").hidden || box.getBoundingClientRect().bottom < 0) { await new Promise((r) => setTimeout(r, 500)); continue; } show(await sketch(scene, 3 + ((performance.now() - from) / 1000) % 60)); await new Promise((r) => setTimeout(r, 55)); }
    } catch {}                                                // no 3D here: the plain colour stays
  })();
  return box;
}

// ---- library
async function showHome() {
  if (settle) { await settle(); settle = null; } quiet(); from = null; const mine = ++visit; book = open = null; dirty = false; state = await api("/api/state"); if (mine !== visit) return;
  $("crumb").textContent = "";
  if (state.setup.asked && !state.books.length && !later) return showSetup(true);
  const input = el("input", { type: "file", accept: ".epub,.txt", onchange: () => send(input.files[0]) });
  const say = el("b", {}, "Choose a book, or drop it here"), drop = el("label", { class: "drop" }, el("span", {}, say),
    el("span", {}, el("span", {}, "EPUB or TXT. It stays on this computer."), el("span", {}, "Only use books you have the right to use.")), input);
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); send(e.dataTransfer.files[0]); });
  const send = guard(async (f) => {
    if (!f) return;
    say.textContent = "Reading " + f.name;
    const form = new FormData(); form.append("file", f);
    try { await showBook((await api("/api/books", "POST", form)).id); }
    catch (e) { say.textContent = "Choose a book, or drop it here"; input.value = ""; throw e; }
  });
  const cover = (b) => { const pic = el("img", { alt: "", loading: "lazy" }); if (b.cover) { pic.src = `/files/${b.id}/${b.cover}.png`; return el("span", { class: "cover" }, pic); }
    sketch(opening(b)).then((url) => (pic.src = url), () => pic.remove()); return el("span", { class: "cover" }, pic, el("b", { "aria-hidden": "true" }, b.title)); };
  const space = await storagePanel(); if (mine !== visit) return;
  main.replaceChildren(stage({ ...backdrop(new Date().getDate(), hour()) }, el("h1", {}, "Turn a book into a film")), drop,
    el("h2", { hidden: !state.books.length }, "Your books"),
    el("div", { class: "books" }, state.books.map((b) => el("button", { class: "book", type: "button", onclick: guard(() => showBook(b.id)) }, cover(b),
      el("strong", {}, b.title), el("span", { class: "soft" }, [b.author, `${b.chapters} ${b.chapters === 1 ? "chapter" : "chapters"}`].filter(Boolean).join(", "))))),  levelPanel(), space);
  window.scrollTo(0, 0);
}
const FIT = { good: "Good", slow: "Slow", no: "Not here" };
function levelPanel() {                                        // what this computer can do, found out by the studio itself
  const pc = state.computer, l = pc.level;
  return el("section", { class: "panel level" }, el("div", {}, el("h2", {}, l.title), el("p", { class: "soft" }, `${pc.memory} GB of memory, ${pc.cores} processor cores, ${l.card ? l.card + (l.room ? ` with ${l.room} GB` : "") : "no NVIDIA graphics card"}. The studio suggests settings that suit it.`)),
    el("ul", {}, l.can.map((c) => el("li", { class: c.fit }, el("b", {}, c.what), el("span", { class: "fit" }, FIT[c.fit]), el("span", { class: "soft" }, c.why)))));
}
async function storagePanel() {
  const s = await api("/api/storage");
  if (!s.voice && !s.books && !s.ai) return setupPanel();
  return el("section", { class: "panel" }, el("h2", {}, "Space used"), el("p", { class: "soft" }, `Books, audio and video: ${megabytes(s.books)}. Voices: ${megabytes(s.voice)}. Scene AI: ${megabytes(s.ai)}.`),
    s.voice ? el("button", { type: "button", onclick: guard(async () => {
      if (!confirm("Delete the downloaded voices? Your books, audio and video stay. Voices download again the next time you use them.")) return;
      await api("/api/voice", "DELETE"); await showHome();
    }) }, "Delete the voices") : null, " ",
    s.ai ? el("button", { type: "button", onclick: guard(async () => {
      if (!confirm(`Delete the scene AI and free ${megabytes(s.ai)}? Scenes it already chose stay. It downloads again the next time you use it.`)) return;
      await api("/api/ai", "DELETE"); await showHome();
    }) }, "Delete the scene AI") : null, " ", el("button", { type: "button", onclick: guard(() => showSetup()) }, "Voices and AI"));
}
const setupPanel = () => el("section", { class: "panel" }, el("h2", {}, "Voices and AI"), el("p", { class: "soft" }, "Use AI models you already have, or choose where the studio keeps its files."),
  el("button", { type: "button", onclick: guard(() => showSetup()) }, "Open"));

// ---- voices and AI: use what is already on this computer, or download the studio's own
let visit = 0;                                                // counts page changes, so a slow page never replaces a newer one
let later = false, from = null;                               // from: the step of a book this screen was opened from
const goBack = async () => {
  const was = from; from = null; if (!was) return showHome();
  await showBook(was.id, was.step, was);
};
async function showSetup(now = false) {
  if (book) from = { id: book.id, step, chosen, want };
  quiet(); const mine = ++visit;
  if (settle) { await settle(); settle = null; } quiet(); book = open = null; dirty = false; state = await api("/api/state"); await api("/api/storage"); if (mine !== visit) return;
  $("crumb").textContent = "Voices and AI";
  const s = state.setup, own = state.planners.filter((p) => p.id !== "own"), fits = own.find((p) => p.id === (s.best ?? "")) ?? own.find((p) => p.ready) ?? own.find((p) => p.id === state.best) ?? own.at(-1);
  const results = el("div"), folder = el("input", { type: "text", placeholder: "Folder address", "aria-label": "Folder to look in", class: "grow" });
  const browse = (input) => s.browse ? el("button", { type: "button", onclick: guard(async () => { const got = (await api("/api/setup/pick", "POST")).folder; if (got) input.value = got; }) }, "Browse") : null;
  let found = null;
  const pick = { reader: -1, kokoro: -1, own: -1, planner: s.words ? "words" : "auto" };
  const look = async (where = "") => {
    results.replaceChildren(el("p", { class: "soft", role: "status" }, "Looking for AI models. This can take half a minute."));
    try { found = await api("/api/setup/look", "POST", { folder: where }); } catch (e) { found = null; draw(); throw e; }
    pick.reader = found.readers.findIndex((r) => !r.why); pick.kokoro = found.kokoro.length ? 0 : -1; pick.own = found.own.findIndex((o) => o.model);
    draw();
  };
  const choice = (group, label, note, on, set, off = false) => el("label", { class: "choice" + (off ? " off" : "") }, el("input", { type: "radio", name: group, checked: on, disabled: off, onchange: () => { set(); draw(); } }),
    el("span", {}, el("b", {}, label), note ? el("span", { class: "soft" }, note) : null));
  const download = () => {
    let n = 0;
    if (pick.planner !== "words" && pick.reader < 0 && !(keep() && s.reader)) { const m = own.find((p) => p.id === pick.planner) ?? fits; if (m && !m.ready) n += m.size; }
    if (!s.voice && pick.kokoro < 0 && pick.own < 0 && !(keep() && s.own)) n += s.voice_size;
    return n;
  };
  const keep = () => !found;
  const save = (get) => guard(async () => {
    await api("/api/setup/save", "POST", { ...pick, keep: keep(), download: get }); later = false;
    if (found && from?.step === "make") { const b = await api("/api/books/" + from.id); await api(`/api/books/${b.id}/settings`, "PUT", { voice: b.voice, speed: b.speed, look: b.look, tone: b.tone, planner: pick.reader >= 0 ? "own" : pick.planner }); }
    const here = visit; await poll(); if (here !== visit) return;                  // they already went somewhere else
    if (get) await showSetup(); else { if (from) toast("Saved."); await goBack(); }
  });
  const using = [s.reader && `Scene AI: ${s.reader}${s.tested ? " (tested)" : ""}`, s.own && "Voice: your own Qwen3-TTS", s.kokoro && !s.own && "Voice: the Kokoro you already had"].filter(Boolean);
  const draw = () => {
    const rows = [];
    if (found) {
      const good = found.readers.filter((r) => !r.why), bad = found.readers.filter((r) => r.why);
      rows.push(el("h2", {}, "The AI that reads the story and directs the shots"),
        ...good.map((r) => { const i = found.readers.indexOf(r); return choice("reader", r.name, `${r.app}, ${megabytes(r.size)}, ${r.same ? "the same model the studio uses" : "not tested with the studio yet"}`, pick.reader === i, () => { pick.reader = i; pick.planner = "auto"; }); }),
        ...own.map((p) => choice("reader", `${p.ready ? "Use" : "Download"} ${p.name}`, p.ready ? "Already downloaded by the studio" : `${megabytes(p.size)}${p.id === fits?.id ? ", suggested for this computer" : ""}`, pick.reader < 0 && (pick.planner === p.id || pick.planner === "auto" && p.id === fits?.id), () => { pick.reader = -1; pick.planner = p.id; })),
        choice("reader", "No AI, match words instead", "Nothing to download, but the scenes fit much less well", pick.reader < 0 && pick.planner === "words", () => { pick.reader = -1; pick.planner = "words"; }),
        ...bad.length ? [el("details", {}, el("summary", {}, `${bad.length} more ${bad.length === 1 ? "model" : "models"} that won't work here`), bad.map((r) => el("p", { class: "soft" }, `${r.name} (${r.app}, ${megabytes(r.size)}) ${r.why}.`)))] : [],
        el("h2", {}, "The voice"),
        ...found.own.map((o, i) => choice("voice", "Your own Qwen3-TTS", o.model ? `Cloned voices: ${o.names.join(", ")}. Runs from ${o.python}` : "The voice model isn't fully downloaded, so it can't be used yet", pick.own === i, () => { pick.own = i; }, !o.model)),
        ...found.kokoro.map((k, i) => choice("voice", "Kokoro, already on this computer", k.model, pick.own < 0 && pick.kokoro === i, () => { pick.own = -1; pick.kokoro = i; })),
        choice("voice", s.voice ? "Kokoro, already downloaded by the studio" : "Download Kokoro", s.voice ? "" : megabytes(s.voice_size), pick.own < 0 && pick.kokoro < 0, () => { pick.own = pick.kokoro = -1; }),
        ...found.other.map((o) => el("p", { class: "soft" }, `You also have ${o.name}. ${o.why}`)),
        found.late ? el("p", { class: "soft" }, "The search stopped early because there were many files. If something is missing, look in its folder below.") : "");
    }
    else rows.push(el("h2", {}, using.length ? "Or change nothing" : "Or let the studio get what it needs"), el("p", {}, using.length ? "" : `${s.words ? "Word matching" : fits?.name ?? "Word matching"} to read the story, and the Kokoro voice.`));
    if (found && !found.readers.length && !found.kokoro.length && !found.own.length) rows.unshift(el("p", { class: "state old", style: "white-space:normal" }, "Nothing the studio can use was found. If you know where your models are, look in that folder above."));
    const n = download(), big = n > s.free * 0.9;
    rows.push(el("p", { class: big ? "state old" : "soft" }, n ? `To download: ${megabytes(n)}. Free space: ${megabytes(s.free)}.${big ? " That may not fit." : ""}` : "Nothing big to download."),
      el("div", { class: "row" }, el("button", { type: "button", class: "go", onclick: save(n > 0) }, n ? "Save and download now" : "Save"), n ? el("button", { type: "button", onclick: save(false) }, "Save, download when needed") : null,
        s.done || from ? null : el("button", { type: "button", onclick: guard(async () => { later = true; await showHome(); }) }, "Decide later")));
    results.replaceChildren(...rows);
  };
  const place = el("input", { type: "text", value: s.folder, "aria-label": "Folder for the studio's files", class: "grow", disabled: !s.empty });
  main.replaceChildren(el("h1", { class: "plain-top" }, "Voices and AI"), el("p", { class: "soft" }, "The studio needs a voice, and works best with a small AI that reads the story. Everything runs on this computer."),
    s.away ? el("p", { class: "state old" }, `Your files are in ${s.away}, which can't be reached. Plug that drive in and open the studio again.`) : "",
    board((j) => ["setup", "test"].includes(j.what), { onEnd: (all) => { if (mine !== visit) return; if (!all.some((j) => j.state === "failed")) toast(all.at(-1)?.text ?? "Ready."); showSetup(); } }),
    el("section", { class: "panel" }, el("h2", {}, "Already have AI models?"),
      using.length ? el("p", {}, "In use now. " + using.join(". ") + ".") : "",
      el("p", { class: "soft" }, "The studio can look where Ollama, LM Studio, Jan, GPT4All, Hugging Face, ComfyUI and Qwen3-TTS keep theirs, and use them where they are. It reads file names and model descriptions, copies nothing and sends nothing."),
      el("div", { class: "row" }, el("button", { type: "button", class: "go", onclick: guard(() => look()) }, "Look on this computer"),
        s.reader ? el("button", { type: "button", onclick: guard(async () => { await api("/api/setup/test", "POST"); poll(); }) }, "Test your AI model") : null),
      el("details", {}, el("summary", {}, "Look in one folder instead"), el("div", { class: "row" }, folder, browse(folder), el("button", { type: "button", onclick: guard(() => look(folder.value)) }, "Look there")))),
    el("section", { class: "panel" }, el("h2", {}, "Where books, videos and downloads are kept"),
      el("p", { class: "soft" }, s.empty ? `${megabytes(s.free)} free. Choose a folder on another drive if this one is nearly full. The studio makes a HogStudio folder inside it.` : `${megabytes(s.free)} free. This can only be changed before the first book is added.`),
      el("div", { class: "row" }, place, s.empty ? browse(place) : null, s.empty ? el("button", { type: "button", onclick: guard(async () => { await api("/api/setup/place", "POST", { folder: place.value }); toast("The studio will keep its files there."); await showSetup(); }) }, "Use this folder") : null)),
    el("section", { class: "panel" }, results),
    el("div", { class: "onward" }, el("button", { type: "button", onclick: guard(goBack) }, from ? `Back to ${cap(from.step)}` : "Back to the start page")));
  window.scrollTo(0, 0);
  if (now) await look(); else draw();
}

$("home").onclick = guard(async () => { if (leave()) await showHome(); });
$("stop").onclick = guard(async () => { await api("/api/stop", "POST"); poll(); });
window.addEventListener("DOMContentLoaded", () => { guard(showHome)(); poll(); });
