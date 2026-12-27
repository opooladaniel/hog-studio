"""Pixel-art scenes drawn in code: no downloads, no AI images, no artist's work reused.

A Scene paints its layers once (sky, hills, buildings, ground) and then moves them at different
speeds, adding rain, snow, embers, glow and flicker. The canvas is 480x270, enlarged 4 times to 1080p.
"""
from __future__ import annotations

import math

import numpy as np
from .scenes import FLAT
from PIL import Image, ImageDraw

W, H, FPS = 480, 270, 12
WIDE = 620                                   # layers are wider than the frame, so they can slide
BAYER = np.tile((np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + .5) / 16, (H // 4 + 1, WIDE // 4))[:H, :WIDE]
YY, XX = np.mgrid[0:H, 0:W]
_vx, _vy = (XX / W - .5) * 1.7, (YY / H - .5) * 1.5
VIGNETTE = (256 * np.clip(1.04 - .42 * (_vx ** 2 + _vy ** 2), .35, 1)).astype(np.uint16)[..., None]


def rgb(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


# sky from top to horizon, the darkest near colour, light colour, windows lit?
TIME = {
    "night": dict(sky=["#0b1030", "#141b47", "#27306a", "#4a4a86"], ink="#080a18", haze="#3a4078", light="#ffb454", lit=1),
    "dawn": dict(sky=["#2d3a6e", "#6a5a94", "#d98a8a", "#ffd0a0"], ink="#1c1a34", haze="#b98596", light="#ffd9a0", lit=.4),
    "day": dict(sky=["#3f7fc4", "#69a6dc", "#a3cdea", "#dcecf0"], ink="#1f3340", haze="#93b9cc", light="#fff2c4", lit=0),
    "dusk": dict(sky=["#2a1f52", "#6b2f6b", "#d0564f", "#ffae5c"], ink="#170f26", haze="#93456a", light="#ffbf69", lit=.8),
}
GROUND = {"forest": "#22402f", "mountains": "#33463c", "village": "#4a4436", "city": "#3a3c4a", "castle": "#3d4a3c", "sea": "#c2a878",
          "desert": "#c98f4e", "snow": "#c9d8ea", "battlefield": "#4b3a30", "space": "#5a5470"}


class Layer:
    """A wide picture with see-through parts, and the lights that belong to it."""

    def __init__(self, img: Image.Image, slide: float):
        a = np.asarray(img.convert("RGBA"))
        self.rgb, self.mask, self.slide, self.lights = a[..., :3].copy(), a[..., 3] > 127, slide, []


class Scene:
    def __init__(self, place: str, time: str = "dusk", weather: str = "clear", people: int = 0, seed: int = 0):
        self.r = np.random.default_rng(seed + 7)
        place, people = FLAT.get(place, place), min(2, people)
        self.place, self.time, self.weather, self.people, self.seed = place, time, weather, people, seed
        self.t = TIME[time]
        self.ink, self.haze, self.light = rgb(self.t["ink"]), rgb(self.t["haze"]), rgb(self.t["light"])
        self.way = 1 if seed % 2 else -1
        self.indoor = place in {"room", "hall", "cave"}
        self.water = None
        self.layers: list[Layer] = []
        getattr(self, "_" + place)()
        self._glow()
        n = {"rain": 230, "snow": 170, "embers": 70}.get(weather, 0)
        if self.indoor and weather != "embers":
            n = 0
        if self.indoor and not n:
            self.weather, n = "dust", 40
        self.drops = self.r.random((n, 4))
        self.fog = self._fog() if weather == "fog" and not self.indoor else None

    # ------------------------------------------------------------ small tools
    def blank(self):
        img = Image.new("RGBA", (WIDE, H))
        return img, ImageDraw.Draw(img)

    def add(self, img, slide):
        self.layers.append(Layer(img, slide))
        return self.layers[-1]

    def shade(self, base, depth):
        """Colour of something at a distance: 0 is close and dark, 1 fades into the haze."""
        dim = {"night": .42, "dawn": .7, "day": 1, "dusk": .58}[self.time]
        return mix(mix(self.ink, base, dim), self.haze, depth)

    def gradient(self, stops, y0, y1):
        g = np.clip((np.arange(H)[:, None] - y0) / max(1, y1 - y0), 0, .9999) * (len(stops) - 1)
        g = np.broadcast_to(g, (H, WIDE))
        i = g.astype(int)
        f = np.floor((g - i) * 5 + BAYER) / 5
        s = np.array(stops, float)
        return (s[i] + (s[i + 1] - s[i]) * f[..., None]).astype(np.uint8)

    def curve(self, base, amp, step=0.0, waves=4):
        x = np.arange(WIDE)
        y = np.full(WIDE, float(base))
        for k in range(waves):
            y += amp / (k + 1.3) * np.sin(x / WIDE * math.tau * (1.1 + k * 1.7 + self.r.random()) + self.r.random() * math.tau)
        if step:
            y += np.repeat(self.r.integers(-1, 2, WIDE // 6 + 1), 6)[:WIDE] * step
        return y.astype(int)

    def peaks(self, base, height, n):
        pts = [(-20, base)]
        for i in range(n):
            x = (i + .2 + .6 * self.r.random()) * WIDE / n
            pts += [(x, base - height * (.55 + .45 * self.r.random())), (x + WIDE / n * .5, base - height * .25 * self.r.random())]
        xs, ys = zip(*pts + [(WIDE + 20, base)])
        y = np.interp(np.arange(WIDE), xs, ys)
        for k in (5, 11, 23):
            y += np.interp(np.arange(WIDE), np.arange(0, WIDE + k, k), self.r.normal(0, k / 6, len(range(0, WIDE + k, k))))
        return y.astype(int)

    def hill(self, y, colour, edge=None, slide=0.0, texture=.12):
        """Fill below a height line, lighter at the top edge, darker going down."""
        yy = np.arange(H)[:, None]
        down = np.clip((yy - y[None]) / 90, 0, 1)
        level = np.floor((1 - down) * 4 + BAYER * .9) / 4
        dark = np.array(mix(colour, self.ink, .55), float)
        a = dark + (np.array(colour, float) - dark) * level[..., None]
        a *= 1 + texture * (self.r.random((H, WIDE)) > .93)[..., None]
        rgba = np.zeros((H, WIDE, 4), np.uint8)
        rgba[..., :3] = np.clip(a, 0, 255)
        rgba[..., 3] = np.where(yy >= y[None], 255, 0)
        if edge is not None:
            for k in (0, 1):
                rows = np.clip(y + k, 0, H - 1)
                rgba[rows, np.arange(WIDE), :3] = mix(edge, colour, k * .5)
        img = Image.fromarray(rgba, "RGBA")
        return img, ImageDraw.Draw(img), y

    def sky(self, stars=None):
        top = [rgb(c) for c in self.t["sky"]]
        if self.weather in ("rain", "snow", "fog", "embers"):
            grey = {"rain": (58, 66, 88), "snow": (150, 165, 190), "fog": (150, 158, 172), "embers": (110, 48, 38)}[self.weather]
            top = [mix(c, mix(self.ink, grey, .85 if self.time != "night" else .5), .5) for c in top]
        a = self.gradient(top, 0, 205)
        img = Image.fromarray(a, "RGB").convert("RGBA")
        d = ImageDraw.Draw(img)
        clear = self.weather in ("clear", "embers")
        self.stars = []
        if self.time == "night" and clear if stars is None else stars:
            for _ in range(150):
                self.stars.append((int(self.r.integers(0, WIDE)), int(self.r.integers(0, 165)), self.r.random() * 6.3, self.r.random()))
        lay = Layer(img, .02)
        if clear or self.time != "night":
            x, y = int(self.r.integers(170, 450)), {"night": 52, "dawn": 158, "day": 40, "dusk": 160}[self.time]
            rad = {"night": 15, "dawn": 17, "day": 12, "dusk": 21}[self.time]
            col = {"night": (236, 236, 214), "dawn": (255, 226, 178), "day": (255, 248, 214), "dusk": (255, 206, 120)}[self.time]
            if clear or self.weather == "snow":
                d.ellipse((x - rad, y - rad, x + rad, y + rad), fill=col)
                if self.time == "night":
                    for cx, cy, cr in ((-5, -4, 3), (4, 3, 4), (-3, 7, 2)):
                        d.ellipse((x + cx - cr, y + cy - cr, x + cx + cr, y + cy + cr), fill=mix(col, (150, 150, 160), .35))
                lay = Layer(img, .02)
                lay.lights.append((x, y, 70 if self.time != "day" else 50, .55, col, 0))
            self.sun = (x, col)
        self.layers.append(lay)
        # Clouds: flat-bottomed heaps, far slower than the ground.
        img, d = self.blank()
        cloud = mix(top[2], (255, 255, 255) if self.time == "day" else top[3], .35)
        for _ in range(9 if self.weather == "clear" else 16):
            cx, cy, s = self.r.integers(-20, WIDE), int(self.r.integers(22, 120)), self.r.uniform(14, 40)
            low = mix(cloud, top[1], .35)
            one, d = self.blank()                             # drawn alone, so its flat base can't cut its neighbours
            for k in range(7):
                ox, rr = (k - 3) * s * .42, s * (.36 - .06 * abs(k - 3)) * self.r.uniform(.8, 1.15)
                d.ellipse((cx + ox - rr * 1.3, cy - rr, cx + ox + rr * 1.3, cy + rr), fill=low)
                d.ellipse((cx + ox - rr * 1.2, cy - rr, cx + ox + rr * 1.1, cy + rr * .35), fill=cloud)
            d.rectangle((0, cy + s * .18, WIDE, H), fill=(0, 0, 0, 0))
            img.alpha_composite(one)
        self.add(img, .06)

    def ground(self, base=206, amp=5, colour=None, slide=1.0):
        c = self.shade(rgb(colour or GROUND[self.place]), 0 if self.time != "day" else .05)
        img, d, y = self.hill(self.curve(base, amp, waves=3), c, mix(c, self.light, .22), texture=.2)
        for _ in range(150):                                 # tufts and stones
            x = int(self.r.integers(0, WIDE))
            yy = int(self.r.integers(y[x] + 3, H))
            s = 1 + (yy - y[x]) // 22
            d.line((x, yy, x + int(self.r.integers(-1, 2)) * s, yy - 2 * s), fill=mix(c, self.light if self.r.random() < .4 else self.ink, .3))
        return img, d, y

    def pine(self, d, x, foot, h, c):
        lit = mix(c, self.light, .16)
        d.rectangle((x - 1, foot - h * .2, x + 1, foot + 3), fill=mix(c, self.ink, .6))
        n = max(3, int(h / 9))
        for k in range(n):
            top, w = foot - h + k * h * .86 / n, h * .1 + k * h * .26 / n
            low = top + h * 1.2 / n + 2
            d.polygon([(x, top), (x - w, low), (x + w, low)], fill=c)
            d.line((x, top, x - w * .8, low - 1), fill=lit)

    def tree(self, d, x, foot, h, c):
        trunk = mix(c, self.ink, .6)
        d.line((x, foot + 2, x, foot - h * .6), fill=trunk, width=max(2, int(h / 14)))
        for ox, oy, k in ((-.22, .62, .24), (.22, .64, .23), (0, .8, .28), (-.1, .7, .22)):
            r = h * k
            d.ellipse((x + ox * h - r, foot - oy * h - r * .8, x + ox * h + r, foot - oy * h + r * .8), fill=c)
        d.ellipse((x - h * .24, foot - h * 1.0, x + h * .08, foot - h * .76), fill=mix(c, self.light, .16))

    def window(self, d, lay, x, y, w, h, glow=16, p=None):
        on = self.r.random() < (self.t["lit"] if p is None else p)
        d.rectangle((x, y, x + w - 1, y + h - 1), fill=self.light if on else mix(self.ink, self.haze, .25))
        if on:
            lay.append((x + w / 2, y + h / 2, glow, .55, self.light, self.r.random() * 6))

    def house(self, d, lights, x, foot, w, h, depth):
        wall = self.shade([(150, 118, 88), (130, 126, 118), (160, 140, 110), (118, 90, 76)][self.r.integers(4)], depth)
        roof = self.shade([(110, 58, 48), (72, 74, 96), (92, 72, 52)][self.r.integers(3)], depth)
        d.rectangle((x, foot - h, x + w, foot + 14), fill=wall)
        for k in range(0, w, 7):
            d.line((x + k, foot - h, x + k, foot + 4), fill=mix(wall, self.ink, .22))
        peak = h * self.r.uniform(.6, .9)
        d.polygon([(x - 5, foot - h + 1), (x + w * .5, foot - h - peak), (x + w + 5, foot - h + 1)], fill=roof)
        d.line((x - 5, foot - h + 1, x + w * .5, foot - h - peak), fill=mix(roof, self.light, .35))
        if self.r.random() < .6:
            cx = x + w * .72
            d.rectangle((cx, foot - h - peak * .9, cx + 4, foot - h - peak * .3), fill=mix(wall, self.ink, .4))
        for k in range(max(1, w // 16)):
            self.window(d, lights, int(x + 6 + k * 15), int(foot - h * .72), 6, 7)
        door = int(x + w * self.r.uniform(.3, .65))
        d.rectangle((door, foot - h * .42, door + 7, foot + 6), fill=mix(roof, self.ink, .5))

    def person(self, d, x, foot, h, face, colour, lantern=False):
        """A hooded traveller: a readable shape at any size, with nobody's likeness."""
        s = h / 40
        P = lambda pts: [(x + face * px * s, foot - py * s) for px, py in pts]
        dark, lit = mix(colour, self.ink, .45), mix(colour, self.light, .35)
        d.polygon(P([(-4, 0), (-1, 0), (-1, 9), (-4, 9)]), fill=mix(self.ink, colour, .15))
        d.polygon(P([(2, 0), (6, 0), (6, 1.6), (4.4, 2), (4.4, 9), (2, 9)]), fill=mix(self.ink, colour, .15))
        d.polygon(P([(-9, 6), (8, 6), (5, 29), (-4, 29)]), fill=dark)                     # cloak
        d.polygon(P([(1, 6), (8, 6), (5, 29), (2.6, 29)]), fill=colour)
        d.line(P([(8, 6), (5, 29)]), fill=lit)
        d.polygon(P([(-6, 27), (-5.4, 35), (-1.5, 40), (3.5, 39), (5.4, 34), (4.4, 28)]), fill=dark)   # hood
        d.polygon(P([(1, 29.5), (5, 30), (5.4, 34.5), (3, 36.5), (.8, 34)]), fill=self.shade((224, 176, 140), 0))
        d.line(P([(3.5, 39), (5.4, 34.6)]), fill=lit)
        if lantern:
            d.line(P([(4, 21), (13, 20)]), fill=colour, width=max(1, int(2 * s)))
            bx, by = P([(14, 15)])[0]
            d.rectangle((bx - 2 * s, by - 3 * s, bx + 2 * s, by + 3 * s), fill=self.light)
            return bx, by

    def cast(self, img, d, foot_at, h, lay_slide):
        """Put the people on a layer. Two people face each other."""
        lights = []
        cols = [(150, 52, 52), (60, 104, 140), (120, 100, 60), (92, 72, 130), (70, 120, 84)]
        start = int(self.r.integers(len(cols)))
        mid = WIDE // 2 + int(self.r.integers(-70, 71))
        spots = [(mid, self.way)] if self.people == 1 else [(mid - h * .62, 1), (mid + h * .62, -1)] if self.people else []
        for i, (x, face) in enumerate(spots):
            x = int(x)
            foot = foot_at(x)
            d.ellipse((x - h * .3, foot - 2, x + h * .3, foot + 3), fill=mix(self.ink, self.haze, .12))
            lamp = self.person(d, x, foot, h * (1 if i == 0 else .94), face, self.shade(cols[(start + i) % len(cols)], 0),
                               lantern=i == 0 and self.time in ("night", "dusk") and not self.indoor)
            if lamp:
                lights.append((*lamp, 46, .8, self.light, 1.7))
        lay = self.add(img, lay_slide)
        lay.lights += lights
        return lay

    # ------------------------------------------------------------ places
    def _far(self, height=70, depth=.72, base=190):
        c = self.shade((96, 104, 128), depth)
        img, _, _ = self.hill(self.peaks(base, height, 6), c, mix(c, self.light, .25))
        self.add(img, .14)

    def _forest(self):
        self.sky()
        self._far(60, .78)
        for k, (n, h, depth, foot, slide) in enumerate(((60, 62, .62, 196, .3), (34, 98, .36, 210, .52), (13, 168, .12, 226, .78))):
            c = self.shade((58, 104, 74), depth)
            img, d, y = self.hill(self.curve(foot, 4), c)
            for i in range(n):
                x = int((i + self.r.random()) * WIDE / n)
                hh = h * self.r.uniform(.72, 1.15)
                if k == 2 and abs(x - WIDE / 2) < 95:         # keep a clearing for the people
                    continue
                self.pine(d, x, y[min(max(x, 0), WIDE - 1)] + 3, hh, mix(c, self.ink, self.r.random() * .22))
            self.add(img, slide)
        img, d, y = self.ground(218, 4)
        self.cast(img, d, lambda x: y[x] + 7, 58, 1)

    def _mountains(self):
        self.sky()
        for height, depth, base, slide in ((118, .74, 196, .1), (84, .48, 204, .24)):
            c = self.shade((104, 110, 132), depth)
            line = self.peaks(base, height, 5)
            img, d, _ = self.hill(line, c, mix(c, self.light, .4))
            cap = np.asarray(img).copy()
            yy = np.arange(H)[:, None]
            snow = (yy >= line) & (yy < line + 5 + (BAYER * 16).astype(int)) & (line < base - height * .5)
            cap[snow, :3] = mix((226, 232, 244), self.haze, .35 if self.time == "day" else .5)
            self.add(Image.fromarray(cap, "RGBA"), slide)
        c = self.shade((70, 98, 76), .22)
        img, d, y = self.hill(self.curve(208, 9), c)
        for _ in range(26):
            x = int(self.r.integers(0, WIDE))
            self.pine(d, x, y[x] + 2, self.r.uniform(18, 38), mix(c, self.ink, .3))
        self.add(img, .55)
        img, d, y = self.ground(222, 6)
        self.cast(img, d, lambda x: y[x] + 6, 54, 1)

    def _village(self):
        self.sky()
        self._far(56, .7)
        for depth, foot, slide, size, gap in ((.45, 200, .4, .72, 44), (.12, 216, .72, 1.15, 74)):
            c = self.shade((84, 96, 70), depth)
            img, d, y = self.hill(self.curve(foot, 3), c)
            lights, x = [], -10
            while x < WIDE:
                w, h = int(self.r.integers(34, 52) * size), int(self.r.integers(24, 36) * size)
                near = size > 1 and abs(x + w / 2 - WIDE / 2) < 62
                if not near:
                    self.house(d, lights, x, foot + 2, w, h, depth)
                x += w + int(self.r.integers(8, gap // 2))
            self.add(img, slide).lights += lights
        img, d, y = self.ground(222, 3)
        for k in range(5):                                    # worn path of stones
            for _ in range(26):
                x, yy = int(self.r.integers(0, WIDE)), 232 + k * 8
                d.ellipse((x, yy, x + 6 + k, yy + 2 + k // 2), fill=mix(self.shade(rgb(GROUND["village"]), 0), self.haze, .2))
        self.cast(img, d, lambda x: y[x] + 7, 58, 1)

    def _city(self):
        self.sky()
        for depth, n, lo, hi, slide in ((.66, 17, 60, 135, .14), (.4, 13, 60, 150, .32), (.1, 8, 50, 130, .6)):
            img, d = self.blank()
            lights, x, foot = [], -8, 226
            while x < WIDE:
                w, h = int(self.r.integers(WIDE // n - 10, WIDE // n + 6)), int(self.r.integers(lo, hi))
                c = self.shade((92, 98, 126), depth + self.r.uniform(-.05, .05))
                d.rectangle((x, foot - h, x + w, H), fill=c)
                d.line((x, foot - h, x, H), fill=mix(c, self.light, .2))
                d.line((x, foot - h, x + w, foot - h), fill=mix(c, self.light, .25))
                if self.r.random() < .35:
                    d.line((x + w // 2, foot - h - 14, x + w // 2, foot - h), fill=c)
                step = 6 if depth > .3 else 9
                for wy in range(foot - h + 6, foot - 8, step + 2):
                    for wx in range(x + 4, x + w - 4, step):
                        if self.r.random() < .18 + .4 * self.t["lit"]:
                            lit = self.r.random() < .25 + .6 * self.t["lit"] if self.t["lit"] else False
                            s = 2 if depth > .3 else 4
                            col = self.light if self.r.random() < .75 else (130, 210, 235)
                            d.rectangle((wx, wy, wx + s - 1, wy + s), fill=mix(c, col, .85 - depth * .5) if lit else mix(c, self.haze, .4))
                if depth < .2 and self.t["lit"] and self.r.random() < .55:    # shop sign
                    col = [(255, 84, 140), (84, 220, 230), (255, 190, 84)][self.r.integers(3)]
                    sx = x + w // 2 - 9
                    d.rectangle((sx, foot - 32, sx + 18, foot - 25), fill=col)
                    lights.append((sx + 9, foot - 28, 30, .6, col, self.r.random() * 6))
                x += w + int(self.r.integers(0, 5))
            self.add(img, slide).lights += lights
        img, d, y = self.ground(224, 0)
        c = self.shade(rgb(GROUND["city"]), 0)
        d.rectangle((0, 246, WIDE, H), fill=mix(c, self.ink, .45))
        for x in range(0, WIDE, 46):
            d.rectangle((x, 257, x + 20, 258), fill=mix(c, self.light, .45))
        lights = []
        for x in range(50, WIDE, 150):                        # street lamps
            d.line((x, 168, x, 236), fill=mix(self.ink, c, .4), width=2)
            d.line((x, 168, x + 12, 168), fill=mix(self.ink, c, .4), width=2)
            d.rectangle((x + 8, 169, x + 14, 171), fill=self.light)
            if self.t["lit"]:
                lights.append((x + 11, 174, 38, .7, self.light, 0))
        self.cast(img, d, lambda x: 230, 58, 1).lights += lights

    def _castle(self):
        self.sky()
        self._far(86, .74)
        img, d = self.blank()
        lights, c, mid = [], self.shade((128, 128, 142), .3), WIDE // 2 + self.way * 70
        stone = mix(c, self.ink, .16)

        def tower(x, w, top, roof=True):
            d.rectangle((x, top, x + w, 230), fill=c)
            d.rectangle((x + w * .6, top, x + w, 230), fill=stone)
            for k in range(26):
                bx, by = x + int(self.r.integers(1, max(2, w - 5))), int(self.r.integers(top + 6, 224))
                d.line((bx, by, bx + 4, by), fill=mix(c, self.ink, .28))
            for bx in range(int(x) - 2, int(x + w) + 2, 6):
                d.rectangle((bx, top - 5, bx + 3, top), fill=c)
            if roof:
                rc = self.shade((92, 62, 96), .22)
                d.polygon([(x - 4, top - 4), (x + w / 2, top - w * 1.5), (x + w + 4, top - 4)], fill=rc)
                d.line((x - 4, top - 4, x + w / 2, top - w * 1.5), fill=mix(rc, self.light, .4))
                fx, fy = x + w / 2, top - w * 1.5
                d.line((fx, fy, fx, fy - 10), fill=stone)
                d.polygon([(fx, fy - 10), (fx + 9 * self.way, fy - 7), (fx, fy - 4)], fill=self.shade((190, 60, 60), .1))
            for wy in range(top + 12, 200, 24):
                self.window(d, lights, int(x + w / 2 - 2), wy, 4, 8, 18, p=max(.25, self.t["lit"]) if self.t["lit"] else 0)

        tower(mid - 14, 34, 66)
        for x, w, top in ((-96, 24, 112), (-52, 20, 96), (44, 22, 88), (88, 26, 118)):
            tower(mid + x, w, top, roof=abs(x) != 96)
        d.rectangle((mid - 84, 156, mid + 100, 230), fill=c)
        for bx in range(mid - 84, mid + 100, 8):
            d.rectangle((bx, 151, bx + 4, 156), fill=c)
        d.pieslice((mid - 14, 176, mid + 18, 232), 180, 360, fill=mix(self.ink, c, .12))
        d.rectangle((mid - 14, 204, mid + 18, 230), fill=mix(self.ink, c, .12))
        hc = self.shade((70, 92, 70), .28)
        hill, hd, y = self.hill(self.curve(212, 6), hc)
        img.alpha_composite(hill)
        self.add(img, .3).lights += lights
        img, d, y = self.ground(224, 5)
        for x in (24, 60, WIDE - 70, WIDE - 26):
            self.pine(d, x, y[x] + 6, self.r.uniform(64, 100), self.shade((52, 88, 66), .02))
        self.cast(img, d, lambda x: y[x] + 6, 54, 1)

    def _sea(self):
        self.sky()
        horizon = 158
        self._far(26, .8, horizon + 2)
        top, low = mix(self.haze, rgb(self.t["sky"][3]), .3), mix(self.ink, (32, 84, 112), .6 if self.time != "night" else .35)
        img = Image.fromarray(self.gradient([top, mix(top, low, .6), low], horizon, 236), "RGB").convert("RGBA")
        img.putalpha(Image.fromarray(np.where(np.arange(H)[:, None] >= horizon, 255, 0).astype(np.uint8).repeat(WIDE, 1)))
        self.add(img, .1)
        self.water = (horizon + 2, 222, mix(top, self.light, .5))
        img, d = self.blank()                                 # a sailing ship
        x, y, c = WIDE // 2 - self.way * 60, 184, self.shade((104, 70, 50), .12)
        d.polygon([(x - 44, y - 14), (x + 50, y - 16), (x + 34, y + 4), (x - 34, y + 4)], fill=c)
        d.line((x - 44, y - 14, x + 50, y - 16), fill=mix(c, self.light, .4))
        d.rectangle((x - 44, y - 24, x - 22, y - 13), fill=c)
        sail = self.shade((226, 214, 188), .2)
        for mx, mh, sw in ((-20, 62, 15), (4, 78, 19), (28, 58, 14)):
            d.line((x + mx, y - 14, x + mx, y - mh - 6), fill=mix(c, self.ink, .3), width=2)
            for k in range(3):
                t0, w = y - mh + k * mh * .27, sw * (.7 + k * .17)
                d.polygon([(x + mx - w, t0), (x + mx + w, t0), (x + mx + w + 3, t0 + mh * .21), (x + mx - w + 3, t0 + mh * .21)], fill=mix(sail, self.ink, k * .07))
                d.line((x + mx + w, t0, x + mx + w + 3, t0 + mh * .21), fill=mix(sail, self.ink, .3))
        lay = self.add(img, .3)
        lay.bob = True
        if self.t["lit"]:
            lay.lights.append((x - 40, y - 28, 26, .7, self.light, 1))
        img, d, line = self.ground(226, 4)
        self.cast(img, d, lambda q: line[q] + 5, 56, 1)

    def _desert(self):
        self.sky()
        for base, amp, depth, slide in ((186, 11, .6, .16), (202, 14, .3, .4)):
            c = self.shade((214, 156, 92), depth)
            img, d, _ = self.hill(self.curve(base, amp, waves=2), c, mix(c, self.light, .45), texture=.05)
            self.add(img, slide)
        img, d = self.blank()                                 # broken columns
        c = self.shade((190, 150, 108), .22)
        for i, x in enumerate(range(80, WIDE, 74)):
            h = int(self.r.integers(14, 66))
            d.rectangle((x, 212 - h, x + 10, 222), fill=c)
            d.rectangle((x + 7, 212 - h, x + 10, 222), fill=mix(c, self.ink, .3))
            d.rectangle((x - 3, 212 - h - 4, x + 13, 212 - h), fill=mix(c, self.light, .2))
        self.add(img, .6)
        img, d, y = self.ground(216, 8)
        self.cast(img, d, lambda x: y[x] + 6, 56, 1)

    def _snow(self):
        self.sky()
        self._far(104, .66, 196)
        c = self.shade((176, 196, 220), .4)
        img, d, y = self.hill(self.curve(202, 9), c, mix(c, (255, 255, 255), .3), texture=.04)
        for _ in range(24):
            x = int(self.r.integers(0, WIDE))
            self.pine(d, x, y[x] + 2, self.r.uniform(24, 58), self.shade((78, 104, 112), .25))
        self.add(img, .45)
        img, d, y = self.ground(220, 7)
        self.cast(img, d, lambda x: y[x] + 6, 56, 1)

    def _battlefield(self):
        if self.weather == "clear":
            self.weather = "embers"
        self.sky(stars=False)
        self._far(48, .66)
        img, d = self.blank()
        lights, c = [], self.shade((96, 78, 74), .35)
        hill, _, y = self.hill(self.curve(206, 7), c)
        for i in range(46):                                   # a far line of spears and banners
            x = int(self.r.integers(0, WIDE))
            h = int(self.r.integers(12, 30))
            d.line((x, y[x] + 2, x + int(self.r.integers(-3, 4)), y[x] - h), fill=mix(self.ink, c, .4))
            if i % 6 == 0:
                d.polygon([(x, y[x] - h), (x + 14, y[x] - h + 4), (x, y[x] - h + 10)], fill=self.shade((176, 50, 44), .1))
        img.alpha_composite(hill)
        for _ in range(5):
            x = int(self.r.integers(20, WIDE - 20))
            for k in range(5):
                f = int(self.r.integers(5, 13))
                d.polygon([(x + k * 3 - 6, y[x] + 3), (x + k * 3 - 4, y[x] - f), (x + k * 3 - 1, y[x] + 3)], fill=(255, 150 + k * 14, 60))
            lights.append((x, y[x] - 4, 42, .8, (255, 130, 50), self.r.random() * 6))
        self.add(img, .45).lights += lights
        img, d, y = self.ground(222, 7)
        for x in range(30, WIDE, 86):                          # near pikes
            if abs(x - WIDE / 2) > 70:
                lean = int(self.r.integers(-12, 13))
                d.line((x, y[x] + 10, x + lean, y[x] - 70), fill=mix(self.ink, self.haze, .2), width=2)
                d.polygon([(x + lean - 3, y[x] - 70), (x + lean, y[x] - 82), (x + lean + 3, y[x] - 70)], fill=mix(self.haze, self.light, .3))
        self.cast(img, d, lambda x: y[x] + 6, 56, 1)

    def _space(self):
        self.t = TIME["night"]
        a = self.gradient([(8, 8, 24), (16, 12, 40), (26, 16, 52)], 0, H).astype(float)
        hue = [((120, 50, 150), (40, 110, 170)), ((170, 70, 60), (70, 50, 150)), ((40, 130, 120), (60, 60, 160))][self.r.integers(3)]
        for col in hue:                                       # clouds of gas
            n = sum(np.asarray(Image.fromarray((self.r.random((3 * 2 ** k, 6 * 2 ** k)) * 255).astype(np.uint8)).resize((WIDE, H), Image.BICUBIC), float)
                    / 255 / 1.7 ** k for k in range(5)) / 2.1
            n = np.floor(np.clip((n - .55) * 3.4, 0, 1) * 6 + BAYER) / 6
            a += np.array(col, float) * n[..., None] * .75
        img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
        self.stars = [(int(self.r.integers(0, WIDE)), int(self.r.integers(0, H)), self.r.random() * 6.3, self.r.random()) for _ in range(260)]
        self.add(img, .03)
        img, d = self.blank()                                 # a planet lit from one side
        x, y, rad = WIDE // 2 + self.way * 105, 96, 52
        yy, xx = np.mgrid[0:H, 0:WIDE]
        nx, ny = (xx - x) / rad, (yy - y) / rad
        inside = nx ** 2 + ny ** 2 < 1
        z = np.sqrt(np.clip(1 - nx ** 2 - ny ** 2, 0, 1))
        lum = np.clip(-.6 * nx * self.way - .45 * ny + .6 * z, 0, 1)
        band = .5 + .5 * np.sin(ny * 11 + np.sin(nx * 3 + self.seed) * 1.3)
        lum = np.floor(lum * 6 + BAYER) / 6
        base = np.array(mix(hue[1], (230, 200, 170), .35), float)
        pic = np.zeros((H, WIDE, 4), np.uint8)
        pic[..., :3] = np.clip((base * (.55 + .45 * band[..., None])) * (lum[..., None] * 1.25 + .05), 0, 255)
        pic[..., 3] = inside * 255
        lay = self.add(Image.fromarray(pic, "RGBA"), .08)
        lay.lights.append((x - 12 * self.way, y - 12, 82, .3, mix(hue[1], (255, 255, 255), .3), 0))
        img, d, y = self.ground(214, 7, "#6a6488")
        for _ in range(9):                                    # craters
            cx = int(self.r.integers(0, WIDE))
            cy, w = int(self.r.integers(230, 262)), int(self.r.integers(14, 40))
            d.ellipse((cx - w, cy - w * .2, cx + w, cy + w * .2), fill=mix(self.shade((106, 100, 136), 0), self.ink, .4))
            d.arc((cx - w, cy - w * .2, cx + w, cy + w * .2), 10, 170, fill=mix(self.shade((106, 100, 136), 0), (255, 255, 255), .25))
        self.cast(img, d, lambda x: y[x] + 6, 54, 1)

    def _bricks(self, d, c, top, bottom, bw, bh):
        for j, y in enumerate(range(top, bottom, bh)):
            for x in range(-(j % 2) * bw // 2, WIDE, bw):
                d.rectangle((x, y, x + bw - 2, y + bh - 2), fill=mix(c, self.ink, float(self.r.uniform(.0, .22))))

    def _torch(self, d, lights, x, y, big=1.0):
        d.rectangle((x - 1, y, x + 1, y + 14), fill=(70, 48, 36))
        for w, h, col in ((4, 13, (240, 104, 40)), (3, 9, (255, 176, 66)), (1.6, 5, (255, 240, 170))):
            d.polygon([(x - w * big, y + 1), (x, y - h * big), (x + w * big, y + 1)], fill=col)
        lights.append((x, y - 4, 78 * big, .85, (255, 158, 74), self.r.random() * 6))

    def _room(self):
        self.stars = []
        self.light = rgb("#ffb866")
        c = (112, 78, 56)
        img, d = self.blank()
        d.rectangle((0, 0, WIDE, H), fill=mix(c, self.ink, .55))
        for x in range(0, WIDE, 22):                          # plank wall
            pc = mix(c, self.ink, float(self.r.uniform(.42, .56)))
            d.rectangle((x, 0, x + 20, 206), fill=pc)
            d.line((x, 0, x, 206), fill=mix(pc, (255, 200, 140), .1))
        d.rectangle((0, 12, WIDE, 20), fill=mix(c, self.ink, .3))
        mid, lights = WIDE // 2, []
        wx = mid - self.way * 118                              # window with the weather outside
        for i, col in enumerate(self.t["sky"]):
            d.rectangle((wx - 27, 62 + i * 15, wx + 27, 77 + i * 15), fill=rgb(col))
        d.rectangle((wx - 30, 58, wx + 30, 124), outline=mix(c, (255, 220, 170), .15), width=4)
        d.line((wx, 60, wx, 122), fill=mix(c, (255, 220, 170), .1), width=3)
        d.line((wx - 28, 92, wx + 28, 92), fill=mix(c, (255, 220, 170), .1), width=2)
        lights.append((wx, 92, 60, .28 if self.time != "day" else .55, rgb(self.t["sky"][3]), 0))
        fx = mid + self.way * 128                              # fireplace
        d.rectangle((fx - 42, 104, fx + 42, 208), fill=mix((120, 112, 112), self.ink, .5))
        for _ in range(48):
            bx, by = fx - 42 + int(self.r.integers(0, 74)), 104 + int(self.r.integers(0, 98))
            d.rectangle((bx, by, bx + 9, by + 4), fill=mix((130, 118, 116), self.ink, float(self.r.uniform(.3, .55))))
        d.rectangle((fx - 24, 146, fx + 24, 208), fill=(18, 12, 14))
        d.rectangle((fx - 50, 98, fx + 50, 104), fill=mix(c, self.ink, .15))
        for k in range(7):
            h = int(self.r.integers(16, 36))
            d.polygon([(fx - 19 + k * 5, 206), (fx - 14 + k * 5, 206 - h), (fx - 9 + k * 5, 206)], fill=[(238, 96, 36), (255, 156, 56), (255, 212, 110)][k % 3])
        lights.append((fx, 188, 120, 1, (255, 140, 60), 2))
        sx = mid - self.way * 28                               # shelf of books
        d.rectangle((sx - 34, 112, sx + 34, 115), fill=mix(c, self.ink, .15))
        bx = sx - 31
        while bx < sx + 28:
            bw, bh = int(self.r.integers(3, 7)), int(self.r.integers(12, 20))
            d.rectangle((bx, 112 - bh, bx + bw - 1, 111), fill=mix([(150, 52, 48), (56, 92, 120), (120, 104, 58), (76, 104, 72)][self.r.integers(4)], self.ink, .3))
            bx += bw
        self.add(img, .32).lights += lights
        img, d = self.blank()
        fc = mix((126, 84, 54), self.ink, .35)
        d.rectangle((0, 206, WIDE, H), fill=fc)
        for k, y in enumerate((206, 214, 225, 239, 256)):
            d.line((0, y, WIDE, y), fill=mix(fc, self.ink, .4))
            for x in range(k * 31 % 70, WIDE, 86):
                d.line((x, y, x, y + 8 + k * 2), fill=mix(fc, self.ink, .4))
        tx = mid + self.way * 14 if self.people != 1 else mid - self.way * 64      # table with a candle
        if self.people == 2:
            tx = mid
        tc = mix((140, 92, 58), self.ink, .16)
        d.rectangle((tx - 26, 196, tx + 26, 200), fill=mix(tc, (255, 214, 150), .3))
        d.rectangle((tx - 26, 200, tx + 26, 203), fill=tc)
        for q in (-22, 19):
            d.rectangle((tx + q, 203, tx + q + 3, 232), fill=mix(tc, self.ink, .3))
        d.rectangle((tx - 1, 186, tx + 1, 195), fill=(236, 224, 196))
        d.polygon([(tx - 2, 186), (tx, 179), (tx + 2, 186)], fill=(255, 222, 130))
        d.rectangle((tx + 8, 192, tx + 19, 195), fill=(196, 184, 158))
        state = self.r.bit_generator.state
        lay = self.cast(img, d, lambda x: 228, 74, .5) if self.people != 2 else self._pair(img, d, mid, 228, 72, 62)
        self.r.bit_generator.state = state
        lay.lights.append((tx, 182, 74, .8, (255, 196, 104), 4))

    def _pair(self, img, d, mid, foot, h, gap):
        for x, face, col, k in ((mid - gap, 1, (150, 60, 56), 1), (mid + gap, -1, (64, 106, 140), .95)):
            d.ellipse((x - h * .3, foot - 2, x + h * .3, foot + 4), fill=mix(self.ink, self.haze, .05))
            self.person(d, x, foot, h * k, face, mix(col, self.ink, .15))
        return self.add(img, .5)

    def _hall(self):
        self.stars = []
        c = (118, 112, 132)
        img, d = self.blank()
        self._bricks(d, mix(c, self.ink, .62), 0, 214, 26, 12)
        lights = []
        for x in range(56, WIDE, 128):                         # tall windows
            sky = rgb(self.t["sky"][2])
            d.rectangle((x - 10, 56, x + 10, 128), fill=sky)
            d.pieslice((x - 10, 44, x + 10, 68), 180, 360, fill=sky)
            d.line((x, 46, x, 128), fill=mix(c, self.ink, .7))
            for y in range(66, 128, 14):
                d.line((x - 10, y, x + 10, y), fill=mix(c, self.ink, .7))
            lights.append((x, 88, 46, .4, sky, 0))
        self.add(img, .22).lights += lights
        img, d = self.blank()
        lights, pc = [], mix(c, self.ink, .36)
        for i, x in enumerate(range(-8, WIDE + 20, 128)):
            d.rectangle((x - 13, 0, x + 13, 214), fill=pc)
            d.rectangle((x - 13, 0, x - 8, 214), fill=mix(pc, (255, 220, 180), .16))
            d.rectangle((x + 6, 0, x + 13, 214), fill=mix(pc, self.ink, .4))
            d.rectangle((x - 18, 204, x + 18, 216), fill=mix(pc, self.ink, .12))
            d.rectangle((x - 18, 14, x + 18, 24), fill=mix(pc, self.ink, .12))
            self._torch(d, lights, x, 108, 1.1)
            bx = x + 64
            col = mix([(150, 40, 48), (48, 70, 130)][self.seed % 2], self.ink, .15)
            d.polygon([(bx - 15, 10), (bx + 15, 10), (bx + 15, 38), (bx, 48), (bx - 15, 38)], fill=col)
            d.rectangle((bx - 15, 10, bx + 15, 13), fill=(196, 156, 76))
            d.ellipse((bx - 5, 20, bx + 5, 30), fill=(196, 156, 76))
        self.add(img, .4).lights += lights
        img, d = self.blank()
        fc = mix((104, 98, 116), self.ink, .45)
        d.rectangle((0, 212, WIDE, H), fill=fc)
        for k, y in enumerate((212, 220, 232, 248)):
            d.line((0, y, WIDE, y), fill=mix(fc, self.ink, .35))
            for x in range(-(k % 2) * 30, WIDE, 60):
                d.line((x, y, x - 6, y + 10 + k * 3), fill=mix(fc, self.ink, .35))
        d.rectangle((WIDE // 2 - 46, 212, WIDE // 2 + 46, H), fill=mix((132, 34, 44), self.ink, .3))
        for q in (-46, 43):
            d.rectangle((WIDE // 2 + q, 212, WIDE // 2 + q + 3, H), fill=mix((196, 156, 76), self.ink, .3))
        self.cast(img, d, lambda x: 229, 62, .55)

    def _cave(self):
        self.stars = []
        glow = [(84, 220, 220), (170, 110, 240), (110, 230, 140)][self.seed % 3]
        img = Image.fromarray(self.gradient([(20, 18, 36), (52, 48, 84), (34, 32, 58)], 0, 214), "RGB").convert("RGBA")
        self.add(img, .05)
        for depth, slide, size in ((.45, .2, .8), (.2, .45, 1.2)):
            c = mix((22, 20, 34), (96, 92, 128), depth)
            img, d, y = self.hill(self.curve(202 if size < 1 else 216, 8, 1), c, mix(c, glow, .18))
            roof = self.curve(34 * size, 14, 1)
            for x in range(WIDE):
                d.line((x, 0, x, int(roof[x])), fill=mix(c, (10, 8, 16), .25))
            lights = []
            for _ in range(int(26 / size)):
                x, h, w = int(self.r.integers(0, WIDE)), int(self.r.integers(14, 58) * size), int(self.r.integers(3, 8) * size)
                d.polygon([(x - w, roof[x] - 2), (x + w, roof[x] - 2), (x, roof[x] + h)], fill=mix(c, (10, 8, 16), .1))
                if self.r.random() < .5:
                    d.polygon([(x - w, y[x] + 3), (x + w, y[x] + 3), (x, y[x] - h * .6)], fill=c)
            for _ in range(6):                                  # glowing crystals
                x = int(self.r.integers(10, WIDE - 10))
                for k in (-1, 0, 1):
                    h = int(self.r.integers(8, 20) * size)
                    d.polygon([(x + k * 4 - 2, y[x] + 3), (x + k * 7, y[x] - h), (x + k * 4 + 2, y[x] + 3)], fill=mix(glow, (255, 255, 255), .2 if k else .5))
                lights.append((x, y[x] - 8, 44 * size, .75, glow, self.r.random() * 6))
            self.add(img, slide).lights += lights
        c = (54, 50, 72)
        img, d, y = self.hill(self.curve(224, 5, 1), mix(c, (12, 10, 20), .3), mix(c, glow, .25), texture=.2)
        lay = self.cast(img, d, lambda x: y[x] + 4, 60, 1)
        if self.people:
            lay.lights.append((WIDE / 2, 205, 60, .5, (255, 186, 110), 1))

    # ------------------------------------------------------------ light and weather
    def _glow(self):
        """Paint each layer's lights once, in three flicker groups that breathe separately."""
        for lay in self.layers:
            lay.glow = []
            for g in range(3):
                acc = np.zeros((H, WIDE, 3), np.float32)
                hit = False
                for i, (x, y, rad, power, col, phase) in enumerate(lay.lights):
                    if i % 3 != g:
                        continue
                    hit = True
                    x0, x1, y0, y1 = int(max(0, x - rad)), int(min(WIDE, x + rad)), int(max(0, y - rad)), int(min(H, y + rad))
                    if x0 >= x1 or y0 >= y1:
                        continue
                    yy, xx = np.mgrid[y0:y1, x0:x1]
                    f = np.clip(1 - np.hypot(xx - x, yy - y) / rad, 0, 1) ** 2 * power * .8
                    f = np.floor(f * 14 + BAYER[y0:y1, x0:x1]) / 14
                    acc[y0:y1, x0:x1] += f[..., None] * np.array(col, np.float32) * .62
                if hit:
                    flick = any(p[5] for p in lay.lights)
                    levels = (1.0, .93, .86) if flick else (1.0,)
                    lay.glow.append([np.clip(acc * k, 0, 255).astype(np.uint16) for k in levels])

    def _fog(self):
        n = sum(np.asarray(Image.fromarray((self.r.random((2 * 2 ** k, 5 * 2 ** k)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), float)
                / 255 / 1.6 ** k for k in range(4)) / 2.2
        n = np.concatenate([n, n[:, ::-1]], 1)                  # mirrored, so it wraps without a seam
        rise = np.clip((np.arange(H)[:, None] - 60) / 150, 0, 1)
        b = np.tile(BAYER[:, :W], (1, 2))
        return np.floor(np.clip((n - .28) * 1.5, 0, 1) * rise * 6 + b) / 6 * .62

    def frame(self, t: float, length: float) -> np.ndarray:
        """The picture t seconds into a scene that lasts length seconds: 270 x 480 x 3 bytes."""
        k = min(1, max(0, t / max(length, .1)))
        k = k * k * (3 - 2 * k)                                  # ease in and out
        travel = min(WIDE - W, 26 + length * 2.4) * (k - .5) * self.way
        tick = int(t * FPS)
        out = None
        for i, lay in enumerate(self.layers):
            x = int(round((WIDE - W) / 2 + travel * lay.slide))
            dy = int(round(1.4 * math.sin(t * 1.1))) if getattr(lay, "bob", False) else 0
            pic, mask = lay.rgb[:, x:x + W], lay.mask[:, x:x + W]
            if dy:
                pic, mask = np.roll(pic, dy, 0), np.roll(mask, dy, 0)
            if out is None:
                out = pic.copy()
                for sx, sy, ph, b in self.stars:
                    if 0 <= sx - x < W and b + .35 * math.sin(t * 1.7 + ph) > .25:
                        out[sy, sx - x] = (255, 255, 240) if b > .8 else (170, 176, 220)
            else:
                np.copyto(out, pic, where=mask[..., None])
            for g, levels in enumerate(lay.glow):
                f = levels[(tick * 7 + g * 5 + (tick // 2) * 3) % len(levels)][:, x:x + W]
                out = np.minimum(out + f, 255).astype(np.uint8)
            if self.water and i == 3:
                self._waves(out, t, x)
        self._weather_on(out, t)
        if self.fog is not None:
            s = int(t * 7) % (2 * W)
            f = np.take(self.fog, np.arange(s, s + W) % (2 * W), axis=1)[..., None]
            out = (out * (1 - f) + np.array(mix(self.haze, (200, 206, 220), .4)) * f).astype(np.uint8)
        return ((out * VIGNETTE) >> 8).astype(np.uint8)

    def _waves(self, out, t, x):
        y0, y1, col = self.water
        rng = np.random.default_rng(self.seed)
        n = 150
        depth = rng.random(n) ** 1.4
        ys = (y0 + depth * (y1 - y0)).astype(int)
        xs = ((rng.random(n) * W + np.sin(t * .8 + rng.random(n) * 6.3) * (3 + 9 * depth) + t * 3) % W).astype(int)
        ln = (3 + depth * 15).astype(int)
        on = np.sin(t * 1.6 + rng.random(n) * 6.3) > -.2
        sx = getattr(self, "sun", (W // 2, col))[0] - x
        for a, b, w, v in zip(xs, ys, ln, on):
            if v:
                near = abs(a - sx) < 16 + (b - y0) * .5
                c = mix(col, self.sun[1], .7) if near and hasattr(self, "sun") else mix(col, self.ink, .25)
                out[b, a:a + w] = (out[b, a:a + w] * .4 + np.array(c) * .6).astype(np.uint8)

    def _weather_on(self, out, t):
        d = self.drops
        if not len(d):
            return
        if self.weather == "rain":
            sp = 260 + 160 * d[:, 2]
            y = (d[:, 1] * (H + 20) + t * sp) % (H + 20) - 10
            x = (d[:, 0] * (W + 60) - y * .22) % W
            col, ln = np.array((168, 186, 220)), 8
            for k in range(ln):
                yy, xx = (y - k).astype(int), ((x + k * .22) % W).astype(int)
                ok = (yy >= 0) & (yy < H)
                out[yy[ok], xx[ok]] = (out[yy[ok], xx[ok]] * .62 + col * .38).astype(np.uint8)
        elif self.weather == "snow":
            y = ((d[:, 1] * H + t * (14 + 26 * d[:, 2])) % H).astype(int)
            x = ((d[:, 0] * W + 9 * np.sin(t * .8 + d[:, 3] * 6.3) + t * 6) % W).astype(int)
            out[y, x] = (238, 243, 252)
            big = d[:, 2] > .65
            out[y[big], (x[big] + 1) % W] = (226, 233, 246)
            out[np.minimum(y[big] + 1, H - 1), x[big]] = (226, 233, 246)
        elif self.weather == "embers":
            y = (H - (d[:, 1] * H + t * (12 + 26 * d[:, 2])) % H - 1).astype(int)
            x = ((d[:, 0] * W + 12 * np.sin(t * .9 + d[:, 3] * 6.3) + t * 9) % W).astype(int)
            on = np.sin(t * 5 + d[:, 3] * 40) > -.5
            out[y[on], x[on]] = (255, 158, 72)
            out[y[on & (d[:, 2] > .6)], (x[on & (d[:, 2] > .6)] + 1) % W] = (255, 214, 130)
        elif self.weather == "dust":
            y = ((d[:, 1] * 190 + 8 * np.sin(t * .4 + d[:, 3] * 6.3) - t * 2) % 200).astype(int)
            x = ((d[:, 0] * W + t * (2 + 4 * d[:, 2])) % W).astype(int)
            out[y, x] = np.minimum(out[y, x].astype(int) + 46, 255).astype(np.uint8)
