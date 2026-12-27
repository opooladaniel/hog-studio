"""The model that works out who is talking: ModernBookNLP by Gaspard Michel (MIT), built on ModernBERT-large (Apache-2.0).

It is published as 1.6 GB. We download it once, shrink it to 0.3 GB by following speakers.json, and delete the original.
Runs on the processor with onnxruntime, which the Kokoro voices already use."""
from __future__ import annotations

import gc
import json
import os
import shutil
import struct
import threading
from pathlib import Path

import numpy as np

from .fetch import FetchError, download, room, together

HERE = Path(__file__).parent
_HF = "https://huggingface.co"
FILES = {
    "tokenizer.json": (f"{_HF}/answerdotai/ModernBERT-large/resolve/45bb4654a4d5aaff24dd11d4781fa46d39bf8c13/tokenizer.json", "9fd55248d51d33976b324fc11592e28071da7d41e0e9401dfb7082e30574b7b1", 2132967),
    "original.safetensors": (f"{_HF}/gasmichel/ModernBookNLP/resolve/d04801da0336dbec4e38126bc225f54563b1eb95/ModernBERT_T2000.safetensors", "a32c85b99e6491f559e0c46c6257b18be0a39a06c15c281389ca0934c229cfb2", 1612757180),
}
SIZE = sum(f[2] for f in FILES.values())
BLOCK = 32


def pack(w: np.ndarray, scales: bool) -> bytes:
    """Four bits a number, in groups of 32 that share one scale. This is what onnxruntime's MatMulNBits reads."""
    rows, cols = w.shape
    blocks = -(-cols // BLOCK)
    p = np.zeros((rows, blocks * BLOCK), np.float32)
    p[:, :cols] = w
    p = p.reshape(rows, blocks, BLOCK)
    top = np.take_along_axis(p, np.abs(p).argmax(-1)[..., None], -1)
    scale = top / -8
    if scales:
        return scale[..., 0].astype("<f4").tobytes()
    q = (np.round(p / np.where(scale == 0, 1, scale)).clip(-8, 7) + 8).astype(np.uint8)
    return (q[..., 0::2] | q[..., 1::2] << 4).tobytes()


def shrink(source: Path, dest: Path, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
    """One weight at a time, so it never needs much memory."""
    recipe = json.loads((HERE / "speakers.json").read_text(encoding="utf-8"))
    tmp = dest.with_name(dest.name + ".part")
    with open(source, "rb") as f, open(tmp, "wb") as out:
        n = struct.unpack("<Q", f.read(8))[0]
        have = json.loads(f.read(n))
        for i, part in enumerate(recipe["parts"]):
            if cancelled():
                raise FetchError("Stopped.")
            progress("Making the model smaller", i / len(recipe["parts"]))
            about = have[part["source"]]
            a, b = about["data_offsets"]
            f.seek(8 + n + a)
            data = f.read(b - a)
            if part["how"] != "same":
                w = np.frombuffer(data, "<f4").reshape(about["shape"])
                data = w.astype("<f2").tobytes() if part["how"] == "half" else pack(w, part["how"] == "scale")
            if len(data) != part["length"]:
                raise FetchError("The model file isn't the one we expected. Try the download again.")
            out.seek(part["at"])
            out.write(data)
    os.replace(tmp, dest)


class SpeakerModel:
    def __init__(self, home: Path):
        self.dir = home / "models" / "speakers"
        self._run = self._words = None
        self._lock = threading.Lock()

    @property
    def ready(self) -> bool:
        size = json.loads((HERE / "speakers.json").read_text(encoding="utf-8"))["size"]
        weights = self.dir / "speakers.bin"
        return (self.dir / "tokenizer.json").exists() and weights.exists() and weights.stat().st_size == size

    def size(self) -> int:
        return 0 if self.ready else SIZE

    def fetch(self, progress=lambda text, part=None, **more: None, cancelled=lambda: False):
        if self.ready:
            return
        room(self.dir, SIZE + 400_000_000, "the voices model")
        before = 0
        for name, (url, sha, size) in FILES.items():
            if not (self.dir / name).exists():
                download(url, self.dir / name, sha, size, together(progress, before, SIZE), "the model that finds who is talking", cancelled)
            before += size
        shrink(self.dir / "original.safetensors", self.dir / "speakers.bin", progress, cancelled)
        (self.dir / "original.safetensors").unlink()

    def load(self):
        if self._run:
            return
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self._words = Tokenizer.from_file(str(self.dir / "tokenizer.json"))
        graph = self.dir / "speakers.onnx"                    # onnxruntime wants the graph beside its weights
        graph.write_bytes((HERE / "speakers.onnx").read_bytes())
        o = ort.SessionOptions()
        o.log_severity_level = 3
        o.enable_mem_pattern = o.enable_cpu_mem_arena = False   # windows differ in length, so kept memory only grows
        self._run = ort.InferenceSession(str(graph), o, providers=["CPUExecutionProvider"])

    def close(self):
        with self._lock:
            self._run = self._words = None

    def forget(self):
        self.close()
        gc.collect()                                          # Windows can't delete a file that is still loaded
        shutil.rmtree(self.dir, ignore_errors=True)

    def score(self, text: str, talks: list[tuple[int, int]], people: list[tuple[int, int]]) -> np.ndarray:
        """The chance of each person for each line of talk. Places are letters counted from the start of the text."""
        with self._lock:
            self.load()
            got = self._words.encode(text)
            real = [(a, b, i) for i, (a, b) in enumerate(got.offsets) if b > a]

            def ends(spans):
                inside = [[i for a, b, i in real if a < y and b > x] for x, y in spans]
                return np.array([x[0] for x in inside], np.int64), np.array([x[-1] for x in inside], np.int64)
            qs, qe = ends(talks)
            ms, me = ends(people)
            ids = np.array([got.ids], np.int64)
            s = self._run.run(None, dict(ids=ids, qs=qs, qe=qe, ms=ms, me=me))[0]
        p = np.exp(s - s.max(-1, keepdims=True))
        return p / p.sum(-1, keepdims=True)
