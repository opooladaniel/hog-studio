"""FFmpeg and sound helpers."""
from __future__ import annotations

import functools
import os
import shutil
import subprocess
import time
import wave
from pathlib import Path

import numpy as np

_HIDE = {"creationflags": 0x08000000} if os.name == "nt" else {}   # no console window flashing on Windows


class MediaError(RuntimeError):
    """A plain message for the person. What FFmpeg really said is in `detail`."""

    def __init__(self, text: str, detail: str = ""):
        super().__init__(text)
        self.detail = detail


def works(exe: str) -> bool:
    """Does it really run? A name on the PATH can be a broken shortcut, or a build without the parts we need."""
    try:
        got = subprocess.run([exe, "-hide_banner", "-v", "error", "-encoders"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30, **_HIDE)
    except (OSError, subprocess.SubprocessError):
        return False
    return got.returncode == 0 and all(name in got.stdout for name in (b"libx264", b"libmp3lame", b" aac "))


@functools.lru_cache
def ffmpeg() -> str:
    """The studio's own FFmpeg. One installed on this computer is only used when ours is missing, and only if it works."""
    def places():
        try:
            import imageio_ffmpeg
            yield imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, RuntimeError, OSError):
            pass
        yield shutil.which("ffmpeg")
    tried = []
    for exe in places():
        if exe and exe not in tried:
            if works(exe):
                return exe
            tried.append(exe)
    raise MediaError("The part of the studio that writes sound and video files (FFmpeg) can't start. Your antivirus may have blocked it. Install Hog Studio again, then try once more.",
                     "Tried: " + (", ".join(tried) or "nothing was found"))


def popen(args: list[str], **kw) -> subprocess.Popen:
    return subprocess.Popen([ffmpeg(), "-hide_banner", "-nostdin", "-v", "error", "-y", *args], **_HIDE, **kw)


def broken(err: str) -> MediaError:
    if "No space left" in err or "not enough space" in err.lower():
        return MediaError("The drive is full. Free some space, then try again. Finished lines are kept.", err[-1500:])
    return MediaError("The sound or video file couldn't be written. Try again. If it keeps happening, copy the details and report the problem.", err[-1500:])


def run(args: list[str]):
    p = popen(args, stderr=subprocess.PIPE)
    err = p.communicate()[1].decode("utf-8", "replace").strip()
    if p.returncode:
        raise broken(err)


@functools.lru_cache
def video_encoder() -> list[str]:
    """Use the NVIDIA encoder when it really works on this computer, otherwise the CPU."""
    cpu = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-maxrate", "6M", "-bufsize", "12M"]
    if os.environ.get("HOGSTUDIO_ENCODER") == "cpu":
        return cpu
    gpu = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "25", "-b:v", "0", "-maxrate", "6M", "-bufsize", "12M"]
    try:
        run(["-f", "lavfi", "-i", "color=black:s=1920x1080:d=0.2", *gpu, "-f", "null", "-"])
        return gpu
    except (RuntimeError, OSError):
        return cpu


def swap(tmp: Path, dest: Path):
    """Put a finished file in place. On Windows that fails while a player has the old one open, so wait a moment for it."""
    for left in range(20, -1, -1):
        try:
            tmp.replace(dest)
            return
        except PermissionError as e:
            if not left:
                raise MediaError(f"{dest.name} is open in another program, so it couldn't be replaced. Close it there, then try again.", str(e)) from e
            time.sleep(.25)


def faster(sound: np.ndarray, rate: int, speed: float) -> np.ndarray:
    """Read quicker or slower without changing the pitch."""
    p = popen(["-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-", "-af", f"atempo={speed}", "-f", "f32le", "-"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = p.communicate(sound.astype("<f4").tobytes())
    if p.returncode:
        raise broken(err.decode("utf-8", "replace"))
    return np.frombuffer(out, "<f4").copy()


def write_wav(path: Path, samples: np.ndarray, rate: int):
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    tmp = path.with_suffix(".part")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    swap(tmp, path)


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    """16-bit mono samples and the rate."""
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2"), w.getframerate()
