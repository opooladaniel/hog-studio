"""Finds AI models somebody already has, so nothing is downloaded twice.

It runs only when the person asks. It looks in the folders where well-known apps keep their models, reads file names
and the short description at the front of a text model, and changes nothing. Nothing it finds leaves this computer.
"""
from __future__ import annotations

import json
import os
import re
import string
import struct
import sys
import time
from pathlib import Path

SKIP = {"node_modules", ".git", "__pycache__", "site-packages", "Windows", "$Recycle.Bin", "System Volume Information", ".locks", "refs"}
KOKORO_MODELS = {"kokoro-v1.0.fp16.onnx": 177464787, "kokoro-v1.0.onnx": 325532387}
KOKORO_VOICES = ("voices-v1.0.bin", 28214398)
QWEN_TTS = "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base"
# Kinds of text model that llama.cpp runs and that answer questions. Pictures, speech and search models use other names.
READERS = {"qwen2", "qwen3", "qwen35", "qwen3moe", "qwen35moe", "qwen3next", "qwen2moe", "llama", "llama4", "mistral3", "gemma2", "gemma3", "gemma3n", "gemma4", "phi3", "phi4", "granite", "smollm3", "glm4", "olmo2", "command-r", "cohere2", "exaone4"}
_slow = re.compile(r"\bcoder\b|deepseek-r1|\br1\b|think|reason|gpt-oss|embed|rerank|guard|\bbase\b", re.I)


def looks_in() -> list[tuple[str, list[Path]]]:
    """The usual places, by app."""
    me, env = Path.home(), os.environ.get
    app, local = Path(env("APPDATA") or me / ".config"), Path(env("LOCALAPPDATA") or me / ".local/share")
    mac = me / "Library/Application Support"
    drives = [Path(f"{c}:\\") for c in string.ascii_uppercase if os.path.exists(f"{c}:\\")] if sys.platform == "win32" else []
    comfy = [b / n / "models" for b in [me, me / "Documents", me / "Desktop", me / "Downloads", *drives] for n in ("ComfyUI", "ComfyUI/ComfyUI", "ComfyUI_windows_portable/ComfyUI",
             "ComfyUI_windows_portable_nvidia/ComfyUI", "ComfyUI_windows_portable_nvidia/ComfyUI_windows_portable/ComfyUI")]
    return [
        ("Ollama", [Path(env("OLLAMA_MODELS") or me / ".ollama/models")]),
        ("LM Studio", [me / ".lmstudio/models", me / ".cache/lm-studio/models"]),
        ("Jan", [me / "jan/models", app / "Jan/data", mac / "Jan/data"]),
        ("GPT4All", [local / "nomic.ai/GPT4All", mac / "nomic.ai/GPT4All"]),
        ("Hugging Face", [Path(env("HF_HUB_CACHE") or Path(env("HF_HOME") or me / ".cache/huggingface") / "hub")]),
        ("ComfyUI", [m / d for m in comfy for d in ("text_encoders", "clip", "LLM", "llm", "llm_gguf", "TTS", "tts", "kokoro")]),
    ]


def describe(path: Path) -> dict | None:
    """Reads the description at the front of a GGUF file: what kind of model it is and whether it can hold a conversation."""
    sizes = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}
    out: dict = {}
    try:
        with open(path, "rb") as f:
            num = lambda form, n: struct.unpack("<" + form, f.read(n))[0]
            if f.read(4) != b"GGUF" or num("I", 4) not in (2, 3):
                return None
            num("Q", 8)
            for _ in range(min(num("Q", 8), 400)):
                key = f.read(min(num("Q", 8), 400)).decode("utf-8", "replace")
                kind = num("I", 4)
                if kind == 8:
                    n = num("Q", 8)
                    if n > 1 << 22:
                        return None
                    out[key] = f.read(n).decode("utf-8", "replace") if key.startswith("general.") else True if f.seek(n, 1) else None
                elif kind == 9:
                    inner, count = num("I", 4), num("Q", 8)
                    if inner == 8:
                        for _ in range(min(count, 1_000_000)):
                            f.seek(num("Q", 8), 1)
                    elif inner in sizes:
                        f.seek(count * sizes[inner], 1)
                    else:
                        return None
                elif kind in sizes:
                    raw = f.read(sizes[kind])
                    out[key] = int.from_bytes(raw, "little") if kind in (4, 5, 10, 2, 0) else True
                else:
                    return None
                if "tokenizer.chat_template" in out:
                    break                                     # everything needed comes before this
    except (OSError, struct.error, OverflowError, ValueError):
        return None
    arch = out.get("general.architecture", "")
    return dict(kind=arch, name=out.get("general.name") or "", talks="tokenizer.chat_template" in out, context=out.get(f"{arch}.context_length", 0), parts=out.get("split.count", 1) or 1)


def _files(top: Path, deep: int, end: float):
    """Every file below a folder, without following links to other folders."""
    todo = [(top, 0)]
    while todo and time.monotonic() < end:
        folder, level = todo.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for e in entries:
            try:
                if e.is_dir(follow_symlinks=False):
                    if level < deep and e.name not in SKIP:
                        todo.append((Path(e.path), level + 1))
                elif e.is_file():                             # Hugging Face keeps links to files
                    yield Path(e.path), e.stat().st_size
            except OSError:
                continue


def _ollama(top: Path):
    """Ollama stores models under code names. Its lists say which is which."""
    for path, _ in _files(top / "manifests", 6, time.monotonic() + 5):
        try:
            layers = json.loads(path.read_text(encoding="utf-8"))["layers"]
            digest = next(x["digest"] for x in layers if x["mediaType"].endswith("image.model"))
            blob = top / "blobs" / digest.replace(":", "-")
            if re.fullmatch(r"sha256[-:][0-9a-f]{64}", digest) and blob.is_file():
                yield blob, blob.stat().st_size, f"{path.parent.name}:{path.name}"
        except (OSError, ValueError, KeyError, StopIteration, TypeError, AttributeError):
            continue


def _python(folder: Path) -> Path | None:
    exe = folder / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not exe.exists():
        exe = folder / "python.exe"
    if not exe.exists():
        return None
    libs = [folder / "Lib/site-packages", *(folder / "lib").glob("python3*/site-packages")]
    return exe if any((d / "faster_qwen3_tts").is_dir() for d in libs) else None


def cloned(folder: Path) -> list[str]:
    """Voices kept as <folder>/<name>/reference.wav with reference.txt, its exact words."""
    try:
        return sorted(d.name for d in folder.iterdir() if (d / "reference.wav").is_file() and (d / "reference.txt").is_file())
    except OSError:
        return []


def _own_voice(tops: list[Path], hub: Path) -> list[dict]:
    """A working Qwen3-TTS: its Python, the downloaded model and at least one cloned voice."""
    ready = any((hub / QWEN_TTS / "snapshots").glob("*/*.safetensors"))
    out = []
    for top in tops:
        try:
            near = [top, *(d for d in top.iterdir() if d.is_dir() and d.name not in SKIP)]
        except OSError:
            continue
        for d in near:
            for env in (".venv", "venv", "env", "python_embeded"):
                if (exe := _python(d / env)) and (names := cloned(d / "voices")):
                    out.append(dict(python=str(exe), voices=str(d / "voices"), names=names, model=ready))
    return list({x["python"]: x for x in out}.values())


def look(memory: float, more: Path | None = None, seconds: float = 25) -> dict:
    """Everything the studio could use. `more` is a folder the person pointed to."""
    end, places = time.monotonic() + seconds, looks_in()
    seen: set[str] = set()
    readers, kokoro, other = [], {}, []

    def reader(path: Path, size: int, app: str, name: str = ""):
        real = os.path.realpath(path)
        if real in seen or size < 9e8:
            return
        seen.add(real)
        about = describe(path)
        if not about or about["kind"] not in READERS or not about["talks"]:
            return
        name = name or re.sub(r"\.gguf$", "", path.name, flags=re.I)
        why = ("needs more memory than this computer has" if size / 2**30 * 1.15 + 2.5 > memory else "is split into parts" if about["parts"] > 1 else
               "remembers too little text at once" if 0 < about["context"] < 8192 else "is made for a different job" if _slow.search(name + " " + about["name"]) else "")
        readers.append(dict(path=str(path), size=size, name=name, app=app, why=why, same=size in (2740937888, 1280835840)))

    todo = [("Your folder", [more])] if more else places
    for app, folders in todo:
        for top in folders:
            if not top.is_dir():
                continue
            if app == "Ollama" or (top / "manifests").is_dir() and (top / "blobs").is_dir():
                for path, size, name in _ollama(top):
                    reader(path, size, "Ollama", name)
                continue
            for path, size in _files(top, 8, end):
                low = path.name.lower()
                if low.endswith(".gguf") and not low.startswith("mmproj"):
                    reader(path, size, app)
                elif KOKORO_MODELS.get(low) == size:
                    kokoro.setdefault(str(path.parent), {})["model"] = str(path)
                elif (low, size) == KOKORO_VOICES:
                    kokoro.setdefault(str(path.parent), {})["voices"] = str(path)
                elif low == "kokoro-v1_0.pth" and not any(o["name"] == "Kokoro" for o in other):
                    other.append(dict(name="Kokoro", why="It's in a format the studio can't open, so choosing Kokoro means a small download."))
    hub = places[4][1][0]
    own = _own_voice([more] if more else [Path.home(), Path.home() / "Documents"], hub)
    readers.sort(key=lambda m: (bool(m["why"]), not m["same"], abs(m["size"] - 3.2e9)))
    return dict(readers=readers[:30], kokoro=[k for k in kokoro.values() if len(k) == 2][:3], own=own[:5], other=other, late=time.monotonic() >= end)
