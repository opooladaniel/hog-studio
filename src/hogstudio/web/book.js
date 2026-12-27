"use strict";
// One book, in the order it is made: chapters, voice, look, make, watch.
const STEPS = [["chapters", "Chapters"], ["voice", "Voice"], ["look", "Look"], ["make", "Make"], ["watch", "Watch"]];
let step = "chapters", watching = null, want = "video";
const refresh = guard(async () => { if (book) { const id = book.id, got = await api("/api/books/" + id); if (book?.id === id) { book = got; marks(); drawTable(); } } });
const madeRows = () => book.rows.filter((r) => r.audio !== "none");
const change = async (more) => { await api(`/api/books/${book.id}/settings`, "PUT", { voice: book.voice, speed: book.speed, look: book.look, tone: book.tone, planner: book.planner, ...more }); await refresh(); };
const voiceNow = () => state.voices.find((v) => v.id === book.voice) ?? state.voices[0];

async function showBook(id, at, was) {
  const mine = ++visit; open = null; dirty = false; watching = null; const now = await api("/api/state"), got = await api("/api/books/" + id);
  if (mine !== visit) return; state = now; book = got;
  chosen = new Set(book.rows.filter((r) => r.keep && r.video !== "ready").slice(0, 1).map((r) => r.n));
  if (was) { chosen = was.chosen; want = was.want; }
  $("crumb").textContent = book.title;
  step = at ?? (jobs.some((j) => j.book === id && live(j)) ? "make" : madeRows().length ? "watch" : "chapters");
  main.replaceChildren(stage(opening(book), el("div", {}, el("h1", {}, book.title), book.author ? el("p", {}, book.author) : ""), "book-stage"), el("nav", { class: "path", "aria-label": "Steps" }), el("div", { id: "step" }));
  await go(step, false); window.scrollTo(0, 0);
}
function marks() {
  const nav = main.querySelector(".path"); if (!nav || !book) return;
  const note = { chapters: chosen.size ? `${chosen.size} ticked` : "None ticked", voice: voiceNow()?.short ?? "", look: book.look === "2d" ? "Simple" : `${{ "3d": "3D", "2d": "Simple 2D", art: "Detailed 2D" }[book.style.people?.as ?? "3d"]} people, ${(book.style.back?.as ?? "3d").toUpperCase()} sets`, make: jobs.some((j) => j.book === book.id && live(j)) ? "Working" : "", watch: madeRows().length ? `${madeRows().length} made` : "Nothing yet" };
  nav.replaceChildren(...STEPS.map(([k, name], i) => el("button", { type: "button", "aria-current": k === step ? "step" : null, onclick: guard(() => go(k)) }, el("b", {}, el("i", {}, i + 1), name), el("span", {}, note[k]))));
}
let settle = null;                                            // finishes saving the look before the page changes
async function go(to, scroll = true) {
  if (settle) { await settle(); settle = null; }
  if (!leave()) return; dirty = false; open = null; quiet(); step = to; marks();
  const box = $("step"); box.replaceChildren();
  await { chapters: chaptersStep, voice: voiceStep, look: lookStep, make: makeStep, watch: watchStep }[to](box);
  if (scroll) main.querySelector(".path").scrollIntoView({ block: "start" });
}
const onward = (to, label, also) => el("div", { class: "onward" }, also, el("button", { type: "button", class: "go", onclick: guard(() => go(to)) }, label));

// ---- 1. chapters
function chaptersStep(box) {
  box.append(el("section", { class: "panel", id: "chapters" }), el("section", { class: "panel", id: "detail", hidden: true }), el("details", { class: "panel" }, el("summary", {}, "How to say names and unusual words"), wordsPanel()), onward("voice", "Next: choose a voice", el("button", { type: "button", onclick: guard(removeBook) }, "Delete this book")));
  drawTable();
}
async function removeBook() {
  if (!confirm(`Delete "${book.title}" from Hog Studio, with all its audio and video? This can't be undone. Your original book file is not touched.`)) return;
  await api("/api/books/" + book.id, "DELETE"); await showHome();
}
function drawTable() {
  const box = $("chapters"); if (!box) return;
  const words = { none: "–", ready: "Ready", old: "Out of date" }, story = book.rows.filter((r) => r.keep);
  const all = el("input", { type: "checkbox", "aria-label": "Tick every story chapter", checked: story.length && story.every((r) => chosen.has(r.n)), onchange: (e) => { chosen = new Set(e.target.checked ? story.map((r) => r.n) : []); drawTable(); marks(); } });
  const at = box.querySelector(".scroll")?.scrollTop ?? 0;
  box.replaceChildren(el("h2", {}, "Which chapters?"), el("p", { class: "soft" }, "Start with one short chapter to see how it turns out. Choose a title to read or change its text."), el("div", { class: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, el("th", {}, all), el("th", {}, "Title"), el("th", { class: "num hide-small" }, "Words"), el("th", { class: "num hide-small" }, "Length"), el("th", {}, "Audio"), el("th", {}, "Video"))),
    el("tbody", {}, book.rows.map((r) => el("tr", { class: (r.keep ? "" : "off ") + (open === r.n ? "open" : "") },
      el("td", {}, el("input", { type: "checkbox", checked: chosen.has(r.n), "aria-label": "Make " + r.title, onchange: (e) => { e.target.checked ? chosen.add(r.n) : chosen.delete(r.n); drawTable(); marks(); } })),
      el("td", {}, el("button", { type: "button", class: "link", onclick: guard(() => showText(r.n)) }, r.title), r.keep ? null : el("span", { class: "soft" }, " (looks like front matter)")),
      el("td", { class: "num hide-small" }, r.words.toLocaleString()), el("td", { class: "num hide-small" }, r.seconds ? clock(r.seconds) : around(r.words / 2.6 / book.speed)),
      ["audio", "video"].map((kind) => el("td", {}, el("span", { class: "state " + r[kind] }, words[r[kind]])))))))));
  box.querySelector(".scroll").scrollTop = at;
}
async function showText(n) {
  if (!leave()) return;
  const c = await api(`/api/books/${book.id}/chapters/${n}`), box = $("detail"); dirty = false; open = n; drawTable();
  const title = el("input", { type: "text", value: c.title, oninput: () => { dirty = true; save.disabled = false; } });
  const text = el("textarea", { value: c.text, spellcheck: true, "aria-label": "Chapter text", oninput: () => { dirty = true; save.disabled = false; } });
  const save = el("button", { type: "button", class: "go", disabled: true, onclick: guard(async () => { await api(`/api/books/${book.id}/chapters/${n}`, "PATCH", { title: title.value, text: text.value }); dirty = false; await refresh(); await showText(n); toast("Saved. Only the lines you changed will be read again."); }) }, "Save text");
  box.hidden = false;
  box.replaceChildren(el("div", { class: "row" }, el("label", { class: "grow" }, "Title", title), save), el("p", { class: "soft" }, "A line with *** is a scene break."), text,
    c.removed.length ? el("details", {}, el("summary", {}, `${c.removed.length} author's ${c.removed.length === 1 ? "note" : "notes"} taken out`), c.removed.map((r) => el("p", { class: "soft" }, r))) : "");
  box.scrollIntoView({ block: "start" });
}

// ---- 2. voice
let player = null, playingBtn = null;
function quiet() { player?.pause(); player = null; if (playingBtn) { playingBtn.classList.remove("on"); playingBtn.querySelector("span").textContent = "Play"; playingBtn = null; } }
async function hear(btn, url, rate = 1) {
  const again = playingBtn === btn; quiet(); if (again) return;
  playingBtn = btn; btn.classList.add("on"); btn.querySelector("span").textContent = "Stop";
  const a = player = new Audio(url); a.playbackRate = rate; a.onended = () => { if (player === a) quiet(); };
  try { await a.play(); } catch (e) { if (player === a) { quiet(); if (e.name !== "AbortError") throw new Error("The sample could not be played."); } }
}
const ownReady = () => ({ kokoro: state.setup.voice, speech: state.setup.qwen, qwen: true })[book.voice.split(":")[0]];
function voiceStep(box) {
  const groups = new Map(); for (const v of state.voices) groups.set(v.group, [...(groups.get(v.group) ?? []), v]);
  const grid = el("div");
  const speed = el("select", { onchange: guard(async () => { await change({ speed: +speed.value }); }) }, [0.8, 0.9, 1, 1.1, 1.2, 1.35, 1.5].map((s) => el("option", { value: s, selected: s === book.speed }, s === 1 ? "Normal" : s + "x")));
  const card = (v) => { const on = v.id === book.voice;
    const play = v.sample ? el("button", { type: "button", class: "play", "aria-label": `Play ${v.short}`, onclick: guard(() => hear(play, v.sample, book.speed)) }, el("span", {}, "Play")) : null;
    return el("div", { class: "voice" + (on ? " on" : "") }, el("label", {}, el("input", { type: "radio", name: "voice", checked: on, onchange: guard(async () => { await change({ voice: v.id }); own.hidden = !ownReady(); draw(); grid.querySelector("input:checked")?.focus(); }) }), el("span", {}, el("b", {}, v.short), el("span", { class: "soft" }, cap(v.kind) + (v.id === "kokoro:af_heart" ? ", suggested" : "")))), play); };
  const english = ["Your own voices", "American", "British", "Qwen"], other = [...groups.keys()].filter((g) => !english.includes(g)), away = other.includes(voiceNow()?.group);
  let showOther = away;
  const pc = state.computer, HEAD = { American: "Kokoro, American", British: "Kokoro, British", Qwen: "Qwen" }, NOTE = { American: "Quick on any computer.",
    Qwen: `${state.setup.qwen ? "Downloaded." : `${megabytes(state.setup.qwen_size)} to download, once.`} ${pc.graphics ? "Uses your graphics chip when it can." : "Much slower than Kokoro without a graphics card. A chapter can take several times its own length to read."} Ryan and Aiden are the English speakers.` };
  const part = (g) => [el("h3", {}, HEAD[g] ?? g), NOTE[g] ? el("p", { class: "soft" }, NOTE[g]) : "", el("div", { class: "voices" }, groups.get(g).map(card))];
  const draw = () => { const keep = window.scrollY; grid.replaceChildren(...english.filter((g) => groups.has(g)).flatMap(part), el("details", { open: showOther, ontoggle: (e) => (showOther = e.target.open) }, el("summary", {}, "Voices for books in other languages"), el("p", { class: "soft" }, "Each one reads books written in its own language."), other.flatMap(part))); window.scrollTo(0, keep); };
  const own = el("button", { type: "button", class: "play", onclick: guard(async () => {
    if (playingBtn === own) return quiet();
    own.disabled = true; own.querySelector("span").textContent = "Reading it now";
    try { const c = await api(`/api/books/${book.id}/chapters/${[...chosen][0] ?? 1}`), line = c.text.split("\n").find((x) => x.length > 60) ?? c.text; const url = URL.createObjectURL(await api("/api/try", "POST", { voice: book.voice, speed: book.speed, text: line.slice(0, 220).replace(/\s\S*$/, "") })); own.disabled = false; await hear(own, url); }
    finally { own.disabled = false; if (playingBtn !== own) own.querySelector("span").textContent = "Hear the start of your book"; }
  }) }, el("span", {}, "Hear the start of your book"));
  own.hidden = !ownReady(); draw();
  box.append(el("section", { class: "panel" }, el("h2", {}, "Who reads it?"), el("p", { class: "soft" }, "Play a few and choose one. The samples are already here, so nothing downloads yet."),
    el("div", { class: "row" }, el("label", {}, "Reading speed", speed), own), grid,
    state.setup.own ? "" : el("p", { class: "soft" }, "Already have your own Qwen3-TTS voices? ", el("button", { type: "button", class: "link", onclick: guard(() => showSetup()) }, "Use voices and AI you already have"))),
    charactersPanel(), onward("look", "Next: choose the look", el("button", { type: "button", onclick: guard(() => go("chapters")) }, "Back")));
}

let everybody = false;                                        // show every name, or only the main ones
function charactersPanel() {                                  // the narrator reads everything, or people have voices of their own
  const box = el("section", { class: "panel", id: "characters" }), s = book.speakers, near = state.voices.filter((v) => ["Your own voices", "American", "British", "Qwen"].includes(v.group));
  const redraw = async () => { await refresh(); box.replaceWith(charactersPanel()); };
  const save = guard(async (voices, on = true) => { await api(`/api/books/${book.id}/speakers`, "PUT", { on, voices }); await redraw(); });
  box.append(el("h2", {}, "Do the characters get their own voices?"));
  if (!s.can) { box.append(el("p", { class: "soft" }, "This works for English books only. The voice you chose above reads another language, so it reads everything.")); return box; }
  const pick = (on, name, note) => el("label", { class: "choice" }, el("input", { type: "radio", name: "acted", checked: s.on === on, onchange: () => save({}, on) }), el("span", {}, el("b", {}, name), el("span", { class: "soft" }, note)));
  const get = state.setup.people_size;
  box.append(pick(false, "One voice reads everything", "The quickest, and nothing more to download."), pick(true, "Characters speak in their own voices", `A small AI made for this finds who says each line. About one line in ten goes to the wrong person, and you can put those right after listening. ${get ? `${megabytes(get)} to download, once. It is then made smaller and takes 325 MB.` : "Already downloaded."}`));
  if (!s.on) return box;
  const row = (key, name, note, now) => { const v = state.voices.find((x) => x.id === now);
    const play = v?.sample ? el("button", { type: "button", class: "play", "aria-label": `Play ${v.short}, the voice of ${name}`, onclick: guard(() => hear(play, v.sample, book.speed)) }, el("span", {}, "Play")) : null;
    return el("li", {}, el("div", {}, el("b", {}, name), el("span", { class: "soft" }, note)), el("select", { "aria-label": `Voice of ${name}`, onchange: (e) => { quiet(); save({ [key]: e.target.value }); } }, el("option", { value: "", selected: !v }, "The narrator's voice"), near.map((x) => el("option", { value: x.id, selected: x.id === now }, x.name))), play); };
  const shown = everybody ? s.people : s.people.slice(0, 8);
  box.append(s.people.length ? el("p", { class: "soft" }, "The people the book names most come first. Lines the AI isn't sure about are read by the narrator.") : el("p", { class: "soft" }, "No names were found in this book, so only men and women without a name get a voice."),
    el("ul", { class: "people" }, shown.map((p) => row(p.name, p.name, p.sex ? cap(p.sex) : "Man or woman? Choose a voice yourself", p.voice)), row("man", "Other men", "Everyone without a name", s.others.man), row("woman", "Other women", "Everyone without a name", s.others.woman)),
    s.people.length > shown.length ? el("button", { type: "button", class: "link", onclick: () => { everybody = true; box.replaceWith(charactersPanel()); } }, `Show ${s.people.length - shown.length} more`) : "");
  return box;
}

// ---- 4. make
function planners() {                                          // the scene AI, with an honest word about this computer
  const now = book.planner === "auto" ? book.planner_now : book.planner;
  const row = (id, name, note, kind, off = false) => el("label", { class: "choice" + (off ? " off" : "") }, el("input", { type: "radio", name: "planner", checked: id === now, disabled: off, onchange: guard(async () => { await change({ planner: id }); $("make-plan")?.replaceWith(makePlan()); }) }), el("span", {}, el("b", {}, name, id === state.best ? el("em", {}, "Suggested for this computer") : null), el("span", { class: "soft" }, note)));
  return [...state.planners.map((p) => row(p.id, p.id === "own" ? `Your own AI, ${p.name}` : `${p.name}, ${p.id === "good" ? "best scenes" : "lighter"}`, `${p.why}. ${p.ready ? "Already downloaded." : `${megabytes(p.size)} to download, once.`}`.replace("..", "."), p.fit, p.fit === "no")), row("words", "No AI, match words instead", "Nothing to download and very quick. The scenes fit the story much less well.", "good")];
}
function makePlan() {
  const rows = [...chosen].sort((a, b) => a - b).map((n) => book.rows[n - 1]), now = book.planner === "auto" ? book.planner_now : book.planner, ai = state.planners.find((p) => p.id === now), engine = book.voice.split(":")[0], acted = book.speakers.on && book.speakers.can;
  const get = (engine === "kokoro" && !state.setup.voice ? state.setup.voice_size : engine === "speech" && !state.setup.qwen ? state.setup.qwen_size : 0) + (acted ? state.setup.people_size + (engine !== "kokoro" && !state.setup.voice ? state.setup.voice_size : 0) : 0) + (want === "video" && ai && !ai.ready ? ai.size : 0), pace = state.pace;
  const long = rows.reduce((t, r) => t + (r.seconds || r.words / 2.6 / book.speed), 0), parts = ["read:" + book.voice.split(":")[0], ...(want === "video" ? [...(now === "words" ? [] : ["plan:" + now]), "draw:" + book.look] : [])];
  const known = parts.every((k) => pace[k]), time = known ? parts.reduce((t, k) => t + pace[k] * long, 0) : 0;
  const line = (k, v) => [el("dt", {}, k), el("dd", {}, v)];
  return el("div", { id: "make-plan" }, el("dl", { class: "plan" }, line("Chapters", rows.length ? `${rows.slice(0, 3).map((r) => r.title).join(", ")}${rows.length > 3 ? ` and ${rows.length - 3} more` : ""}, ${around(long)} to watch` : "None ticked yet"), line("Voice", (voiceNow()?.name ?? "") + (acted ? ", and the characters' own voices" : "")), want === "video" ? line("Look", main.querySelector(".path button:nth-child(3) span")?.textContent ?? "") : [],
    line("To download first", get ? `${megabytes(get)}, once. ${megabytes(state.setup.free)} is free here.` : "Nothing"), line("Time to make", known ? cap(around(time)) : "The first chapter shows how fast this computer is. You'll see the time left while it works."), line("Saved in", el("code", {}, book.folder))),
    get > state.setup.free * 0.95 ? el("p", { class: "state old", style: "white-space:normal" }, "There isn't enough free space for the download.") : null,
    el("button", { type: "button", class: "go big", disabled: !rows.length, onclick: guard(async (e) => { e.target.disabled = true; try { await api(`/api/books/${book.id}/make`, "POST", { chapters: rows.map((r) => r.n), what: want }); await poll(); await go("make"); } finally { e.target.disabled = false; } }) }, want === "video" ? "Make the video" : "Make the audio"));
}
function makeStep(box) {
  const mine = (j) => j.book === book?.id || j.what === "setup" && live(j), busy = jobs.some((j) => j.book === book.id && live(j));
  const ended = guard(async (all) => {                        // over: show the result, or what went wrong
    if (step !== "make" || !book) return; await refresh(); const last = all.findLast((j) => j.book === book?.id && j.state === "done");
    if (all.some((j) => j.state === "failed" || j.state === "stopped") || !last) return go("make", false);
    watching = last.chapter; tab = last.what === "video" ? "video" : "listen"; await go("watch");
  });
  box.append(board(mine, { onEnd: ended }));
  if (busy) return;
  const which = (v, name, note) => el("label", { class: "choice" }, el("input", { type: "radio", name: "want", checked: want === v, onchange: () => { want = v; ai.hidden = v !== "video"; $("make-plan").replaceWith(makePlan()); } }), el("span", {}, el("b", {}, name), el("span", { class: "soft" }, note)));
  const pc = state.computer, ai = el("div", { hidden: want !== "video" }, el("h2", {}, "Who chooses the scenes?"), el("p", { class: "soft" }, `A small AI reads the story and picks the places, people and camera shots. It runs on this computer: ${pc.memory} GB of memory, ${pc.graphics || "no NVIDIA graphics card"}. Your book is never sent anywhere.`), planners(),
    el("p", {}, el("button", { type: "button", class: "link", onclick: guard(() => showSetup()) }, "Use an AI model I already have")));
  box.append(el("section", { class: "panel make" }, el("div", {}, el("h2", {}, "What do you want?"), which("video", "Audio and video", "An MP4 with captions, a thumbnail, an MP3 and subtitles"), which("audio", "Audio only", "An MP3 and subtitles"), ai), el("div", { class: "summary" }, el("h2", {}, "Ready to make"), makePlan())), el("div", { class: "onward" }, el("button", { type: "button", onclick: guard(() => go("look")) }, "Back")));
}

// ---- 5. watch
function speakersTab(n) {                                     // every line of talk, with a way to give it to somebody else
  const box = el("div", {}, el("p", { class: "soft" }, "Loading"));
  guard(async () => {
    const got = await api(`/api/books/${book.id}/chapters/${n}/talk`), s = book.speakers;
    if (!got.found) return box.replaceChildren(el("p", {}, "Nobody has looked at this chapter's speakers yet. It happens when you make it again."));
    if (!got.talk.length) return box.replaceChildren(el("p", {}, "Nobody speaks in this chapter."));
    const count = {}; for (const t of got.talk) count[t.who] = (count[t.who] ?? 0) + 1;
    const here = s.people.filter((p) => count[p.name]).sort((a, b) => count[b.name] - count[a.name]), rest = s.people.filter((p) => !count[p.name]);
    const again = el("button", { type: "button", class: "go", hidden: true, onclick: guard(async () => { await api(`/api/books/${book.id}/make`, "POST", { chapters: [n], what: book.rows[n - 1].video === "none" ? "audio" : "video" }); await poll(); await go("make"); }) }, "Make it again");
    const list = el("ol", { class: "talk" }, got.talk.map((t, i) => el("li", {}, el("p", {}, t.text), el("select", { "aria-label": "Who says this", onchange: guard(async (e) => { await api(`/api/books/${book.id}/chapters/${n}/talk`, "PUT", { line: i, who: e.target.value || null }); again.hidden = false; }) },
      el("option", { value: "", selected: !t.who || t.who === "narrator" }, "Narrator"), [...here, ...rest].map((p) => el("option", { value: p.name, selected: p.name === t.who }, p.name)), [["man", "A man without a name"], ["woman", "A woman without a name"]].map(([v, name]) => el("option", { value: v, selected: v === t.who }, name))))));
    box.replaceChildren(el("div", { class: "row" }, el("p", { class: "soft grow" }, "Change anyone who is wrong, then make the chapter again. Only the lines you changed are read again."), again), list);
  })();
  return [box];
}
async function watchStep(box) {
  const rows = madeRows();
  if (!rows.length) return box.append(el("section", { class: "panel" }, el("h2", {}, "Nothing made yet"), el("p", {}, "Your finished videos and audio play here."), el("button", { type: "button", class: "go", onclick: guard(() => go("make")) }, "Go to Make")));
  const n = rows.some((r) => r.n === watching) ? watching : (rows.findLast((r) => r.video !== "none") ?? rows.at(-1)).n, row = book.rows[n - 1]; watching = n; open = n;
  const c = await api(`/api/books/${book.id}/chapters/${n}`);
  const tabs = { ...(row.video === "none" ? {} : { video: "Video" }), listen: "Listen", ...(book.speakers.on && book.speakers.can ? { speakers: "Who says what" } : {}), scenes: "Scenes" }; if (!tabs[tab]) tab = Object.keys(tabs)[0];
  const body = el("div"), bar = el("div", { class: "tabs", role: "tablist" }, Object.entries(tabs).map(([k, name]) => el("button", { type: "button", role: "tab", "aria-selected": String(k === tab), onclick: () => { if (k === tab || !leave()) return; dirty = false; tab = k; for (const b of bar.children) b.setAttribute("aria-selected", String(b.textContent === name)); draw(); } }, name)));
  const draw = () => body.replaceChildren(...{ video: videoTab, listen: listenTab, speakers: speakersTab, scenes: scenesTab }[tab](n, c, row));
  const again = (what) => el("button", { type: "button", onclick: guard(async () => { if (!leave()) return; dirty = false; body.replaceChildren(); await api(`/api/books/${book.id}/make`, "POST", { chapters: [n], what }); await poll(); await go("make"); }) }, what === "video" ? row.video === "none" ? "Make a video of it" : "Make it again" : "Make it again");
  const old = row.audio === "old" || row.video === "old";
  box.append(el("section", { class: "panel" }, el("div", { class: "row head" }, el("h2", { class: "grow" }, row.title), rows.length > 1 ? el("label", {}, "Chapter", el("select", { onchange: (e) => { watching = +e.target.value; go("watch", false); } }, rows.map((r) => el("option", { value: r.n, selected: r.n === n }, r.title)))) : null),
    old ? el("div", { class: "trouble calm" }, el("p", {}, "You changed the text, voice or look after this was made."), again(row.video === "none" ? "audio" : "video")) : null, bar, body,
    el("div", { class: "where" }, el("p", {}, "Your files are in ", el("code", {}, book.folder)), el("div", { class: "row" }, el("button", { type: "button", class: "go", onclick: guard(() => api(`/api/books/${book.id}/show?n=${n}`, "POST")) }, "Open the folder"), row.video === "none" && !old ? again("video") : null, el("button", { type: "button", onclick: guard(() => { chosen = new Set(book.rows.filter((r) => r.keep && r.video !== "ready").slice(0, 1).map((r) => r.n)); return go("chapters"); }) }, "Make another chapter")))));
  draw();
}
const showChapter = () => go("watch", false);
function videoTab(n, c, row) {
  const v = Math.round(c.seconds) + "-" + (jobs.findLast((j) => j.book === book.id && j.chapter === n)?.id ?? 0), problem = el("p", { class: "soft", hidden: true }, "This window can't play the video. Open the folder and play it from there.");
  return [el("video", { controls: true, preload: "metadata", src: `/files/${book.id}/${n}.mp4?v=${v}`, poster: `/files/${book.id}/${n}.png?v=${v}`, onerror: () => (problem.hidden = false) }), problem];
}
function listenTab(n, c, row) {
  const audio = el("audio", { controls: true, src: `/files/${book.id}/${n}.mp3?v=${c.seconds}-${row.audio}` });
  const list = el("div", { class: "lines" }, c.lines.map((x) => el("button", { type: "button", class: x.check ? "check" : "",
    title: x.check ? "This line is much shorter or longer than expected. Listen for skipped or extra words." : "", onclick: () => { audio.currentTime = x.start; audio.play(); } }, x.text)));
  let now = null;
  audio.ontimeupdate = () => {
    const i = c.lines.findLastIndex((x) => audio.currentTime >= x.start);
    if (list.children[i] === now) return;
    now?.classList.remove("now"); now = list.children[i]; now?.classList.add("now");
    if (now && !audio.paused) list.scrollTop = now.offsetTop - list.offsetTop - 120;
  };
  return [audio,
    el("p", { class: "soft" }, "Choose a line to hear it. A gold mark means the line may have a mistake."), list].filter(Boolean);
}
function scenesTab(n, c, row) {
  if (row.audio === "old") return [el("p", { class: "soft" }, "The narration is out of date. Make the audio again, then plan the scenes.")];
  let plan = c.scenes.map((s) => ({ ...s }));
  const save = el("button", { type: "button", class: "go", disabled: true, onclick: guard(async () => {
    await api(`/api/books/${book.id}/chapters/${n}/scenes`, "PUT", { scenes: plan }); dirty = false; await refresh(); await showChapter(n, false); toast("Scenes saved. Make the video to see them.");
  }) }, "Save scenes");
  const changed = () => { dirty = true; save.disabled = false; };
  const grid = el("div", { class: "scenes" });
  const draw = () => grid.replaceChildren(...plan.map((s, i) => {
    const img = el("img", { alt: "" });
    const paint = guard(async () => {
      img.alt = `${s.place}, ${s.time}, ${s.weather}`;
      const old = img.src;
      img.src = book.look === "3d" ? await sketch({ ...(await dressed([s]))[0], tone: book.tone_now }) : "/api/scene.png?" + new URLSearchParams({ place: s.place, time: s.time, weather: s.weather, people: s.people, seed: s.seed });
      if (old.startsWith("blob:")) URL.revokeObjectURL(old);
    });
    if (book.look === "3d") new IntersectionObserver((seen, eye) => { if (seen.some((x) => x.isIntersecting)) { eye.disconnect(); paint(); } }, { rootMargin: "200px" }).observe(img); else paint();
    const pick = (key, options, label) => el("select", { "aria-label": label, onchange: (e) => { if (key === "show") s.show = e.target.value ? [e.target.value, ...(s.show ?? []).slice(1)] : []; else s[key] = key === "people" ? +e.target.value : e.target.value; paint(); changed(); } },
      options.map(([v, name]) => el("option", { value: v, selected: v === (key === "show" ? s.show?.[0] ?? "" : s[key]) }, name)));
    const names = (list) => list.map((x) => [x, cap(x.replaceAll("_", " "))]);
    const end = plan[i + 1]?.start ?? c.seconds;
    return el("div", { class: "scene" }, img, el("div", {}, el("p", {}, `${clock(s.start)} to ${clock(end)}`,
      el("button", { type: "button", class: "link", onclick: () => { s.seed = Math.floor(Math.random() * 0xffffff); paint(); changed(); } }, "New version")),
      pick("place", names(state.places), "Place"), pick("time", names(state.times), "Time of day"), pick("weather", names(state.weathers), "Weather"),
      pick("people", [[0, "Nobody"], [1, "1 person"], [2, "2 people"], [3, "3 people"]], "People"),
      book.look === "3d" ? pick("doing", [["", "Any action"], ...names(state.doing)], "Action") : "", book.look === "3d" ? pick("show", [["", "Nothing extra"], ...names(state.things)], "Creature or object") : "", book.look === "3d" ? pick("mood", [["", "Any mood"], ...names(state.moods)], "Mood") : "",
      s.where || s.cast?.length ? el("p", { class: "soft wide" }, [s.where, (s.cast ?? []).map((c) => c.name).filter(Boolean).join(", ")].filter(Boolean).join(": ")) : "",
      el("p", {}, end - s.start >= 6 ? el("button", { type: "button", class: "link", onclick: () => {
        const mid = c.lines.map((x) => x.start).filter((t) => t > s.start + 2 && t < end - 2).sort((a, b) => Math.abs(a - (s.start + end) / 2) - Math.abs(b - (s.start + end) / 2))[0] ?? (s.start + end) / 2;
        plan.splice(i + 1, 0, { ...s, start: +mid.toFixed(2), seed: Math.floor(Math.random() * 0xffffff) }); changed(); draw(); } }, "Split") : "",
        i ? el("button", { type: "button", class: "link", onclick: () => { plan.splice(i, 1); changed(); draw(); } }, "Join to the one before") : "")));
  }));
  draw();
  return [el("div", { class: "row" }, el("p", { class: "soft grow" }, { ai: "Chosen by the scene AI, which read the chapter. Change anything that's wrong.", you: "These are the scenes you saved.", words: book.planner === "words" ? "Picked by matching words in the chapter. Change anything that's wrong." : "These are quick guesses. The scene AI reads the chapter when you make the video." }[c.by]), save), grid];
}
function wordsPanel() {
  const rules = el("div");
  const line = (a = "", b = "") => {
    const r = el("div", { class: "rules" }, el("input", { type: "text", value: a, placeholder: "As written, e.g. Khârn", "aria-label": "Word as written" }),
      el("input", { type: "text", value: b, placeholder: "Say it like, e.g. Karn", "aria-label": "How to say it" }),
      el("button", { type: "button", "aria-label": "Remove this word", onclick: () => r.remove() }, "Remove"));
    return r;
  };
  rules.append(...book.rules.map(([a, b]) => line(a, b)), line());
  return el("div", {}, el("p", { class: "soft" }, "Captions keep the original spelling."), rules,
    el("div", { class: "row" }, el("button", { type: "button", onclick: () => rules.append(line()) }, "Add a word"),
      el("button", { type: "button", class: "go", onclick: guard(async () => {
        const list = [...rules.children].map((r) => [...r.querySelectorAll("input")].map((i) => i.value.trim())).filter(([a, b]) => a && b);
        await api(`/api/books/${book.id}/pronunciations`, "PUT", { rules: list }); await refresh(); toast("Pronunciations saved.");
      }) }, "Save pronunciations")));
}

