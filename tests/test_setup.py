import json
import os
import struct
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hogstudio import choices, director, found, library, server, voices


def gguf(path: Path, kind="llama", talks=True, name="Tiny", context=32768):
    """A file with a real GGUF description and nothing behind it, as big as a real model but taking no space."""
    text = lambda s: struct.pack("<Q", len(s.encode())) + s.encode()
    pairs = [text("general.architecture") + struct.pack("<I", 8) + text(kind), text("general.name") + struct.pack("<I", 8) + text(name),
             text(f"{kind}.context_length") + struct.pack("<II", 4, context), text("tokenizer.ggml.tokens") + struct.pack("<IIQ", 9, 8, 3) + text("a") + text("b") + text("c")]
    if talks:
        pairs.append(text("tokenizer.chat_template") + struct.pack("<I", 8) + text("{{ messages }}"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"GGUF" + struct.pack("<IQQ", 3, 0, len(pairs)) + b"".join(pairs))
        f.truncate(2_000_000_000)


@pytest.fixture
def person(tmp_path, monkeypatch):
    for k in ("OLLAMA_MODELS", "HF_HOME", "HF_HUB_CACHE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("HOGSTUDIO_HOME", str(tmp_path / "HogStudio"))
    return tmp_path


def test_finds_models_that_can_read_a_story(person):
    lm = person / ".lmstudio/models"
    gguf(lm / "a/Good-8B.gguf")
    gguf(lm / "a/mmproj-Good.gguf")
    gguf(lm / "a/clip.gguf", kind="clip")
    gguf(lm / "a/search.gguf", talks=False)
    gguf(lm / "a/DeepSeek-R1-Distill.gguf", name="DeepSeek R1 Distill")
    gguf(lm / "a/short.gguf", context=2048)
    (lm / "a/broken.gguf").write_bytes(b"GGUF" + b"\xff" * 50)
    code = "sha256-" + "a" * 64
    gguf(person / ".ollama/models/blobs" / code, kind="qwen3")
    book = person / ".ollama/models/manifests/registry.ollama.ai/library/qwen3/4b"
    book.parent.mkdir(parents=True)
    book.write_text(json.dumps(dict(layers=[dict(mediaType="application/vnd.ollama.image.model", digest=code.replace("-", ":")), dict(mediaType="x", digest="../../escape")])))
    got = found.look(memory=16)
    assert {r["name"] for r in got["readers"] if not r["why"]} == {"Good-8B", "qwen3:4b"}
    assert {r["name"] for r in got["readers"] if r["why"]} == {"DeepSeek-R1-Distill", "short"}
    assert all(r["why"] for r in found.look(memory=3)["readers"])                      # too big for a small computer
    assert [r["name"] for r in found.look(16, person / ".ollama/models")["readers"]] == ["qwen3:4b"]


def test_choices_are_kept_and_their_files_are_never_deleted(person):
    model = person / ".lmstudio/models/a/Good-8B.gguf"
    gguf(model)
    app = server.create_app()
    web = TestClient(app, base_url="http://127.0.0.1", headers={"x-hog-studio": "1"})
    assert not web.get("/api/state").json()["setup"]["done"]
    assert len(web.post("/api/setup/look", json={}).json()["readers"]) == 1
    assert web.post("/api/setup/save", json=dict(reader=0)).json()["reader"] == "Good-8B"
    state = web.get("/api/state").json()
    assert state["best"] == "own" and state["planners"][0]["name"] == "Good-8B" and state["setup"]["done"]
    p = app.state.lib.add(Path(__file__).parent.parent / "examples/lantern-road.epub")
    assert p.planner == "own"
    assert web.delete("/api/ai").status_code == 200 and model.exists()
    model.unlink()                                            # deleted in the other app: fall back, don't break
    assert p.planner == director.best()
    with pytest.raises(director.DirectorError):
        app.state.ai.load("own")
    assert web.post("/api/setup/place", json=dict(folder=str(person))).status_code == 400   # a book is here already


def test_files_can_live_in_another_folder(person):
    other = person / "Other drive"
    (other / "models").mkdir(parents=True)
    app = server.create_app()
    web = TestClient(app, base_url="http://127.0.0.1", headers={"x-hog-studio": "1"})
    assert web.post("/api/setup/place", json=dict(folder=str(person / "nowhere"))).status_code == 400
    got = web.post("/api/setup/place", json=dict(folder=str(other))).json()
    assert Path(got["folder"]) == other / "HogStudio" == library.home() and app.state.ai.dir == other / "HogStudio/models/director"
    os.rename(other, person / "unplugged")
    assert library.home() == library.base() and choices.follow(library.base())[1] == str(other / "HogStudio")


@pytest.mark.skipif(sys.platform == "win32", reason="uses a small shell script")
def test_their_own_qwen_does_the_talking(person):
    top = person / "MyVoice"
    env, voice = top / ".venv", top / "voices/Me Reading"
    fake = env / "lib/python3.12/site-packages/faster_qwen3_tts"
    for d in (env / "bin", voice, fake, person / ".cache/huggingface/hub" / found.QWEN_TTS / "snapshots/x"):
        d.mkdir(parents=True)
    (person / ".cache/huggingface/hub" / found.QWEN_TTS / "snapshots/x/model.safetensors").touch()
    (voice / "reference.wav").write_bytes(b"RIFF")
    (voice / "reference.txt").write_text("My words.")
    (fake / "__init__.py").write_text("import os, numpy as np\nclass FasterQwen3TTS:\n  @classmethod\n  def from_pretrained(c, n):\n    print('noise'); assert os.environ['HF_HUB_OFFLINE'] == '1'; return c()\n"
                                      "  def generate_voice_clone(self, text, language, ref_audio, ref_text, temperature):\n    print('noise')\n    if text == 'bad': raise RuntimeError('out of memory')\n    if text == 'die': os._exit(3)\n    return [np.full(1200, .5, 'float32')], 24000\n")
    exe = env / "bin/python"
    exe.write_text(f'#!/bin/sh\nPYTHONPATH="{fake.parent}" exec "{sys.executable}" "$@"\n')
    exe.chmod(0o755)
    got = found.look(16)["own"]
    assert got[0]["names"] == ["Me Reading"] and got[0]["model"]
    root = library.home()
    choices.Choices(root).save(own=got[0])
    v = voices.Voices(root)
    engine, name = v.pick("qwen:Me Reading")
    engine.load()
    sound, rate = engine.say("Hello.", name, 1)
    assert len(sound) == 1200 and rate == 24000 and float(sound[0]) == .5
    with pytest.raises(voices.VoiceError, match="out of memory"):
        engine.say("bad", name, 1)
    assert len(engine.say("Again.", name, 1)[0]) == 1200      # one bad line doesn't stop it
    helper = engine.model
    with pytest.raises(voices.VoiceError, match="stopped working"):
        engine.say("die", name, 1)
    v.rest()
    assert helper.proc.poll() is not None
