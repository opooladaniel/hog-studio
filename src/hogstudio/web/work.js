"use strict";
// Work in progress: what is being made, step by step, how far it is, and what to do when it goes wrong.
const DOING = { waiting: "Waiting", working: "Working", done: "Done", failed: "Failed", stopped: "Stopped" };
const lasting = (s) => (s < 50 ? "less than a minute" : s < 5400 ? `${Math.max(1, Math.round(s / 60))} min` : `${(s / 3600).toFixed(1)} hours`);
const around = (s) => (s < 50 ? "" : "about ") + lasting(s);
const live = (j) => j.state === "waiting" || j.state === "working";
const jobName = (j) => (j.what === "setup" ? "Getting the voice and AI" : j.what === "test" ? "Testing your AI model" : j.title);
let timer, jobs = [], lastJobs = "", boards = [], offline = 0;

function howFar(s) {                                          // one step in words
  if (s.state === "waiting") return "Waiting";
  if (s.state !== "working") return DOING[s.state];
  if (s.size) return [`${s.text}: ${megabytes(s.done)} of ${megabytes(s.size)}`, s.speed ? `${(s.speed / 1e6).toFixed(1)} MB a second` : "", s.left !== null ? `${around(s.left)} left` : ""].filter(Boolean).join(", ");
  return [s.text, s.left !== null ? `${around(s.left)} left` : s.spent > 5 ? `${clock(s.spent)} so far` : ""].filter(Boolean).join(", ");
}

// A board follows a group of jobs on the page. It changes the page in place, so nothing jumps or flickers.
function board(mine, { onEnd = () => {} } = {}) {
  const box = el("section", { class: "board" }); let drawn = "", rows = [], running = false, pic = null, asking = false;
  const update = () => {
    const all = jobs.filter(mine), now = all.find((j) => j.state === "working") ?? all.find((j) => j.state === "waiting"), bad = all.filter((j) => j.state === "failed" || j.state === "stopped");
    const key = JSON.stringify([now?.id, now?.state, now?.steps.length, all.map((j) => [j.id, j.state])]);
    if (key !== drawn) {
      drawn = key; rows = []; pic = null;
      const next = all.filter((j) => j.state === "waiting" && j !== now);
      box.hidden = !now && !bad.length;
      box.replaceChildren(...[now ? el("div", { class: "board-now" },
        el("div", { class: "board-words" }, el("h2", {}, jobName(now)), el("p", { class: "soft" }, now.what === "setup" ? "You can look around the studio meanwhile. Keep it open." : "Keep the studio open. You can use your computer for other things."),
          el("ol", { class: "steps" }, now.steps.length ? now.steps.map((s) => { const r = { li: el("li"), text: el("span", { class: "soft" }), bar: el("progress", { max: 1, "aria-label": s.name }) }; r.li.append(el("b", {}, s.name), r.text, r.bar); rows.push(r); return r.li; }) : el("li", { class: "waiting" }, el("b", {}, now.state === "waiting" ? "Waiting for other work to finish" : "Starting"))),
          next.length ? el("p", {}, `Next: ${next.slice(0, 3).map(jobName).join(", ")}${next.length > 3 ? ` and ${next.length - 3} more` : ""}.`) : null,
          el("button", { type: "button", onclick: guard(async () => { await api("/api/stop", "POST"); poll(); }) }, next.length ? "Stop everything" : "Stop")),
        now.what === "video" ? el("figure", {}, pic = el("img", { alt: "The picture being drawn now", hidden: true }), el("figcaption", { class: "soft" }, "The picture appears here when drawing starts.")) : null) : null,
        ...bad.map((j) => el("div", { class: "trouble" + (j.state === "failed" ? "" : " calm"), role: j.state === "failed" ? "alert" : null }, el("h2", {}, j.state === "failed" ? `${jobName(j)} could not be finished` : `${jobName(j)} was stopped`), el("p", {}, j.text),
          el("div", { class: "row" }, el("button", { type: "button", class: "go", onclick: guard(async () => { await api(`/api/jobs/${j.id}/again`, "POST"); await poll(); }) }, j.state === "failed" ? "Try again" : "Carry on"),
            j.detail ? el("button", { type: "button", onclick: guard(async () => { await navigator.clipboard.writeText(j.detail); toast("Details copied."); }) }, "Copy details") : null),
          j.detail ? el("details", {}, el("summary", {}, "Show the details"), el("pre", {}, j.detail)) : null))].filter(Boolean));
    }
    now?.steps.forEach((s, i) => { const r = rows[i]; if (!r) return; r.li.className = s.state; r.text.textContent = howFar(s); r.bar.hidden = s.state !== "working"; if (!s.part) r.bar.removeAttribute("value"); else r.bar.value = s.part; });
    if (pic && now.steps.some((s) => s.id === "draw" && s.state === "working") && !asking) { asking = true; fetch("/api/now.png").then((r) => (r.status === 200 ? r.blob() : null)).then((b) => { if (!b || !pic) return; if (pic.src) URL.revokeObjectURL(pic.src); pic.src = URL.createObjectURL(b); pic.hidden = false; pic.nextSibling.textContent = "Being drawn now"; }).catch(() => {}).finally(() => (asking = false)); }
    if (running && !now) { running = false; onEnd(all); } else running = Boolean(now);
  };
  boards.push({ box, update }); update();
  return box;
}

async function poll() {
  clearTimeout(timer);
  try {
    jobs = await api("/api/jobs"); offline = 0; $("work-see").hidden = $("stop").hidden = false;
    const now = jobs.find((j) => j.state === "working"), waiting = jobs.filter((j) => j.state === "waiting").length;
    boards = boards.filter((b) => b.box.isConnected || b.fresh !== false && !(b.fresh = false)); for (const b of boards) b.update();
    const seen = boards.some((b) => b.box.isConnected && b.box.querySelector(".board-now"));
    $("work").hidden = seen || !now && !waiting; document.body.classList.toggle("busy", Boolean(now || waiting));
    if (now) {
      const at = now.steps.findIndex((s) => s.state === "working"), s = now.steps[at];
      $("work-title").textContent = jobName(now) + (waiting ? `, ${waiting} more waiting` : ""); $("work-text").textContent = s ? `Step ${at + 1} of ${now.steps.length}. ${howFar(s)}` : now.text;
      if (now.part === null) $("work-bar").removeAttribute("value"); else $("work-bar").value = now.part;
      $("work-see").onclick = guard(async () => { if (leave()) { dirty = false; if (now.book) await showBook(now.book, "make"); else await showSetup(); } });
    }
    const key = jobs.map((j) => j.id + j.state).join();
    if (lastJobs && key !== lastJobs) {
      const fresh = jobs.filter((j) => !live(j) && !lastJobs.split(",").includes(j.id + j.state) && lastJobs.split(",").some((x) => x === j.id + "waiting" || x === j.id + "working"));
      for (const j of fresh) if (!(book?.id === j.book && ["make", "watch"].includes(step)) && !seen && (j.state === "failed" || j.state === "done")) toast(j.state === "failed" ? `${jobName(j)}: ${j.text}` : j.what === "audio" || j.what === "video" ? `${jobName(j)} is finished.` : j.text);
      state = await api("/api/state"); await refresh();
    }
    lastJobs = key || "none";
    timer = setTimeout(poll, now || waiting ? 600 : 3000);
  } catch { if (++offline > 2) { $("work").hidden = false; $("work-see").hidden = $("stop").hidden = true; $("work-title").textContent = "The studio stopped answering"; $("work-text").textContent = "Close it and open it again. Finished work is kept."; } timer = setTimeout(poll, 3000); }
}
