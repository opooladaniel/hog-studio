"""Narration engines. Both are free and run on this computer; nothing is sent anywhere.

kokoro  54 ready-made voices, any computer.
qwen    your own cloned voice, needs an NVIDIA card and `pip install "hog-studio[qwen]"`.
"""
from __future__ import annotations

import atexit
import base64
import gc
import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import numpy as np

from . import media
from .choices import Choices
from .fetch import FetchError, download, room, sha256, together
from .speakermodel import SpeakerModel

_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = {
    "kokoro-v1.0.fp16.onnx": ("c1610a859f3bdea01107e73e50100685af38fff88f5cd8e5c56df109ec880204", 177464787),
    "voices-v1.0.bin": ("bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d", 28214398),
}
# The same voice in a bigger file, which other apps use. Never downloaded, only used when somebody already has it.
KOKORO_FULL = ("7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5", 325532387)
LANGS = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "p": "pt-br"}
NICE = {"a": "American", "b": "British", "e": "Spanish", "f": "French", "h": "Hindi", "i": "Italian", "p": "Portuguese"}
# Listed without loading the model, so the page opens at once. Japanese and Chinese need extra tools, so they are left out.
KOKORO_VOICES = """af_heart af_bella af_nicole af_aoede af_kore af_sarah af_nova af_sky af_alloy af_jessica af_river
am_michael am_fenrir am_puck am_echo am_eric am_liam am_onyx am_adam bf_emma bf_isabella bf_alice bf_lily
bm_george bm_fable bm_lewis bm_daniel ef_dora em_alex ff_siwis hf_alpha hf_beta hm_omega hm_psi if_sara im_nicola
pf_dora pm_alex""".split()


# For characters, best first. The last of each reads everybody without a name.
PEOPLE = {"man": "am_michael am_fenrir bm_george am_puck bm_fable am_onyx bm_lewis am_echo am_liam bm_daniel am_adam am_eric",
          "woman": "af_bella bf_emma af_sarah af_aoede bf_isabella af_kore af_nova bf_alice af_alloy af_jessica bf_lily af_sky af_heart af_river"}
SAMPLES = Path(__file__).parent / "web" / "voices"           # a sentence read by each voice, so choosing one needs no download
SAMPLE = "The gate groaned open, and for the first time in a hundred years, light spilled into the vault."


class VoiceError(FetchError):
    pass


class Kokoro:
    name = "kokoro"

    def __init__(self, home: Path):
        self.dir = home / "models" / "kokoro"
        self.model = None

    def voices(self) -> list[dict]:
        return [dict(id=f"kokoro:{v}", name=f"{v[3:].title()} ({NICE[v[0]]}, {'female' if v[1] == 'f' else 'male'})", short=v[3:].title(), kind="female" if v[1] == "f" else "male",
                     group=NICE[v[0]], sample=f"/web/voices/{v}.mp3" if (SAMPLES / f"{v}.mp3").exists() else "") for v in KOKORO_VOICES]

    def key(self, voice: str) -> str:
        return f"kokoro-1.0-fp16/{voice}"

    def _theirs(self) -> list[Path] | None:
        """Files the person already had, if they are still there and are exactly the right ones."""
        got = Choices(self.dir.parent.parent).get("kokoro")
        if not got:
            return None
        good = {KOKORO_FULL, *KOKORO_FILES.values()}
        paths = [Path(got["model"]), Path(got["voices"])]
        for p in paths:
            if not p.is_file() or (sha256(p), p.stat().st_size) not in good:
                return None
        return paths

    def ready(self) -> bool:
        return bool(Choices(self.dir.parent.parent).get("kokoro")) or all((self.dir / n).exists() and (self.dir / n).stat().st_size == size for n, (_, size) in KOKORO_FILES.items())

    def fetch(self, progress=lambda text, part=None, **more: None, cancelled=lambda: False) -> list[Path]:
        if theirs := self._theirs():
            return theirs
        need = [(name, sha, size) for name, (sha, size) in KOKORO_FILES.items() if not (self.dir / name).exists() or (self.dir / name).stat().st_size != size]
        total, before = sum(size for *_, size in need), 0
        for name, sha, size in need:
            download(_BASE + name, self.dir / name, sha, size, together(progress, before, total), "the voice", cancelled)
            before += size
        return [self.dir / name for name in KOKORO_FILES]

    def load(self, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        if self.model:
            return
        model, voices = self.fetch(progress, cancelled)
        from kokoro_onnx import Kokoro as Model
        progress("Loading the voice", None)
        self.model = Model(str(model), str(voices))

    def say(self, text: str, voice: str, speed: float) -> tuple[np.ndarray, int]:
        if voice not in KOKORO_VOICES:
            raise VoiceError(f"There is no voice called {voice}.")
        audio, rate = self.model.create(text, voice=voice, speed=speed, lang=LANGS[voice[0]])
        return np.asarray(audio, np.float32).reshape(-1), rate


# Runs inside the person's own Python, which already has Qwen3-TTS and its several gigabytes of parts. It reads one request
# a line and answers with a line of facts followed by the sound. Anything the libraries print goes to the log instead.
HELPER = r"""
import json, os, sys
out = os.fdopen(os.dup(1), "wb"); os.dup2(2, 1)
import numpy as np
from faster_qwen3_tts import FasterQwen3TTS
model = FasterQwen3TTS.from_pretrained(sys.argv[1])
def answer(facts, sound=b""):
    out.write(json.dumps(facts).encode() + b"\n" + sound); out.flush()
answer({"ok": True})
for line in sys.stdin.buffer:
    try:
        x = json.loads(line)
        wavs, rate = model.generate_voice_clone(text=x["text"], language="English", ref_audio=x["wav"], ref_text=x["words"], temperature=0.8)
        wav = wavs[0]
        if hasattr(wav, "detach"): wav = wav.detach().float().cpu().numpy()
        sound = np.asarray(wav, dtype=np.float32).reshape(-1)
        answer({"ok": True, "rate": int(rate), "count": len(sound)}, sound.tobytes())
    except Exception as e:
        answer({"ok": False, "why": repr(e)[:300]})
"""


class Helper:
    """Talks to Qwen3-TTS in the Python where the person already set it up."""

    def __init__(self, python: str, model: str, log: Path, offline: bool):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "_MEIPASS2")}
        env.update(PYTHONUTF8="1", PYTHONUNBUFFERED="1")
        if offline:
            env["HF_HUB_OFFLINE"] = "1"                       # the model is already here, so nothing is downloaded
        log.parent.mkdir(parents=True, exist_ok=True)
        self.log = log
        if sys.platform == "win32" and getattr(sys, "frozen", False):
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)     # so their Python loads its own parts, not ours
        with open(log, "wb") as f:
            self.proc = subprocess.Popen([python, "-c", HELPER, model], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=f, env=env,
                                         cwd=Path(python).parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.job = None
        if sys.platform == "win32":
            from .director import _die_with_us
            try:
                self.job = _die_with_us(self.proc)
            except OSError:
                pass
        atexit.register(self.stop)
        self._facts()

    def _facts(self) -> dict:
        line = self.proc.stdout.readline()
        if not line:
            self.stop()
            why = self.log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1:] or ["no reason given"]
            raise VoiceError(f"Your Qwen3-TTS could not start or stopped working ({why[0][:200]}). Close other programs that use the graphics card and try again, or choose a ready-made voice.")
        return json.loads(line)

    def say(self, text: str, wav: Path, words: str) -> tuple[np.ndarray, int]:
        try:
            self.proc.stdin.write(json.dumps(dict(text=text, wav=str(wav), words=words)).encode() + b"\n")
            self.proc.stdin.flush()
        except OSError:
            pass                                              # it has stopped: the next line explains why
        facts = self._facts()
        if not facts["ok"]:
            raise VoiceError(f"Your Qwen3-TTS could not read a line. ({facts['why']})")
        raw = self.proc.stdout.read(facts["count"] * 4)
        return np.frombuffer(raw, np.float32).copy(), facts["rate"]

    def stop(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(10)


class Qwen:
    """Clones the voice in <home>/voices/<name>/, which holds reference.wav and reference.txt (its exact words).
    If the person already has Qwen3-TTS, their voices are listed too, and their own installation does the talking."""
    name = "qwen"
    MODEL = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"

    def __init__(self, home: Path):
        self.dir = home / "voices"
        self.model = None

    @property
    def theirs(self) -> dict | None:
        got = Choices(self.dir.parent).get("own")
        return got if got and Path(got["python"]).exists() else None

    def _folders(self) -> dict[str, Path]:
        tops = [Path(self.theirs["voices"])] if self.theirs else []
        return {d.name: d for top in [*tops, self.dir] if top.is_dir() for d in sorted(top.iterdir()) if (d / "reference.wav").is_file() and (d / "reference.txt").is_file()}

    def _ref(self, voice: str) -> tuple[Path, Path]:
        known = self._folders()
        if voice not in known:
            raise VoiceError(f"There is no cloned voice called {voice}.")
        return known[voice] / "reference.wav", known[voice] / "reference.txt"

    def voices(self) -> list[dict]:
        return [dict(id=f"qwen:{name}", name=f"{name} (your cloned voice)", short=name, kind="cloned", group="Your own voices", sample="") for name in self._folders()]

    def key(self, voice: str) -> str:
        wav, txt = self._ref(voice)
        return f"qwen3-1.7b/{hashlib.sha256(wav.read_bytes() + txt.read_bytes()).hexdigest()[:16]}"

    def load(self, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        if self.model and not (isinstance(self.model, Helper) and self.model.proc.poll() is not None):
            return
        if own := self.theirs:
            progress("Starting your own Qwen3-TTS", None)
            self.model = Helper(own["python"], self.MODEL, self.dir.parent / "voice-log.txt", own.get("model", False))
            return
        try:
            from faster_qwen3_tts import FasterQwen3TTS
        except ImportError as e:
            raise VoiceError('Cloned voices need an extra install: pip install "hog-studio[qwen]". They also need an NVIDIA card.') from e
        progress("Loading your cloned voice. The first time downloads several gigabytes.", None)
        self.model = FasterQwen3TTS.from_pretrained(self.MODEL)

    def say(self, text: str, voice: str, speed: float) -> tuple[np.ndarray, int]:
        wav, txt = self._ref(voice)
        if isinstance(self.model, Helper):
            return self.model.say(text, wav, txt.read_text(encoding="utf-8-sig").strip())
        out, rate = self.model.generate_voice_clone(text=text, language="English", ref_audio=str(wav),
                                                    ref_text=txt.read_text(encoding="utf-8-sig").strip(), temperature=0.8)
        return np.asarray(out[0], np.float32).reshape(-1), rate


SPEECH = "0.20.1"
_SPEECH = f"https://github.com/nyosegawa/speech.cpp/releases/download/v{SPEECH}/"
SPEECH_RUNNERS = {                                            # speech.cpp, MIT licence: system -> file, sha256, size
    ("win32", "x64"): (f"speech-{SPEECH}-windows-x64-vulkan.zip", "a90f76ba7594bdb220557a745602df0082bc1742bcba5fee61fd108233b4ffc9", 21354414),
    ("darwin", "arm64"): (f"speech-{SPEECH}-macos-arm64-metal.zip", "bb232656cb29c705590288d855c7182725324fa5dbc2852a921f301adfa4e690", 7117107),
    ("linux", "x64"): (f"speech-{SPEECH}-linux-x64-cpu.zip", "109af4a49ecb208b0e9e725ee2e64e1835319d469a4932335efceaa02727a15c", 7603662),
}
SPEECH_MODEL = ("Qwen3-TTS-12Hz-0.6B-CustomVoice-Q6_K.gguf", "417a2e42aaa992cc1d3eb8aad48fe5bafa78af0c3eaeccc0d8c068a20d4045c5", 994183424)
_SPEECH_MODEL = "https://huggingface.co/sakasegawa/Qwen3-TTS-12Hz-0.6B-CustomVoice-GGUF/resolve/main/"
SPEAKERS = {"ryan": ("Ryan", "Male"), "aiden": ("Aiden", "Male, American"), "serena": ("Serena", "Female, Chinese accent"), "vivian": ("Vivian", "Female, Chinese accent"),
            "uncle_fu": ("Uncle Fu", "Male, Chinese accent"), "dylan": ("Dylan", "Male, Chinese accent"), "eric": ("Eric", "Male, Chinese accent"),
            "ono_anna": ("Anna", "Female, Japanese accent"), "sohee": ("Sohee", "Female, Korean accent")}


class Speech:
    """The nine ready-made Qwen3-TTS voices, spoken by speech.cpp. Slower than Kokoro, and no Python or NVIDIA card needed."""
    name = "speech"

    def __init__(self, home: Path):
        self.dir = home / "models" / "qwen-voices"
        self.proc: subprocess.Popen | None = None
        self.model = None
        self.device = ""
        atexit.register(self.stop)

    @property
    def _machine(self):
        from .director import machine
        return machine()

    def voices(self) -> list[dict]:
        if self._machine not in SPEECH_RUNNERS:
            return []
        return [dict(id=f"speech:{k}", name=f"{short} (Qwen)", short=short, kind=kind, group="Qwen", sample=f"/web/voices/qwen_{k}.mp3" if (SAMPLES / f"qwen_{k}.mp3").exists() else "") for k, (short, kind) in SPEAKERS.items()]

    def key(self, voice: str) -> str:
        return f"qwen3-tts-0.6b-q6/{voice}/7"

    @property
    def _exe(self) -> Path:
        return self.dir / f"speech-{SPEECH}" / ("speech.exe" if sys.platform == "win32" else "speech")

    def _need(self) -> list[tuple[str, str, int, str]]:
        """What still has to be downloaded: name, sha256, size, address."""
        need = []
        if not self._exe.is_file():
            asset, sha, size = SPEECH_RUNNERS[self._machine]
            need.append((asset, sha, size, _SPEECH + asset))
        name, sha, size = SPEECH_MODEL
        if not (self.dir / name).is_file() or (self.dir / name).stat().st_size != size:
            need.append((name, sha, size, _SPEECH_MODEL + name))
        return need

    def size(self) -> int:
        return sum(x[2] for x in self._need()) if self._machine in SPEECH_RUNNERS else 0

    def ready(self) -> bool:
        return self._machine in SPEECH_RUNNERS and not self._need()

    def fetch(self, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        need = self._need()
        total, before = sum(x[2] for x in need), 0
        if need:
            room(self.dir, total, "the Qwen voices")
        for name, sha, size, url in need:
            download(url, self.dir / name, sha, size, together(progress, before, total), "the Qwen voices", cancelled)
            before += size
            if name.endswith(".zip"):
                fresh = self.dir / "unpacking"
                shutil.rmtree(fresh, ignore_errors=True)
                with zipfile.ZipFile(self.dir / name) as z:
                    z.extractall(fresh)
                for f in fresh.iterdir():
                    f.chmod(0o755)
                shutil.rmtree(self._exe.parent, ignore_errors=True)
                fresh.replace(self._exe.parent)
                (self.dir / name).unlink()

    def _start(self, device: str, cancelled) -> bool:
        cores = os.cpu_count() or 1                           # with every core taken, another busy program makes this crawl
        spare = ["--threads", str(max(1, cores // 2 - 1))]
        with open(self.dir / "voice.log", "wb") as log:
            env = {**os.environ, "LD_LIBRARY_PATH": str(self._exe.parent)} if sys.platform == "linux" else None
            self.proc = subprocess.Popen([str(self._exe), "worker", str(self.dir / SPEECH_MODEL[0]), "--device", device, "--no-warmup", *spare], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                         cwd=self._exe.parent, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if sys.platform == "win32":
            from .director import _die_with_us
            try:
                self.job = _die_with_us(self.proc)
            except OSError:
                pass
        self.lines = queue.Queue()
        threading.Thread(target=self._listen, args=(self.proc, self.lines), daemon=True).start()
        first = self._next(cancelled, 300)
        if first and first.get("type") == "ready":
            self.device = first.get("model", {}).get("device", device)
            return True
        self.stop()
        return False

    @staticmethod
    def _listen(proc, lines):
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    def _next(self, cancelled, patience: float) -> dict | None:
        """The next answer, or None when the program closed or went quiet."""
        end = time.monotonic() + patience
        while time.monotonic() < end:
            if cancelled():
                self.stop()
                from .library import Cancelled
                raise Cancelled
            try:
                line = self.lines.get(timeout=.3)
            except queue.Empty:
                continue
            try:
                return json.loads(line) if line else None
            except ValueError:
                return None
        return None

    def load(self, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        self.cancelled = cancelled
        if self.proc and self.proc.poll() is None:
            return
        self.fetch(progress, cancelled)
        progress("Starting the Qwen voice", None)
        for device in ("auto", "cpu"):                        # a graphics chip that can't do it: use the processor
            if self._start(device, cancelled):
                return
        raise VoiceError("The Qwen voices could not start. This computer may not have enough free memory. Close other programs and try again, or choose a Kokoro voice.")

    def say(self, text: str, voice: str, speed: float) -> tuple[np.ndarray, int]:
        if voice not in SPEAKERS:
            raise VoiceError(f"There is no voice called {voice}.")
        for attempt in range(2):
            got = self._say(text, voice)
            if got is not None and len(got):
                return (media.faster(got, 24000, speed) if speed != 1 else got), 24000
            if attempt or self.device == "CPU":
                break
            self.stop()                                       # it broke on the graphics chip: once more on the processor
            if not self._start("cpu", self.cancelled):
                break
        self.stop()
        raise VoiceError("The Qwen voice stopped working on a line. Try again, or choose a Kokoro voice.")

    def _say(self, text: str, voice: str) -> np.ndarray | None:
        # A line can never be longer than a slow reading of it, so a voice that gets stuck can't talk for ten minutes.
        ask = dict(type="synthesize", id="1", text=text, voice=voice, language="en", seed=7, max_seconds=round(len(text) / 5 + 6, 1))
        try:
            self.proc.stdin.write(json.dumps(ask).encode() + b"\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            return None
        sound = []
        while True:
            x = self._next(self.cancelled, 180)
            if x is None or x["type"] in ("error", "cancelled", "fatal"):
                return None
            if x["type"] == "chunk":
                sound.append(base64.b64decode(x["pcm"]))
            elif x["type"] == "end":
                pcm = np.frombuffer(b"".join(sound), "<i2").astype(np.float32) / 32767
                loud = np.flatnonzero(np.abs(pcm) > .01)      # this model often waits a moment before it speaks
                return pcm[max(0, loud[0] - 1200):loud[-1] + 2400] if len(loud) else pcm

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(10)
        self.proc = None

    def forget(self):
        self.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


class Voices:
    def __init__(self, home: Path):
        self.engines = {e.name: e for e in (Kokoro(home), Speech(home), Qwen(home))}
        self.who = SpeakerModel(home)

    def forget(self):
        """Delete the downloaded Kokoro voice to free space. It downloads again when it is next needed."""
        kokoro = self.engines["kokoro"]
        kokoro.model = None
        gc.collect()                                          # Windows can't delete a file that is still loaded
        shutil.rmtree(kokoro.dir, ignore_errors=True)
        if speech := self.engines.get("speech"):
            speech.forget()
        self.who.forget()
        if any(kokoro.dir.glob("*.onnx")):
            raise VoiceError("The voice files are still in use. Close Hog Studio, open it again and retry.")

    def move(self, home: Path):
        """Use another folder, or read the person's choices again."""
        qwen = self.engines["qwen"]
        if isinstance(qwen.model, Helper):
            qwen.model.stop()
        if speech := self.engines.get("speech"):
            speech.stop()
        self.__init__(home)

    def rest(self):
        """Give the graphics card back once a chapter is read, because the scene AI needs it next."""
        qwen = self.engines.get("qwen")
        if qwen and isinstance(qwen.model, Helper):
            qwen.model.stop()
            qwen.model = None
        if speech := self.engines.get("speech"):
            speech.stop()
        self.who.close()

    def has(self, voice_id: str) -> bool:
        return any(v["id"] == voice_id for v in self.all())

    def english(self, voice_id: str) -> bool:
        """Finding who is talking only works for English books."""
        engine, _, voice = voice_id.partition(":")
        return engine != "kokoro" or voice[:1] in "ab"

    def for_people(self, sex: str) -> list[str]:
        return [f"kokoro:{v}" for v in PEOPLE[sex].split() if self.has(f"kokoro:{v}")]

    def all(self) -> list[dict]:
        return [v for e in reversed(self.engines.values()) for v in e.voices()]

    def pick(self, voice_id: str):
        engine, _, voice = voice_id.partition(":")
        if engine not in self.engines or voice_id not in {v["id"] for v in self.all()}:
            raise VoiceError(f"There is no voice called {voice_id}.")
        return self.engines[engine], voice
