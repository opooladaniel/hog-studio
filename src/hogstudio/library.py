"""Books on disk. One folder per book, plain files only, so it is easy to back up, inspect or delete.

  book.json            chapters and settings
  pronunciations.csv   how to say names
  lines/<id>.wav       one file per narrated line, named after exactly what made it
  audio/ch001.*        wav, mp3, srt and json (timings)
  talk/ch001.json      who says each line
  ai/ch001.json        the scenes the AI model chose
  scenes/ch001.json    scenes you changed by hand
  video/ch001.*        mp4 and png (thumbnail)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
from pathlib import Path

import numpy as np

from . import brief, choices, director, media, scenes, speakers, styles
from .epub import SCENE, Book, read_book
from .text import Pronunciations, lines, spoken

DEFAULTS = dict(voice="kokoro:af_heart", speed=1.0, look="3d", planner="auto", tone="auto")
LOOK_VERSION = {"3d": 5, "2d": 2}                            # raise one when its pictures change, so old videos show as out of date


class Cancelled(Exception):
    pass


def base() -> Path:
    return Path(os.environ.get("HOGSTUDIO_HOME") or Path.home() / "HogStudio")


def home() -> Path:
    """Where books, videos and models are kept: the usual folder, or the one chosen on the Voices and AI screen."""
    return choices.follow(base())[0]


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def plain(text: str, most: int) -> str:
    """A name every system accepts for a file."""
    name = re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text)).strip(" .")[:most].strip(" .")
    return name + "_" if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", name) else name


def digest(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:24]


def stamp(t: float) -> str:
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def loudness(pcm: list[np.ndarray]) -> float:
    """How loud a voice is while it speaks, without its pauses."""
    all_ = np.concatenate(pcm).astype(np.float32) if pcm else np.zeros(1, np.float32)
    loud = all_[np.abs(all_) > 300]
    return float(np.sqrt((loud ** 2).mean())) if len(loud) else 0.


def together(line_items: list[dict], limit: int = 240) -> list[dict]:
    """The lines of a chapter without the cuts between voices, for choosing pictures. “Run!” he said. is one line again."""
    out: list[dict] = []
    for x in line_items:
        last = out[-1] if out else None
        if last and last["para"] == x["para"] >= 0 and (last.get("cut") or x.get("voice")) and len(last["text"]) + 1 + len(x["text"]) <= limit:
            out[-1] = {**last, "end": x["end"], "text": last["text"] + " " + x["text"], "brk": x["brk"], "cut": True}
        else:
            out.append({**x, "cut": bool(x.get("voice"))})
    return [{k: v for k, v in x.items() if k not in ("cut", "voice")} for x in out]


def mark(path: Path) -> tuple | None:
    """Tells one version of a file from the next without reading it."""
    try:
        s = path.stat()
        return s.st_mtime_ns, s.st_size, s.st_ino
    except OSError:
        return None


def caption_cues(line_items: list[dict], width: int = 80) -> list[dict]:
    """Split narrated lines into captions, at a sentence end or comma where there is one.
    Times follow each piece's share of the letters in its line."""
    cues = []
    for item in line_items:
        pieces, rest = [], item["text"].strip()
        while len(rest) > width:
            space = rest.rfind(" ", 1, width + 1)
            cut = space if space > 0 else width
            for mark in (r"[.!?…][\"'”’)]*(?= )", r"[,;:—][\"'”’)]*(?= )"):
                ends = [m.end() for m in re.finditer(mark, rest[:width + 1]) if m.end() >= 24]
                if ends:
                    cut = ends[-1]
                    break
            if len(rest) - cut < 16 and space > 0:            # never leave a word or two alone
                cut = rest.rfind(" ", 1, len(rest) * 2 // 3)
                cut = cut if cut > 0 else space
            pieces.append(rest[:cut].strip())
            rest = rest[cut:].strip()
        pieces.append(rest)
        total, t = sum(map(len, pieces)) or 1, item["start"]
        for p in pieces:
            d = (item["end"] - item["start"]) * len(p) / total
            cues.append(dict(start=round(t, 3), end=round(t + d, 3), text=p))
            t += d
    return cues


class Project:
    def __init__(self, folder: Path):
        self.dir = folder
        self.id = folder.name
        self.lock = threading.RLock()
        self.data = json.loads((folder / "book.json").read_text(encoding="utf-8"))
        self._known: dict = {}                                # answers worked out before, each with everything it was worked out from

    # ---- book and settings
    def save(self):
        save_json(self.dir / "book.json", self.data)

    @property
    def chapters(self) -> list[dict]:
        return self.data["chapters"]

    def chapter(self, n: int) -> dict:
        if not 1 <= n <= len(self.chapters):
            raise KeyError(f"There is no chapter {n}.")
        return self.chapters[n - 1]

    def path(self, kind: str, n: int, ext: str) -> Path:
        return self.dir / kind / f"ch{n:03d}.{ext}"

    @property
    def says(self) -> Pronunciations:
        return Pronunciations.load(self.dir / "pronunciations.csv")

    def update_chapter(self, n: int, title=None, text=None, keep=None):
        with self.lock:
            ch = self.chapter(n)
            if title is not None and title.strip():
                ch["title"] = title.strip()[:300]
            if text is not None:
                paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n|\n", text)]
                ch["paras"] = [SCENE if p in ("***", "* * *") else p for p in paras if p]
            if keep is not None:
                ch["keep"] = bool(keep)
            self.save()

    # ---- narration
    def _plan(self, n: int, voices) -> tuple[list, list[str], list[str], str]:
        ch = self.chapter(n)
        engine, voice = voices.pick(self.data["voice"])
        says, speed = self.says, float(self.data["speed"])
        talk = self.talk(n) if self.acted(voices) else []
        parts: dict[int, list] = {}
        have = {v["id"] for v in voices.all()} if talk else set()
        for t in talk or ():
            if (v := self.voice_of(t["who"])) in have and v != self.data["voice"]:
                parts.setdefault(t["para"], []).append((t["start"], t["end"], v))
        items = lines(ch["title"], ch["paras"], voices=parts)
        words = [spoken(x.text, says) for x in items]
        sounds = {v: (lambda e, name: e.key(name))(*voices.pick(v)) for v in {x.voice for x in items if x.voice}}
        keys = [digest(sounds[x.voice] if x.voice else engine.key(voice), speed, w) for x, w in zip(items, words)]
        return items, words, keys, digest(keys, [x.pause for x in items], [x.text for x in items], *(["nobody has looked who is talking"] if talk is None else []))

    # ---- characters with their own voices
    @property
    def people(self) -> dict[str, dict]:
        """Everybody the book names: how else they are called, man or woman, and the voice they have."""
        return self.data.get("people") or {}

    def acted(self, voices) -> bool:
        return bool(self.data.get("acted")) and voices.english(self.data["voice"])

    def give_voices(self, on: bool, chosen: dict[str, str], voices):
        """Turn it on or off, and give people voices. "" is the narrator's own."""
        have = {v["id"] for v in voices.all()}
        with self.lock:
            if on and not self.data.get("people"):
                cast = speakers.Cast.of(self.texts())
                kinds = {n: x.get("kind") for n, x in self.data.get("cast", {}).items()}
                pools = {sex: [v for v in voices.for_people(sex) if v != self.data["voice"]] for sex in ("man", "woman")}
                given, people = {"man": 0, "woman": 0}, {}
                for name, also in cast.names.items():
                    sex, voice = cast.sex[name] or (kinds.get(name) if kinds.get(name) in pools else None), ""
                    if sex and (pool := pools[sex][:-1] or pools[sex]):   # the last one is for people without a name
                        voice = pool[given[sex] % len(pool)]
                        given[sex] += 1
                    people[name] = dict(also=also, sex=sex, voice=voice)
                self.data.update(people=people, teller=cast.teller, others={sex: (pool or [""])[-1] for sex, pool in pools.items()})
            self.data["acted"] = on
            for name, voice in chosen.items():
                if voice and voice not in have:
                    raise ValueError(f"There is no voice called {voice}.")
                if name in ("man", "woman"):
                    self.data.setdefault("others", {})[name] = voice
                elif name in self.people:
                    self.people[name]["voice"] = voice
            self.save()

    def voice_of(self, who: str | None) -> str:
        """The voice a person has, or "" for the narrator, who also reads every line we aren't sure about."""
        return self.people[who]["voice"] if who in self.people else self.data.get("others", {}).get(who, "")

    def voices_given(self) -> set[str]:
        return {v for v in [*(x["voice"] for x in self.people.values()), *self.data.get("others", {}).values()] if v}

    def _talk_id(self, n: int) -> str:
        return digest(speakers.VERSION, self.chapter(n)["paras"], {k: v["also"] for k, v in self.people.items()}, bool(self.data.get("teller")))

    def talk(self, n: int) -> list[dict] | None:
        """Who says each line of a chapter, or None when nobody has looked yet."""
        p = self.path("talk", n, "json")
        if p.exists() and (got := json.loads(p.read_text(encoding="utf-8")))["id"] == self._talk_id(n):
            return got["talk"]
        return None

    def listen(self, n: int, model, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        """Work out who says each line. Lines somebody put right by hand stay as they were."""
        if self.talk(n) is not None:
            return
        paras = [p if p != SCENE else "" for p in self.chapter(n)["paras"]]
        cast = speakers.Cast({k: v["also"] for k, v in self.people.items()}, {k: v["sex"] for k, v in self.people.items()}, bool(self.data.get("teller")))
        talks = speakers.quotes(paras)
        p = self.path("talk", n, "json")
        old = json.loads(p.read_text(encoding="utf-8")).get("talk", []) if p.exists() else []
        fixed = {t["text"]: t["who"] for t in old if t.get("you")}

        def go(part):
            if cancelled():
                raise Cancelled
            progress("Finding who says each line", part)
        go(0)
        speakers.by_model(paras, talks, speakers.mentions(paras, cast, talks), model.score, go)
        rows = []
        for t in talks:
            text = paras[t.para][t.start:t.end]
            who = t.who if t.sure >= .5 else None
            if isinstance(who, tuple):                        # the old woman: nobody we know by name
                who = who[2]
            rows.append(dict(para=t.para, start=t.start, end=t.end, text=text, who=fixed.get(text, who), **(dict(you=True) if text in fixed else {})))
        save_json(p, dict(id=self._talk_id(n), talk=rows))

    def set_talk(self, n: int, i: int, who: str | None):
        with self.lock:
            talk = self.talk(n)
            if talk is None or not 0 <= i < len(talk):
                raise ValueError("This chapter's text has changed since. Look for its speakers again.")
            if who and who not in self.people and who not in ("man", "woman", "narrator"):
                raise ValueError(f"There is nobody called {who} in this book.")
            talk[i].update(who=who, you=True)
            save_json(self.path("talk", n, "json"), dict(id=self._talk_id(n), talk=talk))

    def timing(self, n: int) -> dict | None:
        p = self.path("audio", n, "json")
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def _remember(self, name, facts: tuple, work):
        """The last answer, for as long as nothing it was worked out from has changed."""
        got = self._known.get(name)
        if not got or got[0] != facts:
            got = self._known[name] = (facts, work())
        return got[1]

    def _seen(self) -> tuple:
        """The settings of the whole book that decide what its pictures show."""
        return self.look, self.tone, self.planner, self._reader, json.dumps([self.data["title"], self.data.get("style"), self.data.get("looks"), self.data.get("cast"), self.data.get("brief")])

    def _heard(self, voices) -> tuple:
        """The settings of the whole book that decide how it sounds."""
        try:
            engine, voice = voices.pick(self.data["voice"])
            key = engine.key(voice)
        except RuntimeError:                                  # that voice is gone
            key = None
        acted = json.dumps([self.people, self.data.get("others")]) if self.acted(voices) else None
        return key, float(self.data["speed"]), mark(self.dir / "pronunciations.csv"), acted

    def statuses(self, voices) -> list[dict]:
        """The status of every chapter. A long book asks for this after each change, so only what changed is worked out again."""
        book, out = (self._seen(), self._heard(voices)), []
        for n, ch in enumerate(self.chapters, 1):
            files = [mark(self.path(*x)) for x in (("audio", n, "json"), ("audio", n, "mp3"), ("video", n, "mp4"), ("video", n, "json"), ("scenes", n, "json"), ("ai", n, "json"), ("talk", n, "json"))]
            out.append(dict(self._remember(n, (book, ch["title"], tuple(ch["paras"]), files), lambda: self.status(n, voices))))
        return out

    def front(self) -> tuple[int | None, dict | None]:
        """For the library page: the first chapter with a picture, and the opening scene of the first one that was read."""
        def made(kind, ext):
            try:
                return {f for f in os.listdir(self.dir / kind) if f.endswith(ext)}
            except OSError:
                return set()
        pictures, read = made("video", ".png"), made("audio", ".json")
        filmed = next((n for n in range(1, len(self.chapters) + 1) if f"ch{n:03d}.png" in pictures), None)
        first = next((n for n, c in enumerate(self.chapters, 1) if c["keep"] and f"ch{n:03d}.json" in read), None)
        if not first or self.look != "3d":
            return filmed, None
        facts = first, self._seen(), [mark(self.path(kind, first, "json")) for kind in ("audio", "scenes", "ai")]
        return filmed, self._remember("front", facts, lambda: next(({**s, "tone": self.tone} for s in self.styled(self.scenes(first)[:1])), None))

    def status(self, n: int, voices) -> dict:
        """What exists for a chapter, and whether it still matches the text, voice and pronunciations."""
        audio, video = self.path("audio", n, "mp3"), self.path("video", n, "mp4")
        out = dict(audio="none", video="none", seconds=0, check=0)
        timing = self.timing(n) if audio.exists() else None
        if timing:
            try:
                fresh = self._plan(n, voices)[3] == timing["id"]
            except RuntimeError:
                fresh = False
            out.update(audio="ready" if fresh else "old", seconds=timing["seconds"],
                       check=sum(1 for x in timing["lines"] if x.get("check")))
        if video.exists() and timing:
            made = self.path("video", n, "json")
            same = made.exists() and json.loads(made.read_text())["id"] == self.video_id(n, timing)
            out["video"] = "ready" if same and out["audio"] == "ready" else "old"
        return out

    def narrate(self, n: int, voices, progress=lambda text, part=None, **more: None, cancelled=lambda: False) -> dict:
        items, words, keys, plan_id = self._plan(n, voices)
        old = self.timing(n)
        if old and old["id"] == plan_id and self.path("audio", n, "mp3").exists() and self.path("audio", n, "wav").exists():
            return old
        speed = float(self.data["speed"])
        folder = self.dir / "lines"
        folder.mkdir(exist_ok=True)
        for i, (word, key) in enumerate(zip(words, keys)):
            engine, voice = voices.pick(items[i].voice or self.data["voice"])
            if cancelled():
                raise Cancelled
            progress(f"Narrating line {i + 1} of {len(items)}", i / len(items))
            path = folder / f"{key}.wav"
            if path.exists():
                continue
            engine.load(progress, cancelled)
            sound, rate = engine.say(word, voice, speed) if re.search(r"\w", word) else (np.zeros(2400, np.float32), 24000)
            fade = min(len(sound) // 2, rate // 200)          # 5 ms, so joined lines never click
            if fade:
                sound = sound.copy()
                sound[:fade] *= np.linspace(0, 1, fade)
                sound[-fade:] *= np.linspace(1, 0, fade)
            media.write_wav(path, sound, rate)

        progress("Joining the chapter", 1.0)
        parts, timing, pos = [], [], 0
        sounds = [media.read_wav(folder / f"{key}.wav") for key in keys]
        rate = sounds[0][1]
        level = {v: loudness([pcm for (pcm, _), x in zip(sounds, items) if x.voice == v]) for v in {x.voice for x in items}}
        for item, key, word, (pcm, r) in zip(items, keys, words, sounds):
            if r != rate:                                     # another kind of voice
                pcm = np.interp(np.arange(0, len(pcm), r / rate), np.arange(len(pcm)), pcm).astype("<i2")
            if item.voice and level[item.voice]:              # everybody as loud as the narrator
                pcm = np.clip(pcm * min(2., max(.5, level[None] / level[item.voice])), -32767, 32767).astype("<i2")
            start, end = pos / rate, (pos + len(pcm)) / rate
            gap = int(item.pause * rate)
            parts += [pcm, np.zeros(gap, "<i2")]
            pos += len(pcm) + gap
            row = dict(start=round(start, 3), end=round(end, 3), text=item.text, para=item.para, brk=item.pause >= 1.3)
            if item.voice:
                row["voice"] = item.voice
            # A line far too short or long for its text usually means skipped words or babble.
            pace = len(word) / max(end - start, .01) / speed
            if len(word) > 25 and not 6 <= pace <= 32:
                row["check"] = True
            timing.append(row)
        out = self.path("audio", n, "wav")
        out.parent.mkdir(exist_ok=True)
        media.write_wav(out, np.concatenate(parts).astype(np.float32) / 32767, rate)
        srt = "\n".join(f"{i}\n{stamp(c['start'])} --> {stamp(c['end'])}\n{c['text']}\n" for i, c in enumerate(caption_cues(timing), 1))
        self.path("audio", n, "srt").write_text(srt, encoding="utf-8")
        tmp = self.path("audio", n, "part.mp3")
        ch = self.chapter(n)
        media.run(["-i", str(out), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "128k",
                   "-metadata", f"title={ch['title']}", "-metadata", f"album={self.data['title']}",
                   "-metadata", f"artist={self.data['author']}", "-metadata", f"track={n}", str(tmp)])
        media.swap(tmp, self.path("audio", n, "mp3"))
        result = dict(id=plan_id, seconds=round(pos / rate, 2), lines=timing)
        save_json(self.path("audio", n, "json"), result)
        return result

    # ---- the files people take away
    @property
    def finished(self) -> Path:
        """HogStudio/Finished/<book title>, with plain names. The working files stay in the book's own folder."""
        top = self.dir.parent.parent / "Finished"
        if not self.data.get("finished"):
            name = plain(self.data["title"], 80) or "Book"
            taken = {json.loads(f.read_text(encoding="utf-8")).get("finished") for f in self.dir.parent.glob("*/book.json")}
            with self.lock:
                self.data["finished"] = next(x for x in (name, *(f"{name} ({i})" for i in range(2, 9999))) if x not in taken)
                self.save()
        return top / self.data["finished"]

    def takeaway(self, n: int, ext: str) -> Path:
        """Numbered like the story's own chapters, so a title page in front doesn't make chapter one number 2."""
        k = sum(c["keep"] for c in self.chapters[:n]) if self.chapter(n)["keep"] else 0
        return self.finished / f"{k:02d} {plain(self.chapter(n)['title'], 70) or 'Chapter'}.{ext}"

    def publish(self, n: int):
        """Show the finished files under plain names. They are second names for the same files, so they take no extra space."""
        self.finished.mkdir(parents=True, exist_ok=True)
        for kind, ext in (("audio", "mp3"), ("audio", "srt"), ("video", "mp4"), ("video", "png")):
            made = self.path(kind, n, ext)
            if not made.exists():
                continue
            to = self.takeaway(n, ext)
            for old in {self.finished / f"{self.data.get('shown', {}).get(str(n), to.stem)}.{ext}", to}:
                try:
                    if not (old == to and old.samefile(made)):
                        old.unlink()
                except OSError:                               # not there, or open in a player
                    pass
            if to.exists():
                continue
            try:
                os.link(made, to)
            except OSError:                                   # a drive that has no second names
                shutil.copyfile(made, to)
        with self.lock:
            self.data.setdefault("shown", {})[str(n)] = self.takeaway(n, "mp3").stem
            self.save()

    def unread(self, n: int, voices) -> float:
        """How much of a chapter still has to be read aloud, from 0 to 1."""
        keys = self._plan(n, voices)[2]
        return sum(not (self.dir / "lines" / f"{k}.wav").exists() for k in keys) / max(1, len(keys))

    # ---- visuals
    @property
    def look(self) -> str:
        return self.data.get("look", "3d")

    def video_id(self, n: int, timing: dict) -> str:
        look = self.look
        plan = self.scenes(n, timing)
        return digest(look, self.tone if look == "3d" else "", LOOK_VERSION[look], timing["id"], self.styled(plan) if look == "3d" else plan, self.data["title"], self.chapter(n)["title"])

    def styled(self, plan: list[dict], style: dict | None = None, looks: dict | None = None) -> list[dict]:
        """Scenes or shots with this book's look, and the characters as they were changed by hand."""
        return styles.apply(plan, self.data.get("style", {}) if style is None else style, self.data.get("looks", {}) if looks is None else looks)

    def set_style(self, style: dict, looks: dict):
        with self.lock:
            self.data["style"] = styles.style(style)
            self.data["looks"] = {str(n)[:40]: x for n, got in list(looks.items())[:500] if (x := styles.look(got))}
            self.save()

    @property
    def tone(self) -> str:
        """The set of colours. auto follows the story, once it has been read."""
        want = self.data.get("tone", "storybook")
        return brief.colours(self.story) if want == "auto" else want

    @property
    def story(self) -> dict | None:
        """What kind of book this is: genre, era, tone and world."""
        return self.data.get("brief") or None

    @property
    def planner(self) -> str:
        """good or small: an AI model on this computer. words: word matching."""
        mine = choices.Choices(self.dir.parent.parent)
        want, own = self.data.get("planner", "auto"), mine.reader
        if want == "own" and not own:                         # it was deleted or moved
            want = "auto"
        if want == "auto" and not own:
            want = mine.get("planner") or "auto"
        return ("own" if own else director.best(self.dir.parent.parent)) if want == "auto" else want

    @property
    def _reader(self) -> str:
        return choices.Choices(self.dir.parent.parent).reader["name"] if self.planner == "own" else self.planner

    def _ai_file(self, n: int, timing: dict) -> tuple[Path, str]:
        return self.dir / "ai" / f"ch{n:03d}.json", digest(director.VERSION, self._reader, (self.story or {}).get("era"), [x["text"] for x in together(timing["lines"])])

    def texts(self) -> list[list[str]]:
        return [[x for x in c["paras"] if x != SCENE] for c in self.chapters if c["keep"]]

    @property
    def studied(self) -> bool:
        return self.planner == "words" or bool(self.data.get("met"))

    def study(self, ai, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        """Once for a book: find out what kind of story it is and who is in it, so every chapter fits together."""
        if self.studied:
            return
        ai.load(self.planner, progress, cancelled)
        texts = self.texts()
        if not self.story:
            try:
                got = ai.study(texts, self.data["title"], progress, cancelled)
            except director.OddAnswer:                        # some models can't do this part. The chapters still work without it.
                got = {}
            with self.lock:
                self.data.setdefault("brief", got)
                self.save()
        try:
            looks = ai.meet(texts, self.story, progress, cancelled)
        except director.OddAnswer:
            looks = {}
        with self.lock:
            for name, look in looks.items():
                self.data.setdefault("cast", {}).setdefault(name, look)
            self.data["met"] = True
            self.save()

    def set_story(self, got: dict):
        with self.lock:
            self.data["brief"] = brief.check(got)
            self.save()

    def direct(self, n: int, ai, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        """Let the AI model plan this chapter, unless it already has or somebody has edited the scenes."""
        timing = self.timing(n)
        if self.planner == "words" or not timing or self._saved(n, timing):
            return
        path, key = self._ai_file(n, timing)
        if path.exists() and json.loads(path.read_text(encoding="utf-8"))["id"] == key:
            return
        ai.load(self.planner, progress, cancelled)
        cast = self.data.setdefault("cast", {})
        plan, looks = ai.plan(together(timing["lines"]), cast, progress, cancelled, f"{self.data['title']}. {self.chapter(n)['title']}", self.story)
        with self.lock:
            for name, look in looks.items():
                cast.setdefault(name, look)
            self.save()
        save_json(path, dict(id=key, scenes=plan))

    def _saved(self, n: int, timing: dict) -> list[dict] | None:
        p = self.path("scenes", n, "json")
        if p.exists():
            saved = json.loads(p.read_text(encoding="utf-8"))
            if saved["id"] == timing["id"]:
                return saved["scenes"]
        return None

    def scenes(self, n: int, timing: dict | None = None) -> list[dict]:
        """The visual plan: edited by hand, else read by the AI model, else picked from the words."""
        return self.scenes_by(n, timing)[0]

    def scenes_by(self, n: int, timing: dict | None = None) -> tuple[list[dict], str]:
        timing = timing or self.timing(n)
        if not timing:
            return [], ""
        if edited := self._saved(n, timing):
            return edited, "you"
        seed = f"{self.id}/{n}"
        if self.planner != "words":
            path, key = self._ai_file(n, timing)
            if path.exists() and (made := json.loads(path.read_text(encoding="utf-8")))["id"] == key:
                return director.finish(made["scenes"], self.data.get("cast", {}), together(timing["lines"]), timing["seconds"], seed, self.story), "ai"
        return scenes.plan(together(timing["lines"]), timing["seconds"], seed=seed), "words"

    def set_scenes(self, n: int, items: list[dict]):
        timing = self.timing(n)
        if not timing:
            raise ValueError("Narrate this chapter first. The scenes are timed to the audio.")
        save_json(self.path("scenes", n, "json"), dict(id=timing["id"], scenes=scenes.check(items, timing["seconds"])))

    def film(self, n: int, drawer=None, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        from .video import Deep, Flat, render
        timing = self.timing(n)
        if not timing:
            raise ValueError("Narrate this chapter first.")
        vid = self.video_id(n, timing)
        made = self.path("video", n, "json")
        out = self.path("video", n, "mp4")
        if out.exists() and made.exists() and json.loads(made.read_text())["id"] == vid:
            return
        out.parent.mkdir(exist_ok=True)
        deep = self.look == "3d"
        plan = self.scenes(n, timing)
        if deep:
            plan = [{**s, "tone": self.tone} for s in self.styled(scenes.shots(plan, together(timing["lines"]), timing["seconds"]))]
        render(out, self.path("audio", n, "wav"), plan, caption_cues(timing["lines"][1:]), timing,
               self.data["title"], self.chapter(n)["title"], Deep(drawer) if deep else Flat(), progress, cancelled)
        save_json(made, dict(id=vid))


class Library:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or home())
        self.books = self.root / "books"
        self.books.mkdir(parents=True, exist_ok=True)
        self._open: dict[str, Project] = {}

    def move(self, root: Path):
        self.root, self.books = root, root / "books"
        self.books.mkdir(parents=True, exist_ok=True)
        self._open.clear()

    def add(self, path: str | Path, name: str | None = None) -> Project:
        path = Path(path)
        book: Book = read_book(path)
        if path.suffix.lower() == ".txt" and name:
            book.title = Path(name).stem
        slug = re.sub(r"[^a-z0-9]+", "-", book.title.lower()).strip("-")[:50] or "book"
        folder = self.books / f"{slug}-{hashlib.sha256(path.read_bytes()).hexdigest()[:6]}"
        if (folder / "book.json").exists():
            return self.get(folder.name)                    # the same file again: open what is already there
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, folder / f"source{path.suffix.lower()}")
        own = choices.Choices(self.root).get("own")
        save_json(folder / "book.json", {**book.to_dict(), **DEFAULTS, **(dict(voice=f"qwen:{own['names'][0]}") if own else {}),
                                        "style": styles.style(choices.Choices(self.root).get("style"))})
        return self.get(folder.name)

    def get(self, book_id: str) -> Project:
        if not re.fullmatch(r"[a-z0-9-]{1,80}", book_id) or not (self.books / book_id / "book.json").is_file():
            raise KeyError("That book is not in the library.")
        if book_id not in self._open:
            self._open[book_id] = Project(self.books / book_id)
        return self._open[book_id]

    def all(self) -> list[Project]:
        found = [p.parent for p in self.books.glob("*/book.json")]
        return [self.get(d.name) for d in sorted(found, key=lambda d: -(d / "book.json").stat().st_mtime)]

    def sizes(self) -> dict:
        size = lambda d: sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) if d.is_dir() else 0
        return dict(voice=size(self.root / "models" / "kokoro") + size(self.root / "models" / "qwen-voices") + size(self.root / "models" / "speakers"), ai=size(self.root / "models" / "director"), books=size(self.books))

    def remove(self, book_id: str):
        project = self.get(book_id)
        self._open.pop(book_id, None)
        shown = project.data.get("finished")
        shutil.rmtree(project.dir)
        if shown:                                             # only files the studio named itself
            for f in (self.root / "Finished" / shown).glob("*"):
                if re.match(r"\d{2,} .*\.(mp3|srt|mp4|png)$", f.name):
                    f.unlink(missing_ok=True)
            try:
                (self.root / "Finished" / shown).rmdir()
            except OSError:
                pass
