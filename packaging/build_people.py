"""Pack the generated pixel-art people into the app: python packaging/build_people.py <folder of sprites> <picked.json>

The sprites were made once with FLUX.2 klein 4B and the pixel-art add-on minas2025/klein-4b-pixelart-lora (both Apache-2.0), with bright green
clothes and bright blue hair, so the app can give them any colour. This cleans them, finds those parts, the head and the hand, and writes
web/three/people/: people.png (the pictures), parts.png (which pixels are clothes, hair and skin) and people.json (where everything is)."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd

OUT = Path(__file__).parent.parent / "src/hogstudio/web/three/people"
EIGHT = np.ones((3, 3))


def hsv(a):
    r, g, b = (a[..., i].astype(float) for i in range(3))
    top, low = a[..., :3].max(-1).astype(float), a[..., :3].min(-1).astype(float)
    d = np.maximum(top - low, 1)
    h = np.where(top == r, ((g - b) / d) % 6, np.where(top == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    return h, (top - low) / np.maximum(top, 1), top


def tidy(im: Image.Image) -> np.ndarray:
    """Cut out what is left of the pink backdrop, and drop loose specks."""
    a = np.asarray(im.convert("RGBA")).copy()
    h, s, v = hsv(a)
    pink = (h > 285) & (h < 349) & (s > .3) & (v > 50)
    a[pink & (a[..., 3] > 0)] = 0
    solid = a[..., 3] > 127
    lab, n = nd.label(solid, EIGHT)
    if n > 1:
        size = np.bincount(lab.ravel())
        size[0] = 0
        a[(lab > 0) & (size[lab] < max(14, .012 * size.max()))] = 0
    a[..., 3] = np.where(a[..., 3] > 127, 255, 0)
    y, x = np.nonzero(a[..., 3])
    return a[y.min():y.max() + 1, x.min():x.max() + 1]


def parts(a: np.ndarray, base: str) -> np.ndarray:
    """1 clothes, 2 hair, 3 skin."""
    h, s, v = hsv(a)
    solid, out = a[..., 3] > 0, np.zeros(a.shape[:2], np.uint8)
    out[solid & (h >= 72) & (h <= 172) & (s > .25) & (v > 18)] = 1
    dull = solid & (h >= 60) & (h <= 185) & (s > .15) & (v > 36) & ~((v > 170) & (s < .25))   # greyish greens in the folds, when they touch the clothes
    out[nd.binary_propagation(out == 1, EIGHT, mask=dull | (out == 1))] = 1
    blue = solid & (h > 176) & (h <= 250) & (s > .5) & (v > 40)
    lab, n = nd.label(nd.binary_dilation(blue, EIGHT) & solid, EIGHT)
    if n and base != "robot":
        size = np.bincount(lab[blue], minlength=n + 1)
        size[0] = 0
        high = [0] + [np.nonzero(lab == i)[0].mean() / a.shape[0] for i in range(1, n + 1)]
        up = [i for i in range(1, n + 1) if high[i] < .5]
        if up:
            main = max(up, key=lambda i: size[i])
            near = nd.binary_dilation(lab == main, EIGHT, iterations=4)
            keep = [i for i in up if i == main or (near & (lab == i)).any() and high[i] < .4]
            out[blue & np.isin(lab, keep)] = 2
    if base not in ("robot", "creature"):
        out[solid & (out == 0) & ((h >= 6) & (h <= 37) & (v >= 224) & (s > .1) & (s < .5) | (h >= 3) & (h <= 27) & (v >= 165) & (s > .2) & (s < .62))] = 3
    return out


def shorter(a, m, cut=.115):
    """The generator sits people on bar stools. Take a band out of the shins and stool legs, so the seat is as high as a chair."""
    H = a.shape[0]
    top = int(H * .73)
    rows = [*range(top), *range(top + round(H * cut), H)]
    return a[rows], m[rows]


def smaller(a, m, k):
    H, W = a.shape[:2]
    y, x = ((np.arange(round(n * k)) + .5) / k for n in (H, W))
    y, x = y.astype(int).clip(0, H - 1), x.astype(int).clip(0, W - 1)
    return a[y][:, x], m[y][:, x]


def measure(a, m, pose):
    H, W = a.shape[:2]
    ink = a[..., 3] > 0
    middle = float(np.median(np.nonzero(ink[int(H * .2):int(H * .7)])[1]))
    ys, xs = np.nonzero(np.isin(m, (2, 3)) & (np.arange(H)[:, None] < H * .3))
    if len(ys) < 12:
        ys, xs = np.nonzero(ink[:int(H * .2)])
    head = float(np.median(xs)), float(np.median(ys))
    ys, xs = np.nonzero((m == 3) & (np.arange(H)[:, None] > head[1] + H * .08))
    if len(xs) < 4 and pose == "fight":                       # robots and the like have no skin to go by, and a sword reaches past the hand
        return middle, head, (W * .67, H * .42)
    if len(xs) < 4:
        ys, xs = np.nonzero(ink & (np.arange(H)[:, None] > H * .22) & (np.arange(H)[:, None] < H * .62))
    hand = float(xs.max() - 2), float(np.median(ys[xs > xs.max() - 5]))
    return middle, head, hand


def main(src: Path, picks: Path):
    chosen, sprites = json.loads(picks.read_text()), []
    for base, version in chosen.items():
        for f in [src / f"{base}__{version}.png", *sorted(src.glob(f"{base}_*.png"))]:
            pose = "stand" if "__" in f.stem else f.stem[len(base) + 1:]
            if "__" in f.stem and not f.stem.endswith(f"__{version}") or not pose.isalpha():
                continue
            a = tidy(Image.open(f))
            m = parts(a, base)
            if pose == "stand":
                usual = (m == 2).sum() or (a[:int(a.shape[0] * .16), :, 3] > 0).sum()
            elif pose == "kneel":                             # drawn a little too large: bring the head back to its usual size
                now = (m == 2).sum() or (a[:int(a.shape[0] * .16), :, 3] > 0).sum()
                if (k := (usual / max(now, 1)) ** .5) < .95:
                    a, m = smaller(a, m, max(k, .8))
            elif pose == "sit":
                a, m = shorter(a, m)
            sprites.append((f"{base}/{pose}", a, m))
    seen, clean = set(), []
    for s in sprites:
        if s[0] not in seen:
            seen.add(s[0])
            clean.append(s)
    clean.sort(key=lambda s: -s[1].shape[0])
    wide, x, y, row, spots = 2048, 0, 0, 0, {}
    for name, a, m in clean:
        h, w = a.shape[:2]
        if x + w + 1 > wide:
            x, y, row = 0, y + row + 1, 0
        spots[name] = (x, y)
        x, row = x + w + 1, max(row, h)
    pic, part = np.zeros((y + row, wide, 4), np.uint8), np.zeros((y + row, wide), np.uint8)
    index = {}
    for name, a, m in clean:
        (x, y), (h, w) = spots[name], a.shape[:2]
        pic[y:y + h, x:x + w], part[y:y + h, x:x + w] = a, m
        middle, head, hand = measure(a, m, name.split('/')[1])
        index[name] = [x, y, w, h, *(round(v, 1) for v in (middle, *head, *hand))]
    OUT.mkdir(parents=True, exist_ok=True)
    Image.fromarray(pic).save(OUT / "people.png", optimize=True)
    Image.fromarray(part * 80).save(OUT / "parts.png", optimize=True)
    (OUT / "people.json").write_text(json.dumps(index, separators=(",", ":")))
    print(len(index), "pictures,", round(sum(f.stat().st_size for f in OUT.iterdir()) / 1e6, 2), "MB", pic.shape)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
