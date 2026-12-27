"""Join scenes, captions and narration into a 1080p MP4 and a titled thumbnail."""
from __future__ import annotations

import subprocess
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import media
from .paint import BAYER, FPS as FPS2D, H, W, Scene

FONT = Path(__file__).parent / "fonts" / "PixelifySans.ttf"
CREAM, DIM, GOLD, DARK = (255, 244, 220), (150, 146, 156), (255, 204, 112), (14, 12, 24)
FADE = 0.6


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), size, layout_engine=ImageFont.Layout.BASIC)   # no joined letters: its fi and fl look like a capital A


def wrap(text: str, f, width: int) -> list[str]:
    rows, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and f.getlength(trial) > width:
            rows.append(cur)
            cur = word
        else:
            cur = trial
    return rows + [cur]


def ink(d: ImageDraw.ImageDraw, xy, text, f, fill):
    d.text(xy, text, font=f, fill=fill, stroke_width=1, stroke_fill=DARK)


class Captions:
    """Up to two rows near the bottom. Words turn from grey to cream as they are spoken."""

    def __init__(self, cues: list[dict]):
        self.cues, self.f, self.i, self.last = cues, font(16), 0, (None, None)

    def draw(self, img: np.ndarray, t: float):
        while self.i < len(self.cues) - 1 and t >= self.cues[self.i + 1]["start"]:
            self.i += 1
        c = self.cues[self.i] if self.cues else None
        if not c or t < c["start"] or t > c["end"] + .35:
            return
        words = c["text"].split()
        share = (t - c["start"]) / max(.05, c["end"] - c["start"]) * sum(len(w) + 1 for w in words)
        said, count = 0, 0
        for w in words:
            if count > share:
                break
            count += len(w) + 1
            said += 1
        key = (self.i, said)
        if self.last[0] != key:
            box = Image.new("RGBA", (W, 48))
            d = ImageDraw.Draw(box)
            d.fontmode = "1"
            size = lambda text: self.f.getlength(text) + text.count(" ")   # one extra pixel between words
            rows, n, room = wrap(c["text"], self.f, W - 60)[:3], 0, W - 60
            while len(rows) > 1 and len(wrap(c["text"], self.f, room - 12)) == len(rows):
                room -= 12                                   # even out the row lengths
                rows = wrap(c["text"], self.f, room)
            widest = max(size(r) for r in rows)
            top = 48 - 17 * len(rows)
            back = [(W - widest) // 2 - 8, top - 4 if len(rows) < 3 else 0, (W + widest) // 2 + 8, 47]
            d.rectangle(back, fill=(*DARK, 170))
            for j, row in enumerate(rows):
                x = (W - size(row)) // 2
                for w in row.split():
                    d.text((x, top + j * 17 - 3), w, font=self.f, fill=CREAM if n < said else DIM)
                    x += self.f.getlength(w + " ") + 1
                    n += 1
            a = np.asarray(box).astype(np.uint16)
            self.last = (key, (a[..., :3], a[..., 3:4]))
        pic, alpha = self.last[1]
        y = H - 52
        img[y:y + 48] = (img[y:y + 48] * (255 - alpha) + pic * alpha) // 255


def title_card(img: np.ndarray, book: str, chapter: str, strength: float = 1.0) -> np.ndarray:
    out = Image.fromarray((img * (1 - .5 * strength)).astype(np.uint8))
    if strength > .35:
        d = ImageDraw.Draw(out)
        d.fontmode = "1"
        size = 44
        while size > 20 and (len(wrap(chapter, font(size), W - 70)) > 3 or max(font(size).getlength(w) for w in chapter.split()) > W - 60):
            size -= 4
        f, small = font(size), font(20)
        rows = wrap(chapter, f, W - 70)[:4]
        y = H // 2 - (len(rows) * size + 26) // 2
        name = wrap(book, small, W - 80)[0]
        ink(d, ((W - small.getlength(name)) // 2, y - 6), name, small, GOLD)
        d.rectangle((W // 2 - 40, y + 20, W // 2 + 40, y + 21), fill=GOLD)
        for i, r in enumerate(rows):
            ink(d, ((W - f.getlength(r)) // 2, y + 26 + i * size), r, f, CREAM)
    return np.asarray(out).copy()


class Flat:
    """2D scenes, painted right here."""
    fps = FPS2D

    def frames(self, s: dict, count: int, length: float, cancelled=None):
        scene = Scene(s["place"], s["time"], s["weather"], s["people"], s["seed"])
        for i in range(count):
            yield scene.frame(i / self.fps, length)


class Deep:
    """3D scenes, drawn by the app window."""
    def __init__(self, drawer):
        from .draw3d import FPS
        self.drawer, self.fps = drawer, FPS

    def frames(self, s, count, length, cancelled=lambda: False):
        return self.drawer.frames(s, count, length, cancelled)


def render(out: Path, wav: Path, scenes: list[dict], cues: list[dict], timing: dict, book: str, chapter: str, look,
           progress=lambda text, part=None, **more: None, cancelled=lambda: False):
    from .library import Cancelled
    fps, seconds = look.fps, timing["seconds"]
    total = max(1, int(round(seconds * fps)))
    title_end = timing["lines"][1]["start"] if len(timing["lines"]) > 1 else seconds
    title_end = min(max(title_end, 1.5), 8.0)
    captions = Captions(cues)
    # Each scene covers its own frames plus a few more, which dissolve into the next one.
    first = [min(total, int(np.ceil(s["start"] * fps - 1e-6))) for s in scenes] + [total]
    extra = int(FADE * fps)
    tmp = out.with_suffix(".part.mp4")
    enc = media.popen(["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-i", str(wav),
                       "-map", "0:v", "-map", "1:a", "-vf", "scale=1920:1080:flags=neighbor:out_color_matrix=bt709,format=yuv420p", "-r", "24",
                       "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", *media.video_encoder(),
                       "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                       "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", "-metadata", f"title={chapter}", str(tmp)],
                      stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    errors: list[bytes] = []
    reader = threading.Thread(target=lambda: errors.append(enc.stderr.read()), daemon=True)   # a full pipe would freeze FFmpeg
    reader.start()
    tail: list[np.ndarray] = []
    cover, cover_at = None, int(min(2.0, max(0, seconds - .5)) * fps)
    try:
        for k, s in enumerate(scenes):
            own = first[k + 1] - first[k]
            if own <= 0:
                continue
            more = extra if first[k + 1] < total and not scenes[k + 1].get("cut") else 0
            fading, tail = tail, []
            for j, pic in enumerate(look.frames(s, own + more, (own + more) / fps, cancelled)):
                if j >= own:
                    tail.append(pic)
                    continue
                i = first[k] + j
                t = i / fps
                if j % 12 == 0:
                    if cancelled():
                        raise Cancelled
                    progress(f"Drawing the video, {int(t) // 60}:{int(t) % 60:02d} of {int(seconds) // 60}:{int(seconds) % 60:02d}", i / total, frame=pic)
                img = np.array(pic)
                if cover is None or i == cover_at:
                    cover = img.copy()
                if j < len(fading):                            # dissolve through a dither pattern
                    np.copyto(img, fading[j], where=(BAYER[:, :W] > j / len(fading))[..., None])
                if t < title_end:
                    img = title_card(img, book, chapter, min(1, t / .5, (title_end - t) / .5))
                else:
                    captions.draw(img, t)
                edge = min(1, (t + 1 / fps) / .5, (seconds - t) / .8)
                if edge < 1:
                    img = (img * max(0, edge)).astype(np.uint8)
                enc.stdin.write(img.tobytes())
        enc.stdin.close()
        code = enc.wait()
    except (BrokenPipeError, OSError):
        code = enc.wait() or 1
    except BaseException:
        enc.kill()
        enc.wait()
        tmp.unlink(missing_ok=True)
        raise
    reader.join(5)
    if code:
        tmp.unlink(missing_ok=True)
        raise media.broken(b"".join(errors).decode("utf-8", "replace"))
    Image.fromarray(title_card(cover, book, chapter)).resize((W * 4, H * 4), Image.NEAREST).save(out.with_suffix(".png"))
    media.swap(tmp, out)
