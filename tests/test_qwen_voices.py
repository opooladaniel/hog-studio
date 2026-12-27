"""The ready-made Qwen voices, tested with a stand-in for speech.cpp that can break in the ways a real program does."""
import sys
import textwrap

import numpy as np
import pytest

from hogstudio import voices as V
from hogstudio.library import Cancelled

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script, which Windows can't start by itself")
STAND_IN = '''
import base64, json, math, struct, sys, time
device, how = sys.argv[sys.argv.index("--device") + 1], open(__file__ + ".how").read()
if how == "no graphics" and device == "auto": sys.exit(1)
if how == "never starts": sys.exit(1)
if how == "slow start": time.sleep(60)
print(json.dumps(dict(type="ready", model=dict(device="CPU" if device == "cpu" else "Vulkan0"))), flush=True)
for line in sys.stdin:
    x = json.loads(line)
    if how == "breaks on graphics" and device == "auto": sys.exit(1)
    if how == "refuses": print(json.dumps(dict(type="error", id="1", error={})), flush=True); continue
    if how == "goes quiet": time.sleep(60)
    n = int(24000 * len(x["text"]) / 15)
    pcm = bytes(48000) + b"".join(struct.pack("<h", int(8000 * math.sin(i * .05))) for i in range(n))
    print(json.dumps(dict(type="chunk", id="1", pcm=base64.b64encode(pcm).decode())), flush=True)
    print(json.dumps(dict(type="end", id="1", asked=x)), flush=True)
'''
LINE = "The gate groaned open, and light spilled in."


@pytest.fixture
def speech(tmp_path, monkeypatch):
    s = V.Speech(tmp_path)
    exe = tmp_path / "speech"
    exe.write_text(f"#!{sys.executable}\n" + textwrap.dedent(STAND_IN))
    exe.chmod(0o755)
    (tmp_path / "speech.how").write_text("")
    monkeypatch.setattr(V.Speech, "_exe", property(lambda self: exe))
    monkeypatch.setattr(V.Speech, "_need", lambda self: [])
    s.dir.mkdir(parents=True)
    s.how = lambda how: (tmp_path / "speech.how").write_text(how)
    yield s
    s.stop()


def test_it_speaks_and_the_silence_in_front_is_cut(speech):
    speech.load()
    sound, rate = speech.say(LINE, "ryan", 1.0)
    assert rate == 24000 and abs(len(sound) / rate - len(LINE) / 15) < .2 and speech.device == "Vulkan0"
    quick, _ = speech.say(LINE, "ryan", 1.5)
    assert abs(len(quick) / len(sound) - 1 / 1.5) < .06 and np.abs(quick).max() > .1


@pytest.mark.parametrize("how", ["no graphics", "breaks on graphics"])
def test_a_graphics_chip_that_fails_falls_back_to_the_processor(speech, how):
    speech.how(how)
    speech.load()
    assert len(speech.say(LINE, "aiden", 1.0)[0]) and speech.device == "CPU"


def test_it_says_so_when_it_can_not_start_or_speak(speech):
    speech.how("never starts")
    with pytest.raises(V.VoiceError, match="could not start"):
        speech.load()
    speech.how("refuses")
    speech.load()
    with pytest.raises(V.VoiceError, match="stopped working"):
        speech.say(LINE, "ryan", 1.0)
    assert speech.proc is None
    speech.how("")
    speech.load()                                             # and it recovers
    assert len(speech.say(LINE, "ryan", 1.0)[0])


@pytest.mark.parametrize("how", ["slow start", "goes quiet"])
def test_stop_works_while_it_is_silent(speech, how):
    import time
    speech.how(how)
    began = time.monotonic()
    stop = lambda: time.monotonic() - began > 1.5
    with pytest.raises(Cancelled):
        speech.load(cancelled=stop)
        speech.say(LINE, "ryan", 1.0)
    assert time.monotonic() - began < 6 and speech.proc is None


def test_unknown_voices_are_refused_and_every_voice_has_a_sample(speech):
    with pytest.raises(V.VoiceError):
        speech.say(LINE, "nobody", 1.0)
    got = speech.voices()
    assert not got or len(got) == 9 and all(v["sample"] for v in got)
