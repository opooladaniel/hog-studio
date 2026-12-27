import numpy as np
import pytest

from hogstudio import voices as V


class FakeVoice:
    """Hums for a time that matches the text, so tests need no model."""
    name = "kokoro"

    def __init__(self):
        self.said = []

    def voices(self):
        return [dict(id="kokoro:af_heart", name="Test"), dict(id="kokoro:bm_george", name="Other")]

    def key(self, voice):
        return "fake/" + voice

    def load(self, progress=None, cancelled=None):
        pass

    def ready(self):
        return True

    def say(self, text, voice, speed):
        self.said.append(text)
        n = int(24000 * max(.2, len(text) / 15) / speed)
        return (np.sin(np.arange(n) * .05) * .2).astype(np.float32), 24000


@pytest.fixture
def book(tmp_path):
    from make_sample import build
    build(tmp_path / "sample.epub")
    return tmp_path / "sample.epub"


@pytest.fixture
def fake(tmp_path):
    v = V.Voices(tmp_path / "home")
    v.engines = {"kokoro": FakeVoice()}
    return v


@pytest.fixture
def project(tmp_path, book):
    from hogstudio.library import Library
    return Library(tmp_path / "home").add(book)
