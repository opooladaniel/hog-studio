"""The browser app. It only listens on this computer and refuses requests that come from other websites."""
from __future__ import annotations

import errno
import io
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, brief, choices, director, found, media, scenes, styles
from .epub import MAX_FILE, SCENE, BookError
from .library import Cancelled, Library, base
from .draw3d import Drawer, DrawError
from .text import Pronunciations, spoken
from .fetch import FetchError
from .voices import KOKORO_FILES, SAMPLE, VoiceError, Voices

WEB = Path(__file__).parent / "web"


STEPS = dict(voice="Download the voice", ai="Download the scene AI", brief="Get to know the book and its characters", people="Download the model that finds who is talking", who="Find who says each line", read="Read the story aloud", plan="Choose the scenes and camera shots", draw="Draw the video", test="Test your AI model", check="Check that the voice works")
HIDDEN = ("stop", "frame", "marks", "began", "phase")


class Jobs:
    """One worker, one job at a time, so the graphics card and memory are never shared.

    A job is a list of steps. Each one says how far it is, how fast it goes and how long is left, so nothing happens silently."""

    def __init__(self, lib: Library, voices: Voices, drawer: Drawer, ai: director.Director):
        self.lib, self.voices, self.drawer, self.ai = lib, voices, drawer, ai
        self.q: queue.Queue = queue.Queue()
        self.items: list[dict] = []
        self.next = 1
        self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    def add(self, book: str, n: int, what: str, planner: str = "") -> None:
        with self.lock:
            same = lambda j: j["book"] == book and j["chapter"] == n
            if any(same(j) and j["what"] == what and j["state"] in ("waiting", "working") for j in self.items):
                return
            job = dict(id=self.next, title=self.lib.get(book).chapter(n)["title"] if book and n else "Getting to know the book" if book else "", book=book, chapter=n, what=what, state="waiting", text="Waiting", part=None, planner=planner, steps=[], detail="", about="", seconds=0)
            self.next += 1
            live = [j for j in self.items if j["state"] in ("waiting", "working")]
            self.items = [j for j in self.items if j not in live and not same(j)][-30:] + live + [job]      # a new try replaces the old result
        self.q.put(job)

    def shown(self) -> list[dict]:
        with self.lock:
            return [{**{k: v for k, v in j.items() if k not in HIDDEN}, "steps": [{**{k: v for k, v in s.items() if k not in HIDDEN}, "spent": int(time.monotonic() - s["began"]) if s["state"] == "working" else 0} for s in j["steps"]]} for j in self.items]

    def again(self, job_id: int):
        job = next((j for j in self.items if j["id"] == job_id), None)
        if job and job["state"] in ("failed", "stopped"):
            self.add(job["book"], job["chapter"], job["what"], job["planner"])

    def busy(self) -> bool:
        return any(j["state"] in ("waiting", "working") for j in self.items)

    def cancel(self):
        with self.lock:
            for j in self.items:
                if j["state"] == "waiting":
                    j.update(state="stopped", text="Stopped")
                elif j["state"] == "working":
                    j["stop"] = True
                    j["text"] = "Stopping"

    # ---- one job
    def _plan(self, job: dict) -> list[tuple[str, object]]:
        """The steps this job really needs. Downloads come first, so a problem with them shows at once."""
        stop = lambda: job.get("stop", False)
        kokoro, own = self.voices.engines["kokoro"], bool(getattr(self.voices.engines.get("qwen"), "theirs", None))
        todo: list[tuple[str, object]] = []
        if job["what"] == "test":
            return [("test", lambda say: self._test(job, say, stop))]
        if job["what"] == "setup":
            if not own and not kokoro.ready():
                todo.append(("voice", lambda say: kokoro.fetch(say, stop)))
            if not own:
                todo.append(("check", lambda say: self._speak(kokoro, say, stop)))
            if job["planner"] not in ("words", "own") and not self.ai.installed(job["planner"]):
                todo.append(("ai", lambda say: self.ai.fetch(job["planner"], say, stop)))
            return todo
        p, n = self.lib.get(job["book"]), job["chapter"]
        if job["what"] == "brief":
            if p.planner not in ("words", "own") and not self.ai.installed(p.planner):
                todo.append(("ai", lambda say: self.ai.fetch(p.planner, say, stop)))
            return [*todo, ("brief", lambda say: p.study(self.ai, say, stop))]
        who = self.voices.who
        listen = lambda say: self._listen(job, p, n, say, stop)
        engine, _ = self.voices.pick(p.data["voice"])
        acted = p.acted(self.voices)
        planned = p.scenes_by(n)[1] in ("you", "ai") and p.status(n, self.voices)["audio"] == "ready"
        if engine.name != "qwen" and not engine.ready():
            todo.append(("voice", lambda say: engine.fetch(say, stop)))
        elif acted and not kokoro.ready() and any(v.startswith("kokoro:") for v in p.voices_given()):
            todo.append(("voice", lambda say: kokoro.fetch(say, stop)))
        if acted and p.talk(n) is None:
            todo += [*([] if who.ready else [("people", lambda say: who.fetch(say, stop))]), ("who", listen)]
        if job["what"] == "video" and p.planner not in ("words", "own") and not planned and not self.ai.installed(p.planner):
            todo.append(("ai", lambda say: self.ai.fetch(p.planner, say, stop)))
        todo.append(("read", lambda say: self._read(job, p, n, say, stop)))
        if job["what"] == "video":
            if p.planner != "words":
                if not planned and not p.studied:
                    todo.append(("brief", lambda say: p.study(self.ai, say, stop)))
                todo.append(("plan", lambda say: p.direct(n, self.ai, say, stop)))
            todo.append(("draw", lambda say: (p.film(n, self.drawer, say, stop), p.publish(n))))
        return todo

    def _speak(self, engine, say, stop):
        say("Starting the voice for the first time", None)
        engine.load(say, stop)
        engine.say("Ready.", "af_heart", 1.0)

    def _test(self, job, say, stop):
        good = self.ai.trial("own", say, stop)
        self.ai.stop()
        choices.Choices(self.lib.root).save(tested=good)
        if not good:
            raise ValueError("Your AI model runs, but it misread simple stories. Choose another one, or let the studio download its own.")
        job["about"] = "Your AI model works with the studio."

    def _listen(self, job, p, n, say, stop):
        p.listen(n, self.voices.who, say, stop)
        self.voices.who.close()                               # the voices need the memory next

    def _read(self, job, p, n, say, stop):
        p.narrate(n, self.voices, say, stop)
        p.publish(n)
        if job["what"] == "video" or self.q.empty():
            self.voices.rest()

    def _pace(self, job, step):
        """Remember how quick this computer is, to say how long the next chapter takes."""
        try:
            p = self.lib.get(job["book"])
            length, took = (p.timing(job["chapter"]) or {}).get("seconds", 0), time.monotonic() - step["began"]
            if length < 20 or took < 2 or step["id"] not in ("read", "plan", "draw"):
                return
            mine = choices.Choices(self.lib.root)
            key = {"read": "read:" + p.data["voice"].split(":")[0], "plan": "plan:" + p.planner, "draw": "draw:" + p.look}[step["id"]]
            mine.save(pace={**(mine.get("pace") or {}), key: round(took / length, 3)})
        except (KeyError, OSError, ValueError):
            pass

    def _loop(self):
        while True:
            job = self.q.get()
            with self.lock:
                if job["state"] != "waiting":
                    continue
                job.update(state="working", text="Starting")
            began, step = time.monotonic(), None
            try:
                todo = self._plan(job)
                job["steps"] = [dict(id=k, name=STEPS[k], state="waiting", text="", part=None, done=0, size=0, speed=0, left=None) for k, _ in todo]
                for step, (kind, go) in zip(job["steps"], todo):
                    if job.get("stop"):
                        raise Cancelled
                    fresh = kind not in ("read", "plan") or job["chapter"] and self._fresh(job, kind)
                    step.update(state="working", text="Starting", began=time.monotonic(), marks=[])
                    go(lambda text, part=None, **more: self._say(job, step, text, part, **more))
                    if fresh:
                        self._pace(job, step)
                    step.update(state="done", part=1, text="", left=None, speed=0)
                job.update(state="done", text=job["about"] or ("Everything is ready." if job["what"] == "setup" else "Finished"), part=1)
            except Cancelled:
                job.update(state="stopped", text="Everything finished so far is kept.")
            except Exception as e:                            # keep the worker alive whatever happens
                known = isinstance(e, (FetchError, media.MediaError, DrawError, ValueError, KeyError))
                full = isinstance(e, OSError) and e.errno == errno.ENOSPC
                text = str(e.args[0] if e.args else e) if known else "The drive is full. Free some space, then try again. Finished lines are kept." if full else \
                    "This computer ran out of memory. Close other programs, then try again." if isinstance(e, MemoryError) else "Something unexpected went wrong. Try again. If it keeps happening, copy the details and report the problem."
                traceback.print_exc()
                detail = f"Hog Studio {__version__}, {sys.platform}, step: {step['name'] if step else 'starting'}\n{getattr(e, 'detail', '')}\n{''.join(traceback.format_exception(e))[-3000:]}"
                job.update(state="failed", text=text, detail=detail.replace(str(Path.home()), "~"))
            if step and step["state"] == "working":
                step.update(state=job["state"], left=None, speed=0)
            job.update(frame=None, seconds=round(time.monotonic() - began))
            if job["state"] != "done":
                self.voices.rest()                            # stopped or failed: let go of the graphics card too

    def _fresh(self, job, kind) -> bool:
        """Only time work that starts from nothing."""
        p = self.lib.get(job["book"])
        return p.unread(job["chapter"], self.voices) > .95 if kind == "read" else p.scenes_by(job["chapter"])[1] == "words"

    def _say(self, job, step, text, part=None, done=0, size=0, frame=None):
        now, marks = time.monotonic(), step["marks"]
        if frame is not None:
            job["frame"] = frame
        phase = (re.split(r"\d", text)[0], size)
        if phase != step.get("phase"):                        # another file, or another kind of work: time it by itself
            step["phase"] = phase
            marks.clear()
        if part is not None and (not marks or now - marks[-1][0] > .5):
            marks.append((now, part, done))
            del marks[:-120]
        left = speed = None
        if len(marks) > 1 and now - marks[0][0] > 4 and marks[-1][1] > marks[0][1]:
            left = round((now - marks[0][0]) / (marks[-1][1] - marks[0][1]) * (1 - marks[-1][1]))
            speed = (marks[-1][2] - marks[0][2]) / (now - marks[0][0])
        step.update(text=text, part=part, done=done, size=size, speed=round(speed or 0), left=left)
        if not job.get("stop"):
            job.update(text=text, part=part)


class ChapterEdit(BaseModel):
    title: str | None = Field(None, max_length=300)
    text: str | None = Field(None, max_length=3_000_000)
    keep: bool | None = None


class Settings(BaseModel):
    voice: str
    speed: float = Field(ge=.5, le=2)
    look: str = Field("3d", pattern="^(2d|3d)$")
    tone: str = Field("auto", pattern="^(auto|storybook|grim)$")
    planner: str = Field("auto", pattern="^(auto|good|small|own|words)$")


class Brief(BaseModel):
    """What kind of story it is, as the reader corrected it. Unknown words are dropped."""
    genre: str | None = Field(None, max_length=40)
    era: str | None = Field(None, max_length=40)
    tone: str | None = Field(None, max_length=40)
    world: str | None = Field(None, max_length=400)


class Speakers(BaseModel):
    """Voices for the characters. "man" and "woman" stand for everybody without a name, "" for the narrator."""
    on: bool
    voices: dict[str, str] = Field(default_factory=dict, max_length=200)


class Said(BaseModel):
    line: int = Field(ge=0)
    who: str | None = Field(None, max_length=200)


class Dress(BaseModel):
    """How the book looks. Unknown settings are dropped, and numbers are kept inside their limits."""
    style: dict = Field(default_factory=dict)
    looks: dict[str, dict] = Field(default_factory=dict, max_length=500)
    scenes: list[dict] = Field(default_factory=list, max_length=50)
    everywhere: bool = False                                  # also start new books with this look


class Words(BaseModel):
    rules: list[tuple[str, str]] = Field(max_length=5000)


class Make(BaseModel):
    chapters: list[int] = Field(min_length=1, max_length=5000)
    what: str = Field(pattern="^(audio|video)$")


class Plan(BaseModel):
    scenes: list[dict] = Field(min_length=1, max_length=2000)


class Try(BaseModel):
    voice: str
    text: str = Field(min_length=1, max_length=300)
    speed: float = Field(1, ge=.5, le=2)


class Look(BaseModel):
    folder: str = Field("", max_length=1000)


class Chosen(BaseModel):
    """Numbers in the last list of things found. -1 means "download the studio's own"."""
    reader: int = Field(-1, ge=-1, le=100)
    kokoro: int = Field(-1, ge=-1, le=100)
    own: int = Field(-1, ge=-1, le=100)
    keep: bool = False                                        # keep earlier choices, because nothing was looked for this time
    planner: str = Field("auto", pattern="^(auto|good|small|words)$")
    download: bool = False


class Place(BaseModel):
    folder: str = Field(min_length=1, max_length=1000)


def create_app(root: Path | None = None) -> FastAPI:
    lib = Library(root)
    voices = Voices(lib.root)
    drawer = Drawer()
    ai = director.Director(lib.root)
    jobs = Jobs(lib, voices, drawer, ai)
    app = FastAPI(title="Hog Studio", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.lib, app.state.voices, app.state.jobs, app.state.drawer, app.state.ai = lib, voices, jobs, drawer, ai
    app.state.shown = app.state.testing = False                # testing: only the automatic builds, whose test drives the page

    @app.middleware("http")
    async def only_this_computer(request: Request, call_next):
        host = request.headers.get("host", "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return JSONResponse({"detail": "Open this app at http://127.0.0.1"}, 403)
        if request.method not in ("GET", "HEAD") and request.headers.get("x-hog-studio") != "1":
            return JSONResponse({"detail": "This request did not come from the app."}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: blob:; worker-src 'self'; media-src 'self' blob:; frame-ancestors 'none'" + ("; script-src 'self' 'unsafe-eval'" if app.state.testing else "")
        response.headers["X-Content-Type-Options"] = "nosniff"
        if not request.url.path.startswith("/files/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(BookError)
    @app.exception_handler(ValueError)
    @app.exception_handler(FetchError)
    async def bad(_, e):
        return JSONResponse({"detail": str(e)}, 400)

    @app.exception_handler(KeyError)
    async def missing(_, e):
        return JSONResponse({"detail": str(e.args[0]) if e.args else "Not found"}, 404)

    def card(p):
        filmed, opening = p.front()
        return dict(id=p.id, title=p.data["title"], author=p.data["author"], chapters=sum(c["keep"] for c in p.chapters), cover=filmed, opening=opening)

    app.state.found = app.state.pick = None

    def set_up():
        mine = choices.Choices(lib.root)
        kokoro = voices.engines["kokoro"]
        return dict(done=bool(mine.get("done")), best=director.best(lib.root), asked=choices.asked_to_look(base()) and not mine.get("done"), reader=mine.reader and mine.reader["name"], tested=mine.get("tested"), kokoro=bool(mine.get("kokoro")),
                    own=bool(voices.engines["qwen"].theirs), voice=kokoro.ready(), people_size=voices.who.size(), qwen=voices.engines["speech"].ready(), qwen_size=voices.engines["speech"].size(), folder=str(lib.root), free=choices.free(lib.root), away=choices.follow(base())[1],
                    empty=not any(lib.books.iterdir()), voice_size=sum(size for _, size in KOKORO_FILES.values()), words=mine.get("planner") == "words", browse=app.state.pick is not None)

    @app.post("/api/setup/pick")
    def pick_folder():
        """The system's own folder window, where the app runs in its own window."""
        return dict(folder=app.state.pick() if app.state.pick else "")

    @app.post("/api/setup/look")
    def look(x: Look):
        folder = Path(x.folder.strip().strip('"')).expanduser() if x.folder.strip() else None
        if folder and (not folder.is_absolute() or not folder.is_dir()):
            raise ValueError("That folder doesn't exist. Copy its full address and try again.")
        app.state.found = found.look(director.memory(), folder)
        return app.state.found

    @app.post("/api/setup/save")
    def save_setup(c: Chosen):
        if any(j["state"] in ("waiting", "working") for j in jobs.items):
            raise ValueError("The studio is working. Stop the work first, then change this.")
        got = app.state.found or dict(readers=[], kokoro=[], own=[])
        mine = choices.Choices(lib.root)
        pick = lambda kind, n: got[kind][n] if 0 <= n < len(got[kind]) else None
        if not c.keep:
            reader = pick("readers", c.reader)
            if (reader or {}).get("path") != (mine.get("reader") or {}).get("path"):
                mine.save(tested=None)
            mine.save(reader=reader, kokoro=pick("kokoro", c.kokoro), own=pick("own", c.own))
        mine.save(done=True, planner=c.planner)
        (base() / "look.txt").unlink(missing_ok=True)
        ai.stop()
        voices.move(lib.root)
        if c.download:
            jobs.add("", 0, "setup", "own" if mine.reader else director.best(lib.root) if c.planner == "auto" else c.planner)
        return set_up()

    @app.post("/api/setup/test")
    def test_reader():
        if not ai.own:
            raise ValueError("Choose one of your own AI models first.")
        jobs.add("", 0, "test")
        return {}

    @app.post("/api/setup/place")
    def set_place(x: Place):
        if any(lib.books.iterdir()) or any(j["state"] in ("waiting", "working") for j in jobs.items):
            raise ValueError("The folder can only be changed before the first book is added.")
        new = choices.move(base(), x.folder)
        ai.stop()
        lib.move(new)
        ai.dir = new / "models" / "director"
        voices.move(new)
        return set_up()

    @app.get("/api/state")
    def state():
        return dict(version=__version__, home=str(lib.root), books=[card(p) for p in lib.all()], voices=voices.all(),
                    jobs=jobs.shown(), computer=dict(memory=round(director.memory()), graphics=director.graphics(), cores=os.cpu_count() or 1, level=director.level()), pace=choices.Choices(lib.root).get("pace") or {}, sample=SAMPLE,
                    places=scenes.PLACES, times=scenes.TIMES, weathers=scenes.WEATHERS, doing=scenes.DOING, moods=scenes.MOODS, things=scenes.THINGS, settings=styles.SETTINGS, looks=styles.LOOKS, story=brief.FIELDS, unnamed=styles.UNNAMED,
                    planners=([dict(id="own", name=ai.own["name"], size=0, ready=True, fit="good", why="Already on this computer")] if ai.own else []) + [dict(id=k, name=m["name"], size=m["size"], ready=ai.installed(k), fit=director.fit(k)[0], why=director.fit(k)[1]) for k, m in director.MODELS.items()] if director.machine() in director.RUNNERS else [],
                    best="own" if ai.own else director.best(lib.root), setup=set_up())

    @app.get("/api/jobs")
    def job_list():
        return jobs.shown()

    @app.post("/api/books")
    async def upload(file: UploadFile):
        ext = Path(file.filename or "").suffix.lower()
        if ext not in (".epub", ".txt"):
            raise BookError("Only .epub and .txt files can be opened.")
        with tempfile.TemporaryDirectory() as d:
            path, size = Path(d) / f"book{ext}", 0
            with open(path, "wb") as f:
                while block := await file.read(1 << 20):
                    size += len(block)
                    if size > MAX_FILE:
                        raise BookError("This file is larger than 200 MB, so it was not opened.")
                    f.write(block)
            return card(lib.add(path, name=file.filename))

    @app.get("/api/books/{book}")
    def book_info(book: str):
        p = lib.get(book)
        rows = [dict(n=i, title=c["title"], keep=c["keep"], words=sum(len(x.split()) for x in c["paras"] if x != SCENE),
                     removed=len(c["removed"]), **got) for i, (c, got) in enumerate(zip(p.chapters, p.statuses(voices)), 1)]
        return dict(**card(p), folder=str(p.finished), working=str(p.dir), planner_now=p.planner, voice=p.data["voice"], speed=p.data["speed"], look=p.look, tone=p.data.get("tone", "storybook"), tone_now=p.tone, brief=p.story, studied=p.studied, speakers=dict(can=voices.english(p.data["voice"]), on=bool(p.data.get("acted")), others=p.data.get("others") or {}, people=[dict(name=k, sex=v["sex"], voice=v["voice"]) for k, v in p.people.items()]), style=p.data.get("style", {}), looks=p.data.get("looks", {}), cast=p.data.get("cast", {}), planner=p.planner, rules=p.says.rules, rows=rows)

    @app.delete("/api/books/{book}")
    def remove(book: str):
        if any(j["book"] == book and j["state"] in ("waiting", "working") for j in jobs.items):
            raise ValueError("This book is being worked on. Stop the work first.")
        lib.remove(book)
        return {}

    @app.put("/api/books/{book}/settings")
    def settings(book: str, s: Settings):
        voices.pick(s.voice)
        p = lib.get(book)
        with p.lock:
            p.data.update(voice=s.voice, speed=s.speed, look=s.look, tone=s.tone, planner=s.planner)
            p.save()
        return {}

    @app.put("/api/books/{book}/brief")
    def set_brief(book: str, b: Brief):
        lib.get(book).set_story(b.model_dump(exclude_none=True))
        return {}

    @app.post("/api/books/{book}/study")
    def study(book: str):
        """Read the book for its story and characters now, instead of when the first video is made."""
        if not lib.get(book).studied:
            jobs.add(book, 0, "brief")
        return {}

    @app.put("/api/books/{book}/speakers")
    def set_speakers(book: str, s: Speakers):
        p = lib.get(book)
        if s.on and not voices.english(p.data["voice"]):
            raise ValueError("Characters can have their own voices in English books only.")
        p.give_voices(s.on, s.voices, voices)
        return {}

    @app.get("/api/books/{book}/chapters/{n}/talk")
    def talk(book: str, n: int):
        """Who says each line. Empty until somebody has looked."""
        rows = lib.get(book).talk(n)
        return dict(found=rows is not None, talk=[dict(text=t["text"], who=t["who"], you=t.get("you", False)) for t in rows or ()])

    @app.put("/api/books/{book}/chapters/{n}/talk")
    def set_talk(book: str, n: int, s: Said):
        lib.get(book).set_talk(n, s.line, s.who)
        return {}

    @app.put("/api/books/{book}/look")
    def set_look(book: str, d: Dress):
        p = lib.get(book)
        p.set_style(d.style, d.looks)
        if d.everywhere:
            choices.Choices(lib.root).save(style=p.data["style"])
        return {}

    @app.post("/api/books/{book}/dress")
    def dress(book: str, d: Dress):
        """Scenes as they would be drawn with these settings, for previews."""
        return lib.get(book).styled(d.scenes, styles.style(d.style), {n: styles.look(x) for n, x in d.looks.items()})

    @app.put("/api/books/{book}/pronunciations")
    def set_words(book: str, w: Words):
        p = lib.get(book)
        Pronunciations(w.rules).save(p.dir / "pronunciations.csv")
        return {}

    @app.get("/api/books/{book}/chapters/{n}")
    def chapter(book: str, n: int):
        p = lib.get(book)
        c, timing = p.chapter(n), p.timing(n)
        plan, by = p.scenes_by(n, timing)
        return dict(title=c["title"], text="\n\n".join("***" if x == SCENE else x for x in c["paras"]), removed=c["removed"],
                    scenes=plan, by=by, lines=timing["lines"] if timing else [], seconds=timing["seconds"] if timing else 0)

    @app.patch("/api/books/{book}/chapters/{n}")
    def edit(book: str, n: int, e: ChapterEdit):
        if e.text is not None and not e.text.strip():
            raise ValueError("A chapter can't be empty. Untick it to leave it out.")
        lib.get(book).update_chapter(n, e.title, e.text, e.keep)
        return {}

    @app.put("/api/books/{book}/chapters/{n}/scenes")
    def set_scenes(book: str, n: int, plan: Plan):
        lib.get(book).set_scenes(n, plan.scenes)
        return {}

    @app.post("/api/books/{book}/make")
    def make(book: str, m: Make):
        p = lib.get(book)
        for n in m.chapters:
            p.chapter(n)
        for n in m.chapters:
            jobs.add(book, n, m.what)
        return {}

    @app.post("/api/jobs/{job_id}/again")
    def again(job_id: int):
        jobs.again(job_id)
        return {}

    @app.get("/api/now.png")
    def now_png():
        """The picture being drawn at this moment."""
        frame = next((j.get("frame") for j in jobs.items if j["state"] == "working"), None)
        if frame is None:
            return Response(status_code=204)
        from PIL import Image
        buf = io.BytesIO()
        Image.fromarray(frame).save(buf, "PNG", compress_level=1)
        return Response(buf.getvalue(), media_type="image/png")

    @app.post("/api/stop")
    def stop():
        jobs.cancel()
        return {}

    busy = threading.Lock()

    @app.post("/api/try")
    def try_voice(t: Try):
        if any(j["state"] == "working" for j in jobs.items) or not busy.acquire(blocking=False):
            raise ValueError("The voice is busy. Try again when the current work is done.")
        try:
            engine, voice = voices.pick(t.voice)
            if engine.name != "qwen" and not engine.ready():
                raise ValueError("The voice has to be downloaded first.")
            engine.load()
            import wave
            import numpy as np
            sound, rate = engine.say(spoken(t.text, Pronunciations()), voice, t.speed)
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                w.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())
            return Response(buf.getvalue(), media_type="audio/wav")
        finally:
            busy.release()

    @app.get("/api/scene.png")
    def scene_png(place: str, time: str, weather: str, people: int = 0, seed: int = 0):
        from PIL import Image
        from .paint import Scene
        s = scenes.check([dict(start=0, place=place, time=time, weather=weather, people=people, seed=seed)], 9)[0]
        buf = io.BytesIO()
        Image.fromarray(Scene(s["place"], s["time"], s["weather"], s["people"], s["seed"]).frame(3, 10)).save(buf, "PNG")
        return Response(buf.getvalue(), media_type="image/png")

    @app.get("/files/{book}/{n}.{ext}")
    def file(book: str, n: int, ext: str, download: bool = False):
        kind = {"mp3": "audio", "srt": "audio", "mp4": "video", "png": "video"}.get(ext)
        p = lib.get(book)
        title = p.chapter(n)["title"]
        path = p.path(kind, n, ext) if kind else None
        if not path or not path.is_file():
            raise HTTPException(404, "That file has not been made yet.")
        name = "".join(c for c in f"{n:03d} {title}" if c.isalnum() or c in " -_").strip()[:90] + "." + ext
        return FileResponse(path, filename=name if download else None, headers={"Cache-Control": "no-cache"})

    @app.post("/api/draw/next")
    def draw_next():
        job = drawer.take()
        return job if job else Response(status_code=204)

    @app.post("/api/draw/{job_id}")
    async def draw_done(job_id: int, request: Request):
        drawer.give(job_id, await request.body(), unquote(request.headers.get("x-problem", "")))
        return {}

    @app.get("/draw")
    def draw_page():
        return FileResponse(WEB / "three" / "draw.html")

    @app.get("/api/storage")
    def storage():
        app.state.shown = True
        return lib.sizes()

    @app.delete("/api/voice")
    def drop_voice():
        if any(j["state"] in ("waiting", "working") for j in jobs.items):
            raise ValueError("The voice is being used. Stop the work first.")
        voices.forget()
        return {}

    @app.delete("/api/ai")
    def drop_ai():
        if any(j["state"] in ("waiting", "working") for j in jobs.items):
            raise ValueError("The scene AI may be in use. Stop the work first.")
        ai.forget()
        return {}

    @app.post("/api/books/{book}/show")
    def show_folder(book: str, n: int = 0):
        """Open the folder with the finished files, with this chapter's one picked out."""
        p = lib.get(book)
        folder = p.finished
        folder.mkdir(parents=True, exist_ok=True)
        if n:
            p.publish(n)
        file = next((f for ext in ("mp4", "mp3") if n and (f := p.takeaway(n, ext)).exists()), None)
        if sys.platform == "win32":
            subprocess.Popen(f'explorer /select,"{file}"') if file else os.startfile(folder)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(file)] if file else ["open", str(folder)])
        elif opener := shutil.which("xdg-open"):
            subprocess.Popen([opener, str(folder)])
        else:
            raise ValueError(f"The folder couldn't be opened from here. It is {folder}")
        return {}

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    app.mount("/web", StaticFiles(directory=WEB), name="web")
    app.mount("/fonts", StaticFiles(directory=Path(__file__).parent / "fonts"), name="fonts")
    return app
