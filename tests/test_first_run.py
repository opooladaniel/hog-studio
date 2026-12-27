"""What happens on somebody else's computer: broken tools, bad connections, stopped work, and clear answers about all of it."""
import hashlib
import http.server
import json
import re
import threading
import time
from pathlib import Path

import pytest

from hogstudio import fetch, media
from hogstudio import voices as V
from hogstudio.library import Cancelled, plain


@pytest.fixture
def fresh_ffmpeg():
    media.ffmpeg.cache_clear()
    yield
    media.ffmpeg.cache_clear()


def test_a_broken_ffmpeg_on_the_computer_is_never_used(monkeypatch, fresh_ffmpeg):
    import imageio_ffmpeg
    ours = imageio_ffmpeg.get_ffmpeg_exe()
    monkeypatch.setattr(media.shutil, "which", lambda name: "/broken/ffmpeg")
    assert media.ffmpeg() == ours


def test_a_working_ffmpeg_is_used_if_ours_is_blocked(monkeypatch, fresh_ffmpeg):
    import imageio_ffmpeg
    ours = imageio_ffmpeg.get_ffmpeg_exe()
    monkeypatch.setattr(imageio_ffmpeg, "get_ffmpeg_exe", lambda: "/blocked/ffmpeg")
    monkeypatch.setattr(media.shutil, "which", lambda name: ours)
    assert media.ffmpeg() == ours
    media.ffmpeg.cache_clear()
    monkeypatch.setattr(media.shutil, "which", lambda name: None)
    with pytest.raises(media.MediaError, match="Install Hog Studio again") as e:
        media.ffmpeg()
    assert "/blocked/ffmpeg" in e.value.detail


# ---- downloads
DATA = bytes(range(256)) * 12000                              # 3 MB


@pytest.fixture
def site(monkeypatch):
    """A download site that can drop the connection part of the way."""
    monkeypatch.setattr(fetch, "PAUSE", .1)
    box = dict(drops=0, asked=[], ranges=True)

    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            box["asked"].append(self.headers.get("Range"))
            at = int(re.search(r"\d+", self.headers["Range"])[0]) if self.headers.get("Range") and box["ranges"] else 0
            self.send_response(206 if at else 200)
            self.send_header("Content-Length", str(len(DATA) - at))
            self.end_headers()
            drop, box["drops"] = box["drops"] > 0, box["drops"] - 1
            self.wfile.write(DATA[at:at + 1_000_000] if drop else DATA[at:])
            if drop:
                self.connection.close()

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    box["url"] = f"http://127.0.0.1:{s.server_port}/x"
    yield box
    s.shutdown()


def get(site, to, **more):
    fetch.download(site["url"], to, more.pop("sha", hashlib.sha256(DATA).hexdigest()), len(DATA), name="the voice", **more)


@pytest.mark.parametrize("ranges", [True, False])
def test_a_dropped_download_carries_on(site, tmp_path, ranges):
    site.update(drops=2, ranges=ranges)
    seen = []
    get(site, tmp_path / "f", progress=lambda text, part=None, done=0, size=0: seen.append((text, done, size)))
    assert (tmp_path / "f").read_bytes() == DATA and len(site["asked"]) == 3 and site["asked"][1].startswith("bytes=")
    assert seen[-1][1:] == (len(DATA), len(DATA)) and any("connection dropped" in text for text, *_ in seen)


def test_a_stopped_download_carries_on_next_time(site, tmp_path):
    calls = iter([False, False, True])
    with pytest.raises(Cancelled):
        get(site, tmp_path / "f", cancelled=lambda: next(calls))
    kept = (tmp_path / "f.part").stat().st_size
    assert kept > 0 and not (tmp_path / "f").exists()
    get(site, tmp_path / "f")
    assert site["asked"][1] == f"bytes={kept}-" and (tmp_path / "f").read_bytes() == DATA


def test_bad_downloads_are_explained(site, tmp_path, monkeypatch):
    with pytest.raises(fetch.FetchError, match="damaged"):
        get(site, tmp_path / "f", sha="0" * 64)
    assert not list(tmp_path.iterdir())
    site["drops"] = 99
    monkeypatch.setattr(fetch, "PAUSE", 0)
    site["ranges"] = False
    with pytest.raises(fetch.FetchError, match="Check your internet"):
        get(site, tmp_path / "f")
    monkeypatch.setattr(fetch.shutil, "disk_usage", lambda p: type("U", (), dict(free=1_000_000)))
    with pytest.raises(fetch.FetchError, match="enough space"):
        get(site, tmp_path / "g")


# ---- the finished files
def test_finished_files_have_plain_names(project, fake):
    project.update_chapter(3, title='What: the "Sea" Kept?')
    project.narrate(3, fake)
    project.publish(3)
    mp3 = project.finished / "02 What the Sea Kept.mp3"
    assert mp3.exists() and mp3.with_suffix(".srt").exists() and project.finished.name == "The Lantern Road"
    old = mp3.read_bytes()
    project.data["speed"] = 1.5
    project.narrate(3, fake)
    project.publish(3)
    assert mp3.read_bytes() != old and mp3.read_bytes() == project.path("audio", 3, "mp3").read_bytes()
    project.update_chapter(3, title="The Sea")
    project.publish(3)
    assert sorted(f.name for f in project.finished.iterdir()) == ["02 The Sea.mp3", "02 The Sea.srt"]


def test_deleting_a_book_leaves_other_files_alone(tmp_path, project, fake):
    from hogstudio.library import Library
    lib = Library(tmp_path / "home")
    p = lib.get(project.id)
    p.narrate(3, fake)
    p.publish(3)
    mine = p.finished / "my notes.txt"
    mine.write_text("x")
    lib.remove(p.id)
    assert mine.exists() and not list(mine.parent.glob("*.mp3"))


def test_names_every_system_accepts():
    assert plain("CON", 80) == "CON_" and plain(' a/b\\c:d*e?"f" . ', 80) == "a b c d e f" and plain("...", 80) == ""


def test_every_voice_has_a_sample(tmp_path):
    got = V.Kokoro(tmp_path).voices()
    assert len(got) == len(V.KOKORO_VOICES) and all(v["sample"] and v["group"] and v["short"] for v in got)


# ---- the work queue
@pytest.fixture
def client(tmp_path, fake):
    from fastapi.testclient import TestClient
    from hogstudio.server import create_app
    app = create_app(tmp_path / "home")
    app.state.jobs.voices = fake
    fake.engines["kokoro"].ready = lambda: True
    return TestClient(app, base_url="http://127.0.0.1", headers={"X-Hog-Studio": "1"})


def over(client):
    for _ in range(200):
        job = client.get("/api/jobs").json()[-1]
        if job["state"] not in ("waiting", "working"):
            return job
        time.sleep(.05)
    raise AssertionError("still working")


def test_a_failure_says_what_and_where_and_can_be_tried_again(client, book, fake, monkeypatch):
    bid = client.post("/api/books", files={"file": ("a.epub", book.read_bytes())}).json()["id"]
    good = media.run

    def bad(args):
        raise media.broken("Shim: Could not create process with command")
    monkeypatch.setattr(media, "run", bad)
    client.post(f"/api/books/{bid}/make", json=dict(chapters=[3], what="audio"))
    job = over(client)
    assert job["state"] == "failed" and "Try again" in job["text"] and "Shim" not in job["text"]
    assert "Shim" in job["detail"] and "Read the story aloud" in job["detail"] and [s["state"] for s in job["steps"]] == ["failed"]
    monkeypatch.setattr(media, "run", good)
    client.post(f"/api/jobs/{job['id']}/again")
    job = over(client)
    assert job["state"] == "done" and [j["state"] for j in client.get("/api/jobs").json()] == ["done"]


def test_downloads_are_steps_of_their_own_and_come_first(client, book, fake):
    bid = client.post("/api/books", files={"file": ("a.epub", book.read_bytes())}).json()["id"]
    voice = fake.engines["kokoro"]
    voice.ready = lambda: False
    gate = threading.Event()

    def slow(say, stop):
        for i in range(400):
            say("Downloading the voice", i / 400, done=i * 1000, size=400000)
            if stop():
                raise Cancelled
            if gate.is_set():
                return
            time.sleep(.02)
    voice.fetch = slow
    client.post(f"/api/books/{bid}/make", json=dict(chapters=[3], what="audio"))
    time.sleep(.6)
    job = client.get("/api/jobs").json()[-1]
    assert [s["name"] for s in job["steps"]] == ["Download the voice", "Read the story aloud"]
    assert job["steps"][0]["size"] == 400000 and 0 < job["steps"][0]["done"] and job["steps"][1]["state"] == "waiting"
    client.post("/api/stop")
    assert over(client)["state"] == "stopped"
    gate.set()
    client.post(f"/api/jobs/{job['id']}/again")
    assert over(client)["state"] == "done"


def test_a_full_drive_is_explained():
    assert "drive is full" in str(media.broken("av_interleaved_write_frame(): No space left on device"))


def test_the_studio_is_honest_about_small_computers(monkeypatch):
    from hogstudio import director
    monkeypatch.setattr(director, "machine", lambda: ("win32", "x64"))
    monkeypatch.setattr(director, "graphics", lambda: "")
    monkeypatch.setattr(director, "memory", lambda: 15.8)
    assert director.best() == "small" and director.fit("good")[0] == "slow" and director.fit("small")[0] == "good"
    monkeypatch.setattr(director, "memory", lambda: 3.9)
    assert director.best() == "words" and director.fit("small")[0] == "no"


def test_the_page_never_allows_code_from_text(client):
    assert "unsafe" not in client.get("/").headers["content-security-policy"]


@pytest.mark.parametrize("gb, card, room, cores, name", [(31.8, "NVIDIA GeForce RTX 4080 SUPER", 16, 24, "strong"), (15.8, "", 0, 8, "middle"), (15.8, "NVIDIA GeForce MX450", 2, 8, "middle"),
                                                         (3.9, "", 0, 4, "light"), (7.7, "", 0, 2, "light"), (18.0, "Apple chip", 0, 10, "strong"), (8.0, "Apple chip", 0, 8, "middle")])
def test_every_computer_gets_a_level(monkeypatch, gb, card, room, cores, name):
    from hogstudio import director
    monkeypatch.setattr(director, "machine", lambda: ("win32", "x64"))
    monkeypatch.setattr(director, "graphics", lambda: card)
    monkeypatch.setattr(director, "_room", room)
    monkeypatch.setattr(director, "memory", lambda: gb)
    monkeypatch.setattr(director.os, "cpu_count", lambda: cores)
    got = director.level()
    assert got["name"] == name and {c["fit"] for c in got["can"]} <= {"good", "slow", "no"} and len(got["can"]) == 4


def test_every_character_has_every_picture():
    """A missing picture would quietly turn somebody into a person in a cloak."""
    from hogstudio import scenes
    folder = Path(__import__("hogstudio").__file__).parent / "web" / "three" / "people"
    index = json.loads((folder / "people.json").read_text())
    index = index.get("index", index)
    who = [f"{k}_{o}" for k in ("man", "woman") for o in scenes.OUTFITS] + ["robot", "creature", "boy_casual", "girl_casual"]
    poses = "stand talk walk walkb run runb fight magic sit kneel point think sad up back".split()
    assert not [f"{w}/{p}" for w in who for p in poses if f"{w}/{p}" not in index]
    from PIL import Image
    wide, tall = Image.open(folder / "people.png").size
    for name, (x, y, w, h, middle, hx, hy, ax, ay) in index.items():
        assert x + w <= wide and y + h <= tall and 0 <= hx < w and 0 <= ax < w and hy < h * .45, name
