"""A free AI model on this computer that reads each chapter and plans its scenes.

It runs Qwen3.5 (Apache-2.0) with llama.cpp (MIT). Both are downloaded once, checked, and then work offline.
Nothing is sent anywhere. The answer is forced into a fixed shape, so the model can only choose things the
studio can draw. Where no model can run, scenes.plan() picks the scenes from the words instead.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import brief, scenes
from .choices import Choices
from .fetch import FetchError, download, room, together

LLAMA = "b13710"
_FROM = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA}/llama-{LLAMA}-bin-"
# Builds that use the graphics card when there is one and the processor when there isn't.
RUNNERS = {
    ("win32", "x64"): ("win-vulkan-x64.zip", "0fc304dd213c509effb10065311497023d1e708f69e0a7aee3a666812d4fd0e4", 31191983),
    ("win32", "arm64"): ("win-cpu-arm64.zip", "0f5475e2d74f1dfc12b3f5814426c0c7ec2c2e696717a6af470192e1300b06e7", 15611038),
    ("darwin", "arm64"): ("macos-arm64.tar.gz", "b7230e12bf630c17c6a152aed77c5c9f9e2e154203013c0e54d5c1be7febb55d", 17924224),
    ("linux", "x64"): ("ubuntu-vulkan-x64.tar.gz", "1dd42dd0b69bb98b264485ddcdd2b4c800de9323a975dc24252cf1055b9cc411", 29525853),
    ("linux", "arm64"): ("ubuntu-arm64.tar.gz", "e589a316a56925268b60adb13f9516f9f0a1d737b3175d5050fd1c925c70b8d8", 20265844),
}
MODELS = {
    "good": dict(name="Qwen3.5 4B", file="Qwen3.5-4B-Q4_K_M.gguf", size=2740937888, memory=11,
                 url="https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf",
                 sha="00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"),
    "small": dict(name="Qwen3.5 2B", file="Qwen3.5-2B-Q4_K_M.gguf", size=1280835840, memory=6,
                  url="https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf",
                  sha="aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223"),
}
VERSION = 13                                                   # raise when the questions change, so plans are made again
BEAT = 4.6                                                    # seconds, about the shortest camera shot
WINDOW = 850                                                  # words read at once


class DirectorError(FetchError):
    pass


class OddAnswer(DirectorError):
    """The model runs, but this answer makes no sense."""


TRIAL = [("Ana pushed through the door and shook the snow from her hat. Men at the long tables looked up from their beer. The innkeeper was already pouring.", ("tavern",)),
         ("The nurse drew the curtain round the bed and checked the drip. \"You had a fall,\" she told him. \"The doctor will be here soon.\"", ("hospital",)),
         ("Somewhere above them an owl called. Tomas ducked under a branch and held it for the others. Moss covered every trunk, and there was no path.", ("forest",))]


def machine() -> tuple[str, str]:
    return sys.platform, {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64"}.get(platform.machine().lower(), platform.machine().lower())


def memory() -> float:
    """Gigabytes of memory in this computer."""
    try:
        if sys.platform == "win32":
            import ctypes
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in "abcdefg"]
            s = Status(length=ctypes.sizeof(Status))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return s.a / 2**30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (OSError, ValueError, AttributeError):
        return 8


def graphics() -> str:
    """The graphics card or chip that makes the AI quick here, if there is one."""
    if machine() == ("darwin", "arm64"):
        return "Apple chip"
    exe = shutil.which("nvidia-smi")
    if not exe:
        return ""
    global _card, _room
    if _card is None:
        try:
            got = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            _card, _, size = (got.stdout.strip().splitlines()[0] if got.returncode == 0 and got.stdout.strip() else "").rpartition(",")
            _card, _room = _card.strip(), float(size) / 1024 if size.strip().replace(".", "", 1).isdigit() else 0.0
        except (OSError, subprocess.SubprocessError):
            _card = ""
    return _card


_card: str | None = None
_room = 0.0                                                   # gigabytes on the graphics card


def level() -> dict:
    """What this computer can do, in three steps. The app suggests things from this, and never hides a choice that can run."""
    gb, card, cores = memory(), graphics(), os.cpu_count() or 1
    apple = card == "Apple chip"
    strong = apple and gb >= 15 or bool(card) and not apple and _room >= 7.5 and gb >= 11
    name = "strong" if strong else "middle" if gb >= 6 and cores >= 4 else "light"
    can = [dict(what="Kokoro voices", fit="good", why="Quick on any computer")]
    if name == "strong":
        can.append(dict(what="Qwen voices", fit="good", why="The graphics chip does the work"))
        can.append(dict(what="Scene AI", fit="good", why="The bigger one, which reads the story best"))
    elif name == "middle":
        can.append(dict(what="Qwen voices", fit="slow", why="They work, but a chapter takes several times its own length"))
        can.append(dict(what="Scene AI", fit="good" if best() != "words" else "no", why="The smaller one" if best() == "small" else "Too little memory, so words are matched instead" if best() == "words" else "The bigger one"))
    else:
        can.append(dict(what="Qwen voices", fit="slow", why="Very slow here"))
        can.append(dict(what="Scene AI", fit="good" if best() != "words" else "no", why="The smaller one, slowly" if best() != "words" else "Needs 6 GB of memory. Words are matched instead."))
    can.append(dict(what="Characters and places", fit="good", why="Every style works" if name != "light" else "Every style works. Simple drawing is the quickest."))
    return dict(name=name, title=dict(strong="Strong computer", middle="Everyday computer", light="Light computer")[name], can=can, card=card, room=round(_room))


def best(home: Path | None = None) -> str:
    """The planner to suggest here: good, small or words. The bigger one is slow without a graphics card, unless it was already downloaded."""
    if machine() not in RUNNERS:
        return "words"
    gb = memory()
    have = home and (home / "models" / "director" / MODELS["good"]["file"]).is_file()
    return next((k for k, m in MODELS.items() if gb >= m["memory"] and (k != "good" or have or graphics())), "words")


def fit(kind: str) -> tuple[str, str]:
    """Is this model right for this computer? One word for the screen's colour, and the reason in plain words."""
    gb, need = memory(), MODELS[kind]["memory"]
    if machine() not in RUNNERS:
        return "no", "Can't run on this kind of computer"
    if gb < need:
        return "no", f"Needs {need} GB of memory. This computer has {gb:.0f} GB."
    if graphics():
        return "good", "Runs well on this computer"
    return ("slow", "Runs on this computer, but slowly, because it has no NVIDIA graphics card") if kind == "good" else ("good", "Runs on this computer without a graphics card")


# ------------------------------------------------------------------ what the model is asked
RULES = """You plan the pictures for an audiobook video. Read the numbered passages and decide what the viewer should see.

Places:
""" + "\n".join(f"{k}: {v}" for k, v in scenes.ABOUT.items()) + """

Rules:
- place: where the people physically are at that moment. Ignore places that are only mentioned, planned, compared or used as a figure of speech ("a sea of papers" is not the sea).
- People who watch something on a screen, through a camera or through a window are still in the room they watch from.
- A memory, dream or story told in detail is shown where it happens.
- where: name the exact spot in 2 to 6 words, from the text.
- time: use clues such as midnight, noon, breakfast, sunset, lamps or stars. If nothing tells you, keep the time before.
- weather: rain, snow and fog only when the text says so. embers means fire or battle smoke in the air. Otherwise clear.
- people: everyone the viewer would see, most important first, at most 3, by name. Use a short description like "the captain" when there is no name, and "narrator" for I or me. Include people who speak or are spoken to. Leave out people who are only talked about.
- doing: what the main person mostly does.
- mood: calm, warm (kind, loving, happy), sad, tense (danger, anger, fighting), eerie (strange, frightening) or grand (awe, triumph).
- show: up to 2 important things or creatures that are really there. Leave it empty if none fit.
- Start a new scene when the place or time changes, or when something new and important appears. Most passages need 1 to 4 scenes."""

_name = {"type": "string", "minLength": 1, "maxLength": 32}
_list = lambda item, most: {"type": "array", "maxItems": most, "items": item}
_obj = lambda **p: {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}


def plan_shape(count: int) -> dict:
    return _obj(scenes={"type": "array", "minItems": 1, "maxItems": min(5, count), "items": _obj(**{
        "from": {"type": "integer", "minimum": 1, "maximum": count}}, where={"type": "string", "maxLength": 48}, place={"enum": scenes.PLACES}, time={"enum": scenes.TIMES},
        weather={"enum": scenes.WEATHERS}, people=_list(_name, 3), doing={"enum": scenes.DOING}, mood={"enum": scenes.MOODS}, show=_list({"enum": scenes.THINGS}, 2))})


BOARD = """You are the film director of an audiobook video. For each numbered line, choose the one picture that shows what the voice is talking about at that moment.

First give elsewhere: one other place that the lines also describe while the people stay where they are. It can be what their screens or cameras show, what they see far away, or a memory or story they tell. Give "none" if there isn't one.
Then for each line:
- at: "here", or "elsewhere" when the line describes what is happening in that other place.
- see: the subject of the picture. Pick the object or creature when the line describes, touches or reveals it, even if the line only says "it". Pick the person who speaks, feels or acts. Pick "everyone" when they act together. Pick "the place" only when the line is about the surroundings.
- lens: normal; close for a strong feeling, a secret or an important detail; low for power, size or awe; high for small, lonely or lost; behind when somebody looks at or walks toward something. Change it often.
holding: what each person has in their hand, or nothing.

Example. Scene: guard hut (room, night). People here: narrator, Oskar.
[1] The hut was cold and the rain ran down the glass.
[2] Oskar pointed at the little camera screen. The gate was standing open.
[3] A wolf came through it, slowly, with its head down.
[4] It was the biggest I had ever seen.
[5] "Lock the door," said Oskar.
Answer: elsewhere forest. 1: here, the place, normal. 2: elsewhere, door, normal. 3: elsewhere, wolf, normal. 4: elsewhere, wolf, low. 5: here, Oskar, close."""


CAST = """You choose how the characters of a book look, so an artist can draw them the same way every time.
For each character give kind, outfit, colour (main colour of the clothes) and hair. Use what the text says. Where it says nothing, choose what fits the story's world and the character's role, and give different characters different colours.
outfit: cloak (traveller), armor (knight, warrior), robe (wizard, monk, priest, scholar), dress, suit (formal), casual (modern everyday), uniform (police, crew, modern soldier), spacesuit, rags (poor, prisoner), gentleman (old-fashioned wealthy clothes and top hat, 1800s), doctor (white coat, scientist), worker (builder, engineer), cowboy, pirate, ninja (assassin, thief), chef, barbarian (viking, hunter).
kind: man, woman, boy or girl for every human. robot for machines. creature only for a non-human being such as an orc, an alien or a talking animal."""


NOBODY = "Some names are not characters but places, ships, groups or things. For those the kind is nobody."


def beats(items: list[dict], first: int, end: int) -> list[dict]:
    """Spoken lines joined into shots of about five seconds. Each keeps the number of the line it starts on."""
    out: list[dict] = []
    for i in range(first, end):
        x = items[i]
        fresh = out and x["start"] - items[out[-1]["line"]]["start"] >= BEAT
        if not out or fresh:
            out.append(dict(line=i, text=x["text"]))
        else:
            out[-1]["text"] += " " + x["text"]
    return out


_wet = re.compile(r"\b(?:seabed|sea ?floor|underwater|submersible|bottom of the (?:sea|ocean)|divers?)\b", re.I)


_simile = re.compile(r"\b(?:as \w+ as|like|size of|as if) (?:an?|the|some) (?:[\w-]+ )?[\w-]+", re.I)   # "as tall as a tree" shows no tree
_absent = re.compile(r"\b(?:no|not an?|never an?|without(?: an?| any)?|nor an?|isn['’]t an?|wasn['’]t an?) (?:[\w-]+ )?[\w-]+", re.I)   # "No dogs barked" shows no dog
_END = r"(?:s|es|y|ies|on|ion|ions|ing|ed|['’]s)?\b"


def things_in(text: str, wet: bool = False) -> list[str]:
    """What the words name. In a story under the sea, "the robot" and its claw are the diving kind."""
    text = _absent.sub(" ", _simile.sub(" ", text))
    found = [t for t in scenes.THINGS if re.search(rf"\b(?:{_named[t]}){_END}", text, re.I)]
    if "submarine" in found and not wet and not re.search(r"\b(?:submarine|submersible|rov|bathyscaphe)", text, re.I):
        found.remove("submarine")
    return [t for t in found if not (t in ("robot", "machine") and "submarine" in found)]


def board_shape(rows: list[dict], people: list[str], before: list[str], wet: bool = False, opening: bool = False) -> dict:
    """Every line may only show people who are there and things that its words, or the lines just before, really name."""
    shape: dict = {"elsewhere": {"enum": ["none", *scenes.PLACES]}}
    recent = [before]
    if people:
        words = " ".join(r["text"] for r in rows)
        carry = [h for h in scenes.HOLDS if re.search(rf"\b(?:{_carried[h]})", words, re.I)]
        if carry:
            shape["holding"] = _obj(**{n: {"enum": ["nothing", *carry]} for n in people})
    for i, r in enumerate(rows, 1):
        now = things_in(r["text"], wet)
        see = [*now, *(t for old in recent[::-1] for t in old if t != "table"), *people, *(["everyone"] if len(people) > 1 else [])]
        if len(see) < 2 or opening and i == 1 or i % 4 == 0:   # small models hide behind a view of the whole place
            see.append("the place")
        shape[str(i)] = _obj(at={"enum": ["here", "elsewhere"]}, see={"enum": list(dict.fromkeys(see))}, lens={"enum": scenes.LENSES if people else ["normal", "close", "low", "high"]})
        recent = [*recent, now][-3:]
    return _obj(**shape)


def _cast_shape(names: list[str], doubt: bool = False) -> dict:
    look = _obj(kind={"enum": [*scenes.KINDS, "nobody"] if doubt else scenes.KINDS}, outfit={"enum": scenes.OUTFITS}, colour={"enum": scenes.COLOURS}, hair={"enum": scenes.HAIR})
    return _obj(**{n: look for n in names})


def _die_with_us(proc: subprocess.Popen):
    """Windows only: if the app is killed or crashes, Windows closes the model too."""
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):                           # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("a", ctypes.c_int64 * 2), ("flags", wintypes.DWORD), ("b", ctypes.c_size_t * 2), ("c", wintypes.DWORD), ("d", ctypes.c_size_t),
                    ("e", wintypes.DWORD * 2), ("f", ctypes.c_uint64 * 6), ("g", ctypes.c_size_t * 4)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k.CreateJobObjectW(None, None)
    limits = Limits(flags=0x2000)                             # close the program when the last handle, ours, goes away
    if not (job and k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)) and k.AssignProcessToJobObject(job, int(proc._handle))):
        raise ctypes.WinError(ctypes.get_last_error())
    return job


class Director:
    """Starts the model when it is needed and lets it sleep when it isn't."""

    def __init__(self, home: Path):
        self.dir = home / "models" / "director"
        self.proc: subprocess.Popen | None = None
        self.kind, self.url, self.key = None, "", ""
        self.lock = threading.RLock()
        atexit.register(self.stop)

    # ---- files
    @property
    def own(self) -> dict | None:
        """A text model the person already had, used where it is."""
        return Choices(self.dir.parent.parent).reader

    def installed(self, kind: str) -> bool:
        if kind == "own":
            return bool(self.own)
        m = MODELS[kind]
        path = self.dir / m["file"]
        return path.is_file() and path.stat().st_size == m["size"]

    def forget(self):
        self.stop()
        shutil.rmtree(self.dir, ignore_errors=True)
        if any(self.dir.glob("*.gguf")):
            raise DirectorError("The scene AI is still in use. Close Hog Studio, open it again and retry.")

    def _runner(self, progress, cancelled) -> Path:
        name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
        folder = self.dir / f"llama-{LLAMA}"
        if found := next(folder.rglob(name), None):
            return found
        asset, sha, size = RUNNERS[machine()]
        packed, fresh = self.dir / asset, self.dir / "unpacking"
        download(_FROM + asset, packed, sha, size, progress, "the AI runner", cancelled)
        shutil.rmtree(fresh, ignore_errors=True)
        if asset.endswith(".zip"):
            with zipfile.ZipFile(packed) as z:
                z.extractall(fresh)
        else:
            with tarfile.open(packed) as t:
                t.extractall(fresh, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(fresh)
        shutil.rmtree(folder, ignore_errors=True)
        fresh.replace(folder)
        packed.unlink()
        return next(folder.rglob(name))

    def _model(self, kind: str, progress, cancelled):
        m = MODELS[kind]
        if not self.installed(kind):
            download(m["url"], self.dir / m["file"], m["sha"], m["size"], progress, f"the scene AI, {m['name']}", cancelled)

    def fetch(self, kind: str, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        """Download everything now, instead of when it is first needed."""
        first = 0 if next((self.dir / f"llama-{LLAMA}").rglob("llama-server*"), None) else RUNNERS[machine()][2]
        total = first + (0 if kind == "own" or self.installed(kind) else MODELS[kind]["size"])
        if total:
            room(self.dir, total, "the scene AI")
        self._runner(together(progress, 0, total), cancelled)
        if kind != "own":
            self._model(kind, together(progress, first, total), cancelled)

    def trial(self, kind: str, progress=lambda text, part=None, **more: None, cancelled=lambda: False) -> bool:
        """Can this model do the job? Three tiny stories whose places are plain to a reader."""
        self.load(kind, progress, cancelled)
        right = 0
        for i, (text, place) in enumerate(TRIAL):
            progress(f"Testing your AI model, story {i + 1} of {len(TRIAL)}", i / len(TRIAL))
            try:
                right += self.ask(RULES, f"A story\n\n[1] {text}", plan_shape(1), 700, cancelled)["scenes"][0]["place"] in place
            except DirectorError:
                pass
        return right >= 2

    # ---- running
    def load(self, kind: str, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        with self.lock:
            own = self.own if kind == "own" else None
            if kind == "own" and not own:
                raise DirectorError("Your own AI model has been moved or deleted. Choose another one under Voices and AI.")
            if self.proc and self.proc.poll() is None and self.kind == (own["path"] if own else kind):
                return
            self.stop()
            self._sweep()
            if machine() not in RUNNERS:
                raise DirectorError("The scene AI can't run on this computer. Choose word matching instead.")
            exe = self._runner(progress, cancelled)
            if not own:
                self._model(kind, progress, cancelled)
            model = Path(own["path"]) if own else self.dir / MODELS[kind]["file"]
            progress("Starting the scene AI", None)
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            self.key, self.url, self.kind = secrets.token_hex(16), f"http://127.0.0.1:{port}", own["path"] if own else kind
            log = open(self.dir / "llama.log", "wb")
            self.proc = subprocess.Popen(
                [str(exe), "-m", str(model), "--host", "127.0.0.1", "--port", str(port), "--no-webui",
                 "-c", "8192", "-np", "1", "--cache-ram", "0", "--sleep-idle-seconds", "90"],
                env={**os.environ, "LLAMA_API_KEY": self.key}, stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=exe.parent,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            log.close()
            if sys.platform == "win32":
                try:
                    self.job = _die_with_us(self.proc)
                except OSError as e:
                    print(f"The scene AI may stay open if the app crashes ({e}).")
            else:
                self._note.write_text(str(self.proc.pid))
            end = time.monotonic() + 240
            while time.monotonic() < end:
                if cancelled():
                    self.stop()
                    from .library import Cancelled
                    raise Cancelled
                if self.proc.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(self.url + "/health", timeout=5) as r:
                        if r.status == 200:
                            return
                except OSError:
                    pass
                time.sleep(.4)
            self.stop()
            raise DirectorError("Your own AI model could not start. The studio can't run every kind. Choose another one under Voices and AI." if own else "The scene AI could not start. This computer may not have enough free memory. Choose the smaller one, or word matching.")

    @property
    def _note(self) -> Path:
        return self.dir / "running.txt"

    def _sweep(self):
        """Mac and Linux: close a model left behind by a crash."""
        if sys.platform == "win32" or not self._note.exists():
            return
        try:
            pid = int(self._note.read_text())
            command = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
            if str(self.dir) in command and "llama-server" in command:
                os.kill(pid, 15)
        except (ValueError, OSError):
            pass
        self._note.unlink(missing_ok=True)

    def stop(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(10)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(10)
            if self.proc:
                self._note.unlink(missing_ok=True)
            self.proc = None

    def ask(self, system: str, text: str, shape: dict, room: int, cancelled=lambda: False) -> dict:
        body = dict(messages=[dict(role="system", content=system), dict(role="user", content=text)], temperature=0, max_tokens=room, seed=1,
                    cache_prompt=True, chat_template_kwargs=dict(enable_thinking=False),
                    response_format=dict(type="json_schema", json_schema=dict(name="answer", schema=shape, strict=True)))
        request = urllib.request.Request(self.url + "/v1/chat/completions", json.dumps(body).encode(),
                                         {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
        box: dict = {}

        def go():
            try:
                with urllib.request.urlopen(request, timeout=1800) as r:
                    box["got"] = json.load(r)
            except Exception as e:                            # handed to the waiting thread below
                box["bad"] = e
        worker = threading.Thread(target=go, daemon=True)
        worker.start()
        while worker.is_alive():                              # so Stop works in the middle of an answer
            worker.join(.3)
            if cancelled():
                self.stop()
                from .library import Cancelled
                raise Cancelled
        if "bad" in box:
            raise DirectorError(f"The scene AI stopped answering. Try again, or choose word matching. ({box['bad']})")
        try:
            return json.loads(box["got"]["choices"][0]["message"]["content"])
        except (KeyError, IndexError, ValueError) as e:
            raise OddAnswer("The scene AI gave an answer that could not be used.") from e

    # ---- planning
    def plan(self, items: list[dict], known: dict[str, dict], progress=lambda text, part=None, **more: None, cancelled=lambda: False, title: str = "", story: dict | None = None) -> tuple[list[dict], dict[str, dict]]:
        """Read a chapter's lines, knowing who is in the book. The brief is left out of these questions on purpose: told that a book is
        about a drillship, the model moved a whole night in its control room to a sunny deck. It only checks the answers and helps with clothes. Gives scenes, each starting at a line number, and the looks of everybody in them."""
        parts, out, told, teller = passages(items), [], [], teller_name(items)
        last: dict | None = None
        for i, window in enumerate(parts):
            progress(f"Reading the story, part {i + 1} of {len(parts)}", i / (len(parts) + 1))
            before = f"\nJust before this: {last['where']} ({last['place']}, {last['time']}), with {', '.join(last['people']) or 'nobody'}." if last else ""
            people = f"\nPeople already named: {', '.join(list(known)[-24:] + told[-12:])}." if known or told else ""
            text = "\n".join(f"[{n}] {p['text']}" for n, p in enumerate(window, 1))
            got = self.ask(RULES, f"{title}{before}{people}\n\n{text}", plan_shape(len(window)), 1100, cancelled)["scenes"]
            for s in tidy(got, window, last):
                s["people"] = list(dict.fromkeys("narrator" if n in teller else n for n in (same_person(n, [*known, *told]) for n in s["people"])))
                out.append(s)
                last = s
                told += [n for n in s["people"] if n not in known and n not in told]
        for k, s in enumerate(out):
            words = " ".join(x["text"] for x in items[s["line"]:out[k + 1]["line"] if k + 1 < len(out) else len(items)])
            s["place"] = brief.fits(s["place"], story, bool(_NOW.search(words)))
        out = joined(out, items)
        self.board(out, items, progress, cancelled)
        looks = {}
        for i in range(0, len(told), 8):
            progress("Choosing how the characters look", len(parts) / (len(parts) + 1))
            some = told[i:i + 8]
            notes = "\n".join(f"{n}: {mentions(n, items)}" for n in some)
            sample = " ".join(x["text"] for x in items[1:9])[:900]
            got = self.ask(CAST, f"{brief.line(story) + chr(10) if story else ''}How the chapter starts: {sample}\n\nWhat it says about each character:\n{notes}", _cast_shape(some), 90 * len(some) + 60, cancelled)
            looks.update({n: believable(n, got[n], items) for n in some if n in got})
        return out, dressed(looks, {s["place"] for s in out}, items, story, known)

    def study(self, chapters: list[list[str]], title: str, progress=lambda text, part=None, **more: None, cancelled=lambda: False) -> dict:
        """The first reading: the kind of story, from its opening and pieces of later chapters."""
        progress("Finding out what kind of story this is", None)
        return brief.honest(brief.check(self.ask(brief.BRIEF, f"{title}\n\n{brief.pieces(chapters)}", brief.shape(), 220, cancelled)), chapters)

    def meet(self, chapters: list[list[str]], story: dict | None, progress=lambda text, part=None, **more: None, cancelled=lambda: False) -> dict[str, dict]:
        """The second reading: how the main characters look, from everything the whole book says about them."""
        names, items = brief.people(chapters), [dict(text=p) for c in chapters for p in c]
        teller = brief.teller(chapters)
        if teller:
            names = ["narrator", *names]
        looks: dict[str, dict] = {}
        for i in range(0, len(names), 6):
            some = names[i:i + 6]
            progress("Meeting the main characters", i / len(names))
            notes = "\n".join(f"{n}: {mentions(n, [dict(text='')] + items, 420) if n == 'narrator' else brief.said_of(n, chapters)}" for n in some)
            got = self.ask(CAST + "\n" + NOBODY, f"{brief.line(story)}\n\nWhat the book says about each name:\n{notes}", _cast_shape(some, True), 90 * len(some) + 60, cancelled)
            looks.update({n: believable(n, got[n], items) for n in some if got.get(n, {}).get("kind", "nobody") != "nobody"})
        plain = lambda n: ("black", "brown", "brown", "black", "blond", "brown", "black", "red")[int(hashlib.sha256(n.lower().encode()).hexdigest()[:6], 16) % 8]
        return dressed(brief.settle(looks, chapters, plain), set(), items, story)


    def board(self, plan: list[dict], items: list[dict], progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        """The last reading: a camera shot for every few seconds of the chapter, kept with its scene."""
        jobs, wet = [], bool(_wet.search(" ".join(x["text"] for x in items)))
        for k, s in enumerate(plan):
            rows = beats(items, s["line"], plan[k + 1]["line"] if k + 1 < len(plan) else len(items))
            s["beats"], s["holding"] = [], {}
            jobs += [(s, rows[i:i + 10]) for i in range(0, len(rows), 10)]
        near: list[str] = []
        for n, (s, rows) in enumerate(jobs):
            progress(f"Choosing the camera shots, part {n + 1} of {len(jobs)}", n / len(jobs))
            shape = board_shape(rows, s["people"], near, wet, not s["beats"])
            told = "\n".join(f"[{i}] {r['text']}" for i, r in enumerate(rows, 1))
            got = self.ask(BOARD, f"Scene: {s['where']} ({s['place']}, {s['time']}). People here: {', '.join(s['people']) or 'nobody'}.\n\n{told}", shape, 50 * len(rows) + 120, cancelled)
            s["holding"].update({n: h for n, h in got.get("holding", {}).items() if h != "nothing" and in_hand(h, " ".join(r["text"] for r in rows))})
            if len(s["people"]) == 1 and not s["holding"]:         # she lifted the lantern, and nobody else is there
                words = " ".join(r["text"] for r in rows)
                s["holding"] = {s["people"][0]: h for h in scenes.HOLDS if in_hand(h, words)}
            s["beats"] += steady([{**got[str(i)], "line": r["line"], "text": r["text"]} for i, r in enumerate(rows, 1)], s, got["elsewhere"], wet)
            near = things_in(rows[-1]["text"], wet)
        chapter = " ".join(x["text"] for x in items)
        for s in plan:
            breathe(s["beats"], s, chapter, wet)


# ------------------------------------------------------------------ helpers, all plain rules
_carried = {"lantern": "lantern", "torch": "torch", "sword": "sword|blade|sabre|saber|katana", "staff": "staff|wand|walking stick|cane", "book": "book|tome|diary|journal|scroll|notebook",
            "cup": "cup|mug|coffee|tea|glass of|goblet|tankard", "phone": "phone|cell ?phone|mobile", "gun": "gun|pistol|rifle|revolver|shotgun|musket", "letter": "letter|envelope|note\\b|telegram", "bag": "bag|pack\\b|backpack|suitcase|satchel|basket"}
_dark = re.compile(r"\b(?:every window (?:was )?dark|windows (?:were |was |all |stood )*(?:dark|black|unlit)|no lights?\b(?! years)|lights (?:were|went|had gone|are) (?:all )?(?:out|off)|unlit|(?:power|electricity) (?:was|went|had gone) (?:out|off)|blackout|pitch[- ]black)", re.I)


_moves = {"fight": r"fighting|fought|punch|kick|attack|struck|slash|stab|parr(?:y|ied)|swung (?:at|his|her|the)|lunge|battle|shot at|charged", "walk": r"walk|stepp?ed|steps|stroll|march|climb|wander|trudg|path|road|follow|paced|travel|journey|set off|strode|crept",
          "run": r"\bran\b|\brun(?:s|ning)?\b|chas|fled|flee|sprint|rush|raced|bolted", "kneel": r"kneel|knelt|knees|bow(?:ed|ing) (?:down|low)|crouch|pray", "lie": r"lay\b|lying|asleep|slept|unconscious|collapsed|in bed",
          "sit": r"\bsat\b|\bsit(?:s|ting)?\b|chair|seat|bench|stool|desk", "magic": r"magic|spell|chant|conjur|summon|cast\b|glowing hand|mana|enchant|ritual"}
_quote = re.compile(r"[“\"][^”\"]*[”\"]")


def pose(text: str, base: str, crowd: bool, small: bool = False) -> str:
    """What people do in one shot. Small models see fights everywhere, so an action needs a word that means it."""
    told = _quote.sub(" ", text)
    if small and base in ("walk", "run"):
        base = "stand"
    for k in ("fight", "run", "magic", "kneel", "walk"):
        if k == base or k in ("fight", "run", "magic", "kneel") and base not in ("sit", "lie"):
            if re.search(_moves[k], told, re.I) and not (small and k in ("walk", "run")):
                return k
    if base in ("sit", "lie"):
        return base
    return "talk" if crowd and _quote.search(text) else base if base == "walk" else "stand"


def who(text: str, see: str, people: list[str], before: str | None = None) -> str:
    """The person a line is about: the one it names, or the storyteller when it only says I."""
    told, short = _quote.sub(" ", text), {n: next((w for w in re.findall(r"\w+", n) if len(w) > 2 and w.lower() not in ("the", "old", "young", "captain", "doctor", "lord", "lady", "mrs")), n) for n in people}
    named = [n for n in people if n != "narrator" and re.search(rf"\b{re.escape(short[n])}\b", told)]
    if named and see not in named:
        return named[0]
    if before in people and before != "narrator" and re.match(r"\s*(?:He|She|His|Her)\b", text):
        return before                                         # still talking about the same person
    if not named and "narrator" in people and re.search(r"\b(?:I|[Mm]y|[Mm]e)\b", told):
        return "narrator"
    return see


# Too big for a small room, so a picture of one is a picture of somewhere else.
_BIG = {"dragon", "aircraft", "spaceship", "tower", "train", "giant", "carriage", "car", "boat", "tent", "glow", "eye", "wave", "sea_monster", "submarine", "hook", "pillar", "campfire", "tree", "horse", "cow", "deer", "gravestone"}
_SUNK = {"submarine", "pillar", "hook", "glow", "eye", "sea_monster", "monster", "snake", "chest", "treasure", "statue", "skeleton", "crystal", "ghost", "portal"}   # what can be on a sea floor
_SMALL_PLACES = {"room", "tavern", "home", "office", "school", "hospital", "vehicle", "spaceship", "dungeon", "control_room"}


def subject(text: str, wet: bool, before: str | None) -> str | None:
    """The thing a line is plainly about: The hook swung over the wall. It had a point. A person in the line, or talk, leaves the choice to the model."""
    if text.lstrip()[:1] in "“\"":
        return None
    told = _quote.sub(" ", text)
    things = [t for t in things_in(told, wet) if t not in ("crowd", "soldiers", "machine", "table", "map", "food", "door")]
    for t in things:
        if re.search(rf"(?:^|[.!?,;] )(?:and |then |but )?(?:(?:The|A|An|One|There (?:was|were|is)(?: an?| the)?|It(?: was|’s|'s) (?:an?|the)|It(?: was|’s|'s)) )?(?:[\w’'-]+ ){{0,2}}?(?:{_named[t]}){_END}", _simile.sub(" ", told).strip(), re.I):
            return t
    if before in scenes.THINGS and re.match(r"\s*(?:It|Its|Behind it|Under it)\b(?!(?:’s| was| is) (?:for|what|a rule|painted|cold|dark|late|night|morning|raining|quiet|over|time|like|hard|only|not|only|half|a (?:long|good|bad|nice)|[A-Z])| took| goes| felt)", told):
        return before
    return None


_watched = re.compile(r"\b(?:screens?|cameras?|sea ?floor|seabed|the mud|the bottom|the snow|the water|ridge)\b", re.I)


def in_hand(what: str, text: str) -> bool:
    """Somebody really holds it: "lifted the lantern", "came back with a coffee", not "I'll make some calls"."""
    return bool(re.search(rf"\b(?:with|held|holding|hold|carr(?:y|ied|ying)|lift(?:ed|ing)?|gripp?(?:ed|ing)|took|picked up|raised|drew|clutch(?:ed|ing)|swung|swinging|reached for|poured|drank)\b(?: [\w’'-]+){{0,3}} (?:{_carried[what]})(?! calls?)", text, re.I))


_then = re.compile(r"\b(?:when I was|I was (?:\w+[ -]){1,3}(?:years? old|a (?:girl|boy|child|kid)|little)|years ago|as a (?:child|girl|boy|kid)|I (?:still )?remember(?:ed)?|I had a (?:brother|sister|dog|friend)|we used to|I used to|back home)\b", re.I)


def remembered(text: str, here: str, now: bool) -> str | None:
    """The place somebody is remembering, when the line names one: "I was nine. I stood in my uncle's kitchen"."""
    told = _quote.sub(" ", text)
    if not _then.search(told):
        return None
    after = re.sub(r"\bhall(?:way)?\b", " ", _simile.sub(" ", told[_then.search(told).start():]), flags=re.I)   # a hall at home isn't a throne room
    if re.search(r"\b(?:shared a (?:room|bed)|(?:my|our|her|his) (?:bed|room|house|kitchen))\b", after, re.I):
        after += " room room"
    count = {p: len(scenes.names(p, after)) for p in scenes.PLACES if p not in (here, "void", "space", "spaceship", "control_room", "battlefield")}
    best = max(count, key=count.get)
    if not count[best]:
        return None
    return "home" if best == "room" and now and here != "home" else best


# What stands outside a room, for the shot every film uses to let a long indoor scene breathe.
_OUTSIDE = {"room": "village", "tavern": "village", "home": "city", "office": "city", "school": "city", "hospital": "city", "hall": "castle", "dungeon": "castle", "spaceship": "space"}
_afloat = re.compile(r"\b(?:drill ?ships?|on board|aboard|the ship|her deck|crew|captain|submarine|vessel|offshore|the rig|tanker|trawler)\b", re.I)


def outside(place: str, chapter: str) -> str | None:
    if place in ("control_room", "vehicle"):
        return "sea" if place == "control_room" and len(_afloat.findall(chapter)) > 1 and re.search(r"\b(?:sea|ocean|coast|miles off|waves)\b", chapter, re.I) else None
    return _OUTSIDE.get(place)


# Small enough to be picked out in a room when a line names it.
_INSERTS = [t for t in scenes.THINGS if t in ("cup", "phone", "gun", "letter", "key", "book", "map", "lantern", "boots", "bag", "food", "crystal", "sword", "flowers", "computer")]
_looking = re.compile(r"\b(?:the (?:bottom|seabed|sea ?floor|mud|snow|sling|wire|post)|camera|came up|the picture|in the headlights)\b", re.I)


def breathe(shots: list[dict], s: dict, chapter: str, wet: bool = False) -> None:
    """Give every shot in a room something else to show, for when the scene has watched faces for too long: what the line
    names, what they are watching, and last a look outside. `scenes.vary` counts the finished shots and picks."""
    out = outside(s["place"], chapter)
    for b in shots:
        told, aside = _quote.sub(" ", b.pop("text", "")), []
        if b.get("place") or b["see"] in scenes.THINGS:
            continue
        near = things_in(told, wet)
        if "food" in near and "cup" in near:
            near.remove("food")                               # tea is a cup, not a meal
        aside += [dict(see=t) for t in _INSERTS if t in near and not re.search(rf"\b(?:{_named[t]})s? (?:calls?|game)\b", told, re.I)]
        if wet and s["place"] != "underwater" and (_looking.search(told) or re.search(r"\b(?:post|claw|sling)\b", told)):
            sunk = next((t for t in near if t in _SUNK), "place")
            aside.append(dict(see=sunk, place="underwater"))
        if out:
            aside.append(dict(see="place", place=out, outside=True))
        if aside:
            b["aside"] = aside


def steady(rows: list[dict], s: dict, elsewhere: str, wet: bool = False) -> list[dict]:
    """Rules of thumb a director would keep: show a new place first, show who a line is about, and don't repeat the same picture."""
    out, people, first = [], s["people"], not s.get("beats")
    everything = " ".join(b["text"] for b in rows)
    if wet and s["place"] != "underwater":                     # what the diving robot sees is the sea floor, not the beach
        elsewhere = "underwater" if elsewhere in ("none", "sea", "ship_deck") or not scenes.names_place(elsewhere, everything) else elsewhere
    elif elsewhere != "none" and not scenes.names_place(elsewhere, everything):
        elsewhere = "none"                                    # the words never mention such a place
    base = s["doing"] if s["doing"] in ("stand", "talk") or re.search(_moves[s["doing"]], everything, re.I) else "stand"
    for i, b in enumerate(rows):
        see = "place" if b["see"] == "the place" else b["see"]
        told = [*s.get("beats", []), *out]
        last = told[-1] if told else {}
        topic = next((x["see"] for x in told[:-6:-1] if x["see"] in _BIG), last.get("see"))
        spoken = next((x["see"] for x in told[:-4:-1] if x["see"] in people and x["see"] != "narrator"), None)
        if about := subject(b["text"], wet, topic):
            see = about
        away = elsewhere if (b["at"] == "elsewhere" or see == last.get("see") and last.get("place")) and elsewhere not in ("none", s["place"]) else None
        if see in _BIG and s["place"] in _SMALL_PLACES:
            away = elsewhere if elsewhere not in ("none", s["place"], *_SMALL_PLACES) else "underwater" if wet else next((x["place"] for x in [*out[::-1], *s.get("beats", [])[::-1]] if x.get("place")), None)
            if not away:
                see = "everyone" if len(people) > 1 else people[0] if people else "place"
        if not away and elsewhere not in ("none", s["place"]) and see in ("narrator", "everyone") and not _quote.search(b["text"]) and (
                scenes.names_place(elsewhere, b["text"]) or wet and _watched.search(b["text"])) and not any(re.search(rf"\b{re.escape(n.split()[0])}\b", b["text"]) for n in people if n != "narrator"):
            see, away = "place", elsewhere                    # show what they see, not them seeing it
        if away and see in (*people, "everyone"):
            named = [t for t in things_in(b["text"], wet) if t not in ("crowd", "soldiers")]
            if see != "everyone" and (_quote.search(b["text"]) or not named):
                away = None                                   # a person from here is speaking or acting here
            else:
                see = named[0] if named else "place"
        if (away or s["place"]) == "underwater" and see in scenes.THINGS and see not in _SUNK:
            see, away = people[0] if people else "place", None  # no tables on the sea floor
        run = [x["see"] for x in [*s.get("beats", []), *out][-2:]]
        if see in people:
            see = who(b["text"], see, people, spoken)
            if run == [see, see] and not _quote.search(b["text"]):   # three times the same face is dull
                if elsewhere not in ("none", s["place"]) and re.search(r"\b(?:screen|camera|picture|window|watch|saw|see|look)", b["text"], re.I):
                    see, away = "place", elsewhere
                else:
                    see = "everyone" if len(people) > 1 else "place"
        young = False
        if s["place"] != "underwater" and (then := remembered(b["text"], s["place"], bool(_NOW.search(everything)))):
            see, away, young = "place", then, True
        elif last.get("young") and last.get("held", 0) < 2 and not _quote.search(b["text"]) and re.match(r"\s*(?:He|She|We|They|It|And|Then|Every)\b", b["text"]) and not who(b["text"], "", people):
            see, away, young = "place", last["place"], True   # the memory goes on
        if first and i == 0 and not away and not about:
            see = "place"
        row = dict(line=b["line"], text=b["text"], see=see, lens=b["lens"], doing=pose(b["text"], base, len(people) > 1, s["place"] in _SMALL_PLACES))
        if see in ("place", "everyone") and row["lens"] in ("behind", "close"):
            row["lens"] = "normal"
        if away:
            row["place"] = away
        if young:
            row.update(young=True, held=last.get("held", 0) + 1 if last.get("young") else 1, lens="normal" if not last.get("young") else "low")
        if _quote.search(b["text"]):
            row["talks"] = True
        if out and all(out[-1].get(k) == row.get(k) for k in ("see", "lens", "place")):
            swap = {"normal": "close", "close": "normal", "low": "normal", "high": "normal", "behind": "close"} if see not in ("place", "everyone") else {"normal": "high", "high": "normal", "low": "normal"}
            row["lens"] = swap[row["lens"]]
        out.append(row)
    return out


_space = re.compile(r"\b(?:space(?:ship|craft|suit|station|port)?|planets?|orbit\w*|galax\w+|starships?|asteroids?|hyperspace|airlocks?|submarines?|aliens?|astronauts?|moon base)\b", re.I)


def joined(plan: list[dict], items: list[dict]) -> list[dict]:
    """One scene for each stay in a place, so the camera can plan it as a whole. A cabin of screens is only a spaceship in a story about space."""
    near, out = bool(_space.search(" ".join(x["text"] for x in items))), []
    wet = bool(_wet.search(" ".join(x["text"] for x in items)))
    for k, s in enumerate(plan):
        if wet and "robot" in s["show"]:
            s["show"] = [t for t in s["show"] if t != "robot"]   # it is down there, not in the cabin
        if s["place"] == "spaceship" and not near:
            s["place"] = "control_room"
        old = out[-1] if out else None
        text = _quote.sub(" ", " ".join(x["text"] for x in items[s["line"]:plan[k + 1]["line"] if k + 1 < len(plan) else len(items)]))
        if not s["people"] and old and "narrator" in old["people"] and re.search(r"\bI\b", text):
            s["people"] = list(old["people"])                 # the storyteller is there, even when the model saw nobody
        if s["place"] == "underwater" and s["people"] and not re.search(r"\b(?:swam|swim\w*|div(?:e|es|ed|ing|ers?)|dove|drown\w*|wetsuit|held (?:his|her|my|their) breath|mermaid|gills)\b", text, re.I):
            cabin = next((x for x in [*out[::-1], *plan] if x["people"] and x["place"] != "underwater"), None)   # they watch the sea floor, they don't stand on it
            s.update(place=(cabin or {"place": "control_room"})["place"], where=(cabin or s)["where"])
        elif old and s["place"] != old["place"] and set(s["people"]) & set(old["people"]):
            start, spot_name = " ".join(text.split()[:140]), (re.findall(r"[a-z]{4,}", s["where"].lower()) or [""])[-1]
            if not scenes.names_place(s["place"], start) and not re.search(rf"\b{re.escape(spot_name)}", start, re.I):
                s.update(place=old["place"], where=old["where"], time=old["time"], weather=old["weather"])   # nothing in the text says that they left
        if old and bool(old["people"]) == bool(s["people"]) and all(old[k] == s[k] for k in ("place", "time", "weather")) and old.get("lights") == s.get("lights") and len(set(old["people"]) | set(s["people"])) <= scenes.MOST_PEOPLE:
            old["people"] += [n for n in s["people"] if n not in old["people"]]
            old["show"] = list(dict.fromkeys([*old["show"], *s["show"]]))[:2]
        else:
            out.append(s)
    return out


def passages(items: list[dict]) -> list[list[dict]]:
    """Lines joined into short numbered passages, then grouped into windows the model reads one at a time."""
    rows: list[dict] = []
    fresh = True
    for i, x in enumerate(items):
        if i == 0:                                            # the spoken chapter title
            continue
        if fresh or rows[-1]["para"] != x["para"] or len(rows[-1]["text"].split()) > 90:
            rows.append(dict(para=x["para"], line=i, text=x["text"], fresh=fresh))
        else:
            rows[-1]["text"] += " " + x["text"]
        fresh = bool(x.get("brk"))
    joined: list[dict] = []                                   # short lines of talk read better together, and cost less
    for r in rows:
        if joined and not r["fresh"] and len(joined[-1]["text"].split()) + len(r["text"].split()) < 45:
            joined[-1]["text"] += " " + r["text"]
        else:
            joined.append(dict(r))
    out: list[list[dict]] = []
    count = 0
    for r in joined:
        words = len(r["text"].split())
        if not out or count + words > WINDOW or r["fresh"] and count > WINDOW * .6:
            out.append([])
            count = 0
        out[-1].append(r)
        count += words
    if len(out) > 1 and sum(len(r["text"].split()) for r in out[-1]) < 120:
        out[-2] += out.pop()
    return out


_said = {"rain": r"rain|storm|drizzl|downpour|thunder|sleet|soaked", "snow": r"snow|blizzard|sleet|flurr", "fog": r"fog|mist|haze|murk|smog|steam",
         "embers": r"fire|flame|burn|smoke|ash|ember|blaze|battle|cannon|explo|siege|bomb"}


# Words that show a thing is really in the text. Small models like to add props of their own.
_named = {
    "dragon": "dragon|wyrm|wyvern|drake", "wolf": "wol(?:f|ves)|warg|coyote", "horse": "horse|mare|stallion|steed|pony|mount|rode|riding|saddle", "dog": "dog|hound|pupp|terrier|mastiff",
    "fox": "fox|vixen", "deer": "deer|stag|doe|elk|moose|reindeer", "cow": "cow|bull|ox|oxen|cattle|calf", "donkey": "donkey|mule|ass|burro",
    "cat": "cat|kitten|lion|tiger|panther", "bear": "bear", "bird": "bird|crow|raven|hawk|eagle|gull|geese|owl|swallow", "snake": "snake|serpent|viper|cobra", "spider": "spider|arachn",
    "monster": "monster|beast|creature|demon|fiend|troll|ogre|abominat|horror", "ghost": "ghost|spirit|phantom|spect(?:re|er)|wraith|apparition", "skeleton": "skeleton|skelet|bones|undead|lich",
    "robot": "robot|android|droid|drone|automaton|mech|martian|machine", "giant": "giant|titan|colossus|troll|ogre", "crowd": "crowd|people|mob|audience|throng|villagers|guests|everyone|dozens|hundreds|market|packed|students",
    "soldiers": "soldier|army|troops|guards|legion|regiment|squad|men|warriors|knights|marines", "boat": "boat|canoe|raft|ship|vessel|gondola|dinghy", "carriage": "carriage|wagon|cart|coach|cab|chaise",
    "car": "car|truck|taxi|van|jeep|automobile|sedan", "train": "train|locomotive|railway|tram", "aircraft": "plane|aircraft|jet|helicopter|airship|bomber", "spaceship": "ship|lander|shuttle|spacecraft|starship|pod|cylinder|saucer",
    "tent": "tent|pavilion|camp", "campfire": "campfire|bonfire|camp ?fire|fire", "statue": "statue|sculpture|idol|carved|monument", "throne": "throne", "altar": "altar|shrine", "chest": "chest|trunk|strongbox|casket",
    "treasure": "treasure|gold coins|pile of gold|coins|jewels|hoard|gems", "book": "book|tome|diary|journal|scroll|grimoire|manuscript|novel", "cauldron": "cauldron|kettle|potion|brew", "portal": "portal|gate|rift|gateway|doorway of",
    "magic_circle": "circle|rune|sigil|ritual|summon|pentagram|formation|array", "gravestone": "grave|headstone|tomb", "sword": "sword|blade|sabre|saber|katana|rapier", "table": "table|desk|counter|bench",
    "bed": "bed|mattress|cot|bunk|pillow", "computer": "computer|laptop|monitor|screen|console|keyboard|terminal", "flowers": "flower|roses|(?<=a )rose|(?<=red )rose|lil(?:y|ies)|daisy|daisies|blossom|petal|popp", "tree": "tree|oak|elm|willow|pine",
    "crystal": "crystal|gem|orb", "cage": "cage|bars|cell", "door": "door|gate", "tower": "tower|spire|steeple|turret", "machine": "machine|engine|device|apparatus|generator|gears|instrument",
    "lantern": "lantern|lamp", "boots": "boots|shoes", "cup": "cup|mug|goblet|tankard|coffee|tea\\b", "phone": "phone|cell ?phone", "gun": "gun|pistol|rifle|revolver|shotgun|musket",
    "letter": "letter\\b|envelope|telegram|note\\b", "key": "keys?\\b", "bag": "bag|backpack|suitcase|satchel|pack\\b|basket", "pillar": "pillar|column|post\\b|pole\\b|obelisk|monolith|piling|mast\\b",
    "hook": "hook", "submarine": "submarine|submersible|rov\\b|bathyscaphe|underwater vehicle|the robot|claw", "glow": "glow|line of light|there was light|the light (?:narrow|wid|grew|spread)|a light\\b|shining|thread",
    "eye": "(?:giant|huge|great|enormous|vast|monstrous) eye|the eye (?:opened|blinked|closed)|an eye (?:opened|as big|the size)|eyelids? (?:the size|as big)", "wave": "tsunami|tidal wave|(?:the|great|huge|giant) wave\\b|wall of water", "sea_monster": "leviathan|kraken|sea (?:serpent|monster|dragon)",
    "fire": "fire|flame|burning|blaze", "food": "food|bread|meal|dinner|supper|breakfast|lunch|pizza|cake|meat|soup|cheese|ate|eating|feast|tea", "map": "map|chart",
}

# Exact words for a spot settle its place, when the model named the spot but picked a neighbour.
_spots = [("bed ?room|library|study|parlou?r|cottage|cabin|attic|sitting.room|drawing.room|dining.room", "room", {"room", "home", "hospital"}),
          ("classroom|lecture", "school", {"school"}), ("tavern|\\binn\\b|\\bpub\\b|saloon", "tavern", {"tavern"}), ("graveyard|cemetery|churchyard", "graveyard", {"graveyard"}),
          ("quay|wharf|pier|beach|shore|harbou?r", "sea", {"sea", "city", "village"}), ("prairie|barley|wheat|meadow|barn|by-?road", "farm", {"farm", "forest"}),
          ("\\bmines?\\b|cavern|\\bcave", "cave", {"cave"}), ("dungeon|crypt|catacomb|prison", "dungeon", {"dungeon"}), ("swamp|marsh|\\bbog\\b|\\bmoor", "swamp", {"swamp"}),
          ("control (?:room|cabin|cent)|command (?:room|cent)|\\bbunker\\b|wheelhouse", "control_room", {"control_room", "spaceship"}),
          ("trench|battlefield|arena", "battlefield", {"battlefield"}), ("\\btrain\\b|railway carriage|\\bvan\\b", "vehicle", {"vehicle", "city", "village"})]


def spot(where: str, place: str) -> str:
    found = next(((to, fine) for words, to, fine in _spots if re.search(words, where, re.I)), None)
    return found[0] if found and place not in found[1] else place


def same_person(name: str, known: list[str]) -> str:
    """'the Count' is Count Dracula when only one known name fits."""
    words = lambda n: {w for w in re.findall(r"\w+", n.lower()) if w not in ("the", "a", "an", "old", "young", "mr", "mrs", "miss", "dr", "of")}
    if name in known or name == "narrator" or not words(name):
        return name
    fits = [k for k in known if words(name) < words(k)]
    if not fits:                                              # Nora Finch is the Nora we already know
        fits = [k for k in known if " " not in k and k == name.split()[0]]
    return fits[0] if len(fits) == 1 else name


_BEING = r"orc|goblin|troll|ogre|demon|devil|fiend|alien|martian|monster|creature|beast|elf|elves|dwar(?:f|ves)|undead|zombie|ghoul|minotaur|lizard|frog|fox|spirit|golem|vampire lord|merm|imp\b|gnome|centaur|kobold|abhuman|mutant"


def believable(name: str, look: dict, items: list[dict]) -> dict:
    """Small models call people creatures. Only keep that when the text gives a reason, and read he or she from the text."""
    if look.get("outfit") == "dress" and look.get("kind") in ("man", "boy"):
        look = {**look, "outfit": "robe"}
    if look.get("kind") != "creature":
        return look
    near = mentions(name, items, 700)
    if re.search(_BEING, name, re.I) or re.search(rf"{re.escape(name)}[^.]{{0,60}}\b(?:{_BEING})", near, re.I):
        return look
    she, he = (len(re.findall(rf"\b(?:{w})\b", near, re.I)) for w in ("she|her|hers|woman|lady|girl|mother", "he|his|him|man|boy|father"))
    kind = guess(name)["kind"]
    return {**look, "kind": "woman" if she > he else kind if she == he else "man"}


_OLD = re.compile(r"\b(?:lanterns?|swords?|knights?|castles?|kings?|queens?|carriages?|horsemen|taverns?|inn|innkeepers?|wizards?|witch(?:es)?|squires?|blacksmiths?|torches|cloaks?|market square|mill|bows? and arrows?|spears?|shields?|dragons?|sorcer\w+|mages?|villagers)\b", re.I)
_NOW = re.compile(r"\b(?:phones?|cars?|trucks?|computers?|laptops?|televisions?|tv|internet|emails?|texted|screens?|buses|bus|subway|airports?|planes?|helicopters?|elevators?|office|police|apartments?|highways?|motorways?|jeans|t-shirts?|hoodies?|sneakers|trainers|electric\w*|flashlights?|guns?|pistols?|robots?|spaceships?|thermometer|drill\w*|computers|radio|sonar|engines?|college|high school|video games?|cameras?|coffee shop|supermarket)\b", re.I)


def dressed(looks: dict[str, dict], places: set[str], items: list[dict], story: dict | None = None, known: dict[str, dict] | None = None) -> dict[str, dict]:
    """No T-shirts in a story of lanterns and castles, and no white hair on somebody the text doesn't call old."""
    text = " ".join(x["text"] for x in items)
    old = len({w.lower() for w in _OLD.findall(text)}) + 2 * len(places & {"castle", "hall", "dungeon", "tavern"})
    past = old >= 2 and not _NOW.search(text) and not places & {"city", "office", "hospital", "home", "school", "spaceship", "space"}
    if story and story.get("era"):                            # the brief knows the whole book, not only these words
        past = story["era"] == "long ago"
    out = {}
    for name, look in looks.items():
        look = dict(look)
        if look.get("outfit") == "spacesuit" and not _space.search(text):
            look["outfit"] = "worker"
        if story and story.get("era") and not said_to_wear(look.get("outfit"), near(name, items, 160)):
            odd = {"spacesuit": story["era"] != "future" and story.get("genre") != "science fiction", "armor": story["era"] == "today",
                   "robe": story["era"] == "today", "ninja": story["era"] != "long ago", "barbarian": story["era"] != "long ago", "cowboy": story["era"] in ("long ago", "future")}
            if odd.get(look.get("outfit")):                   # clothes from another world, and the book never mentions them
                look["outfit"] = "casual"
        if past and look.get("outfit") == "casual":
            look["outfit"] = "cloak"
        if story and story.get("era") == "old days" and look.get("outfit") == "casual":
            look["outfit"] = "dress" if look.get("kind") in ("woman", "girl") else "worker"
        aged = re.search(r"\b(?:old|elder\w*|aged|ancient|grand(?:mother|father|ma|pa))\b", f"{name} {near(name, items)}", re.I)
        said = re.search(r"\b(?:white|silver|gr[ae]y|pale)\b[\w ,-]{0,24}\b(?:hair\w*|beard|braids?|locks|curls)\b", near(name, items, 220), re.I)
        if look.get("hair") == "white" and look.get("kind") != "creature" and not aged and not said:
            look["hair"] = next(h for h in (guess(name)["hair"], "brown") if h not in ("white", "none"))
        out[name] = look
    # The main character gets one bright colour that nobody else wears, so you find them at once in any shot.
    taken = {l.get("colour") for l in (known or {}).values()}
    for name, look in out.items():
        said = re.search(rf"\b{look.get('colour')}\b", near(name, items, 160), re.I)
        if not said and (look.get("colour") in taken or not taken and look.get("colour") in ("grey", "brown", "black", "white")):
            free = [c for c in ("red", "gold", "teal", "blue", "purple", "green", "orange", "pink") if c not in taken and c not in {l.get("colour") for l in out.values()}]
            look["colour"] = free[0] if free else look.get("colour")
        taken.add(look.get("colour"))
    return out


_worn = {"spacesuit": r"space ?suit|astronaut|vacuum suit|pressure suit", "armor": r"armou?r|knight|breastplate|helmet|mail\b", "robe": r"robe|monk|priest|wizard|imam|nun|cassock|judge",
         "ninja": r"ninja|assassin|mask", "barbarian": r"barbarian|viking|furs?\b", "cowboy": r"cowboy|rancher|sheriff|stetson"}


def said_to_wear(outfit: str | None, text: str) -> bool:
    return bool(outfit in _worn and re.search(rf"\b(?:{_worn[outfit]})", text, re.I))


def near(name: str, items: list[dict], after: int = 60) -> str:
    """The words just around a name, so an old lantern doesn't make its owner old."""
    word = next((w for w in re.findall(r"\w+", name) if len(w) > 2 and w.lower() not in ("the", "and")), name)
    text = " ".join(x["text"] for x in items)
    return " / ".join(re.sub(r"\bher grand\w+|\bhis grand\w+", "", text[max(0, m.start() - 40):m.end() + after]) for m in list(re.finditer(rf"\b{re.escape(word)}\b", text))[:12])


_OBJECTS = (r"\b(?:lantern|lamp|candle|light|wind|storm|rain|sea|sun|moon|house|castle|road|clock|letter|voice|shadow|stone|" +
            "|".join(v for k, v in _named.items() if k in ("boat", "carriage", "car", "train", "aircraft", "tent", "statue", "throne", "altar", "chest", "book", "cauldron",
                                                           "sword", "table", "bed", "flowers", "tree", "crystal", "cage", "door", "tower", "fire", "food", "map")) + r")s?$")
_ANIMALS = ("fox", "deer", "cow", "donkey", "wolf", "horse", "dog", "cat", "bear", "bird", "snake", "spider", "dragon")


# Clear words for the time of day beat the model's guess. "Since noon" and "until dawn" are about another time.
_clock = re.compile(r"(?<!since )(?<!until )(?<!before )(?<!till )\b(?:(?P<night>nightfall|midnight|moonlight|moonlit|starlight|that night|the night (?:was|had|air)|in the morning darkness|one in the morning|two in the morning|three in the morning)|"
                    r"(?P<dawn>dawn|sunrise|daybreak|first light)|(?P<day>noon|midday|high sun)|(?P<dusk>dusk|sunset|twilight|the sun (?:was )?(?:setting|went down|had set)))\b", re.I)


def tidy(got: list[dict], window: list[dict], last: dict | None) -> list[dict]:
    """Keep the answer honest: in order, inside the text, and with only weather that the text mentions."""
    rows = sorted((s for s in got if 1 <= s["from"] <= len(window)), key=lambda s: s["from"])
    out: list[dict] = []
    moved: dict[str, str] = {}
    for k, s in enumerate(rows):
        first = 1 if k == 0 else s["from"]
        if out and first <= out[-1]["from"]:
            continue
        end = rows[k + 1]["from"] if k + 1 < len(rows) else len(window) + 1
        text = " ".join(p["text"] for p in window[first - 1:max(first, end - 1)])
        s = {**s, "from": first, "line": window[first - 1]["line"]}
        before = out[-1] if out else last
        cue = next((m.lastgroup for m in reversed(list(_clock.finditer(re.sub(r"[“\"][^”\"]*[”\"]", " ", text))))), None)
        if cue and cue != s["time"]:
            moved = {s["time"]: cue}
        s["time"] = cue or moved.get(s["time"], s["time"])
        kept = before and before["weather"] == s["weather"] and before["place"] == s["place"]
        if s["weather"] != "clear" and not kept and not re.search(_said[s["weather"]], text, re.I):
            s["weather"] = "clear"
        told = re.sub(r"[“\"][^”\"]*[”\"]", " ", text)
        names, extra = [], []
        for n in dict.fromkeys(n.strip()[:32] for n in s["people"] if n.strip()):
            if re.fullmatch(r"(?:the )?(?:narrator|i|me|myself)", n, re.I):
                if not re.search(r"\b(?:I|me|my|we|us)\b", told) or "narrator" in names:
                    continue                                  # nobody is telling this story as "I"
                n = "narrator"
            elif kind := next((t for t in _ANIMALS if re.search(rf"\b(?:{_named[t]})s?$", n, re.I) and n.lower() == n), None):
                extra.append(kind)                            # an animal is drawn as one, not as a person
                continue
            elif re.search(r"^(?:the |a |some |\d+ |two hundred |other )*(?:men|women|people|crowd|crew|soldiers|guards|villagers|children|guests|students|army|others|horde|dogs|passengers|apprentices)$", n, re.I):
                extra.append("soldiers" if re.search("soldier|guard|army", n, re.I) else "crowd")
                continue
            elif n == n.lower() and re.search(_OBJECTS, n):
                continue                                      # "the lantern" is not a person
            names.append(n)
        s["people"] = names[:scenes.MOST_PEOPLE]
        s["place"] = spot(s["where"], s["place"])
        if _dark.search(text) or before and before.get("lights") and before["where"] == s["where"]:
            s["lights"] = "off"
        s["show"] = [*s["show"], *extra]
        s["show"] = [t for t in dict.fromkeys(s["show"]) if re.search(rf"\b(?:{_named[t]})", text, re.I)][:2]
        out.append(s)
    return out


def finish(plan: list[dict], cast: dict[str, dict], items: list[dict], seconds: float, seed: str, story: dict | None = None) -> list[dict]:
    """Turn the model's scenes, which start at a line, into timed scenes the studio can draw."""
    out: list[dict] = []
    text = " ".join(x["text"] for x in items)
    now = "now" if _NOW.search(text) or any(cast.get(n, {}).get("outfit") in ("casual", "suit", "worker") for s in plan for n in s["people"]) else None
    if story and story.get("era"):
        now = "now" if story["era"] in ("today", "future") else None
    for s in plan:
        start = 0.0 if not out else items[s["line"]]["start"]
        row = dict(start=round(start, 2), place=s["place"], time=s["time"], weather=s["weather"], people=len(s["people"]), doing=s["doing"], mood=s.get("mood"), show=s["show"], where=s["where"],
                   cast=[{**guess(n), **cast.get(n, {}), "name": n, "holds": s.get("holding", {}).get(n)} for n in s["people"]],
                   beats=[{**b, "start": items[b["line"]]["start"]} for b in s.get("beats", [])], lights=s.get("lights"), era=now,
                   seed=int(hashlib.sha256(f"{seed}/{s['place']}".encode()).hexdigest()[:6], 16))
        if row["doing"] == "talk" and row["people"] < 2 or row["doing"] == "stand" and row["people"] > 1:
            row["doing"] = "talk" if row["people"] > 1 else "stand"
        if out and start - out[-1]["start"] < 5:              # too short to see: let the later one stand
            gone = out.pop()
            row["start"] = gone["start"]
        if out and all(out[-1].get(k) == row.get(k) for k in ("place", "time", "weather", "cast", "doing", "show")):
            out[-1]["beats"] += row["beats"]                  # one long scene, with all of its shots
            continue
        out.append(row)
    while len(out) > 1 and out[-1]["start"] >= seconds - 3:
        out.pop()
    return scenes.check(out, seconds)


def teller_name(items: list[dict]) -> set[str]:
    """The names of the person who says "I", when the story gives them: My name is Nora Finch."""
    text = " ".join(re.sub(r"[“\"][^”\"]*[”\"]", " ", x["text"]) for x in items)
    m = re.search(r"\b[Mm]y name(?: is|'s|’s| was) ([A-Z][\w’'-]+)((?: [A-Z][\w’'-]+){0,2})", text)
    return {m[1], m[1] + m[2]} if m else set()


def mentions(name: str, items: list[dict], most: int = 260) -> str:
    """The sentences that say the most about somebody's looks."""
    if name == "narrator":
        said = [x["text"] for x in items[1:] if re.search(r"\b(?:my name|when I was|I was (?:a|an|the)|I wore|I worked|my (?:hair|dress|coat|uniform|job|wife|husband)|I(?:’|')m an? )\b", x["text"], re.I)]
        return "the person telling the story. " + " / ".join(said)[:most]
    words = [w for w in re.findall(r"\w+", name) if len(w) > 2 and w.lower() not in ("the", "and")] or [name]
    rx = re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", re.I)
    looks = re.compile(r"hair|eyes|wore|wear|dress|cloak|robe|coat|armou?r|beard|tall|old|young|girl|boy|woman|man|uniform|suit|hood|helm|skin", re.I)
    found = [x["text"] for x in items[1:] if rx.search(x["text"])]
    found.sort(key=lambda t: -len(looks.findall(t)))
    return " / ".join(found[:3])[:most] or "(nothing said)"


GUESS = [("robot", dict(kind="robot")), ("captain|commander|sergeant|officer|lieutenant|private|soldier|guard|policeman", dict(outfit="uniform")),
         ("knight|warrior", dict(outfit="armor")), ("wizard|witch|priest|monk|elder|master|mage", dict(outfit="robe"))]


def guess(name: str) -> dict:
    """A steady look for somebody the model said nothing about."""
    k = int(hashlib.sha256(name.lower().encode()).hexdigest()[:8], 16)
    look = dict(kind="man", outfit="cloak", colour=scenes.COLOURS[k % len(scenes.COLOURS)], hair=scenes.HAIR[k // 16 % 6])
    for words, more in GUESS:
        if re.search(rf"\b(?:{words})\b", name, re.I):
            look.update(more)
    if re.search(r"\b(?:mrs|miss|ms|lady|queen|princess|mother|woman|girl|aunt|witch)\b", name, re.I):
        look["kind"] = "woman"
    return look
