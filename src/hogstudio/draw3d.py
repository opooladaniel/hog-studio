"""Hands 3D scenes to whichever window is open to draw them, and takes the finished frames back in order.

The drawing itself is three.js in web/three/. The app window does it. On the command line, a hidden
Chrome or Edge does it instead. Work goes out in small pieces, so a closed window only loses one piece.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from . import media
from .paint import H, W

FPS = 24
SIZE = H * W * 3
PIECE = 24                                # frames in one request
AHEAD = 3                                 # pieces drawn before they are needed


class DrawError(RuntimeError):
    pass


class Drawer:
    def __init__(self):
        self.cv = threading.Condition()
        self.todo: list[dict] = []
        self.out: dict[int, dict] = {}
        self.next = 1
        self.seen = 0.0

    # ---- called by the web server for the drawing window
    def take(self, wait: float = 20) -> dict | None:
        end = time.monotonic() + wait
        with self.cv:
            while True:
                self.seen = time.monotonic()
                for job in self.out.values():               # a window that closed never answers: give its piece away
                    if job["state"] == "out" and time.monotonic() - job["at"] > 90:
                        job["state"] = "waiting"
                        self.todo.insert(0, job)
                if self.todo:
                    job = self.todo.pop(0)
                    job.update(state="out", at=time.monotonic())
                    return {k: job[k] for k in ("id", "scene", "from", "fps", "count", "length")}
                if time.monotonic() >= end:
                    return None
                self.cv.wait(min(1.0, max(.01, end - time.monotonic())))

    def give(self, job_id: int, data: bytes, problem: str = ""):
        with self.cv:
            self.seen = time.monotonic()
            job = self.out.get(job_id)
            if not job or job["state"] == "done":
                return
            if not problem and len(data) != job["count"] * SIZE:
                problem = "The drawing window sent an incomplete picture."
            job.update(state="done", data=data, problem=problem)
            self.todo = [j for j in self.todo if j is not job]
            self.cv.notify_all()

    # ---- called by the video maker
    def _ask(self, scene, start, count, length) -> dict:
        with self.cv:
            job = {"id": self.next, "scene": scene, "from": start, "fps": FPS, "count": count, "length": length, "state": "waiting"}
            self.next += 1
            self.todo.append(job)
            self.out[job["id"]] = job
            self.cv.notify_all()
            return job

    def _wait(self, job, cancelled, patience=45.0) -> bytes:
        began = time.monotonic()
        with self.cv:
            while job["state"] != "done":
                if cancelled():
                    from .library import Cancelled
                    raise Cancelled
                if time.monotonic() - max(self.seen, began) > patience and job["state"] == "waiting":
                    raise DrawError("3D scenes need the Hog Studio window to stay open. Open it and try again, or choose 2D scenes.")
                if job["state"] == "out" and time.monotonic() - job["at"] > 300:
                    raise DrawError("3D drawing stopped answering. Try again, or choose 2D scenes.")
                self.cv.wait(.5)
        if job["problem"]:
            raise DrawError(f"This computer couldn't draw the 3D scene. Choose 2D scenes instead. ({job['problem']})")
        return job["data"]

    def frames(self, scene: dict, count: int, length: float, cancelled=lambda: False):
        """Yield count pictures of a scene, 24 a second, asking for a few pieces ahead."""
        spec = {k: v for k, v in scene.items() if k not in ("start", "where", "cut")}
        starts = list(range(0, count, PIECE))
        jobs: list[dict] = []
        try:
            for i, at in enumerate(starts):
                while len(jobs) < AHEAD and i + len(jobs) < len(starts):
                    s = starts[i + len(jobs)]
                    jobs.append(self._ask(spec, s / FPS, min(PIECE, count - s), length))
                data = np.frombuffer(self._wait(jobs[0], cancelled), np.uint8).reshape(-1, H, W, 3)
                with self.cv:
                    self.out.pop(jobs.pop(0)["id"], None)
                yield from data
        finally:
            with self.cv:
                for job in jobs:
                    self.out.pop(job["id"], None)
                    self.todo = [j for j in self.todo if j is not job]


def find_browser() -> str | None:
    """Chrome, Edge or Chromium, for drawing 3D without the app window."""
    if os.environ.get("HOGSTUDIO_BROWSER"):
        return os.environ["HOGSTUDIO_BROWSER"]
    places = []
    for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        root = os.environ.get(base)
        if root:
            places += [Path(root) / "Google/Chrome/Application/chrome.exe", Path(root) / "Microsoft/Edge/Application/msedge.exe"]
    places += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"), Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    found = next((str(p) for p in places if p.is_file()), None)
    return found or next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"))), None)


class HiddenWindow:
    """A browser with no visible window that draws until the with-block ends."""

    def __init__(self, url: str):
        self.url = url

    def __enter__(self):
        exe = find_browser()
        if not exe:
            raise DrawError("3D scenes on the command line need Chrome or Edge. Install one, or add --look 2d.")
        self.folder = tempfile.mkdtemp(prefix="hogstudio-")
        args = [exe, "--headless=new", f"--user-data-dir={self.folder}", "--no-first-run", "--no-default-browser-check",
                "--disable-extensions", "--mute-audio", "--enable-unsafe-swiftshader", self.url]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            args.insert(2, "--no-sandbox")                    # Chrome refuses to start as root otherwise
        self.p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **media._HIDE)
        return self

    def __exit__(self, *_):
        self.p.terminate()
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()
        shutil.rmtree(self.folder, ignore_errors=True)
