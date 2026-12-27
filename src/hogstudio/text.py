"""Turn paragraphs into short lines to narrate, and apply the pronunciation list."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from .epub import SCENE

PAUSE = {"turn": 0.18, "line": 0.30, "para": 0.55, "scene": 1.40, "title": 1.20}

_ABBR = {"mr", "mrs", "ms", "dr", "prof", "st", "sr", "jr", "lt", "col", "gen", "sgt", "capt", "cmdr", "rev", "hon", "vs",
         "etc", "no", "vol", "ch", "fig", "e.g", "i.e", "approx"}
# A sentence ends at . ! ? or …, keeping any closing quotes or brackets with it.
_END = re.compile(r"([.!?…]+[\"'”’»)\]]*)\s+")


def sentences(text: str) -> list[str]:
    out, start = [], 0
    for m in _END.finditer(text):
        before = text[start:m.start()]
        after = text[m.end():m.end() + 1]
        word = re.search(r"([\w.]+)$", before)
        if m[1] == "." and word:
            w = word[1].lower()
            if w in _ABBR or re.fullmatch(r"[A-Za-z]", word[1]) and word[1] != "I":
                continue                                 # "Dr. Vale", "J. Smith"
        if after.islower():
            continue                                     # "Run!" he said.  /  Wait… what
        out.append(text[start:m.end(1)].strip())
        start = m.end()
    tail = text[start:].strip()
    return out + ([tail] if tail else [])


def split_long(s: str, limit: int) -> list[str]:
    """Break an over-long sentence at commas, then at spaces, without losing a character of text."""
    if len(s) <= limit:
        return [s]
    pieces, cur = [], ""
    for bit in re.split(r"(?<=[,;:—])\s+", s):
        while len(bit) > limit:
            cut = bit.rfind(" ", 1, limit)
            cut = cut if cut > 0 else limit
            if cur:
                pieces.append(cur)
                cur = ""
            pieces.append(bit[:cut].strip())
            bit = bit[cut:].strip()
        if cur and len(cur) + 1 + len(bit) > limit:
            pieces.append(cur)
            cur = bit
        else:
            cur = f"{cur} {bit}".strip()
    return pieces + ([cur] if cur else [])


@dataclass
class Line:
    text: str        # as printed, for captions
    pause: float     # silence after it, in seconds
    para: int        # paragraph index, -1 for the title
    voice: str | None = None   # a character's own voice, or None for the narrator


def _turns(p: str, talks: list[tuple[int, int, str]]) -> list[tuple[str, str | None]]:
    """A paragraph cut where the voice changes: “Run!” | he said. | “Now!”"""
    out, at = [], 0
    for a, b, voice in [*sorted(talks), (len(p), len(p), None)]:
        for text, who in ((p[at:a], None), (p[a:b], voice)):
            if not text.strip():
                continue
            if out and (out[-1][1] == who or not re.search(r"\w", text)):
                out[-1] = out[-1][0] + text, out[-1][1]
            else:
                out.append((text, who))
        at = b
    return [(t.strip(), who) for t, who in out]


def lines(title: str, paras: list[str], limit: int = 240, voices: dict[int, list[tuple[int, int, str]]] = {}) -> list[Line]:
    """Lines to narrate, in order. Whole sentences, joined while they fit, so one bad line can be redone alone.
    `voices` says which parts of a paragraph are read by somebody other than the narrator."""
    spoken_title = title if re.search(r"[.!?…]$", title) else title + "."
    out = [Line(spoken_title, PAUSE["title"], -1)]
    for i, p in enumerate(paras):
        if p == SCENE:
            if len(out) > 1:
                out[-1].pause = PAUSE["scene"]
            continue
        for turn, voice in _turns(p, voices.get(i, ())):
            cur = ""
            group: list[str] = []
            for s in (x for s in sentences(turn) for x in split_long(s, limit)):
                if cur and len(cur) + 1 + len(s) > limit:
                    group.append(cur)
                    cur = s
                else:
                    cur = f"{cur} {s}".strip()
            if cur:
                group.append(cur)
            new = [Line(g, PAUSE["line"], i, voice) for g in group if re.search(r"\w", g)]
            if new and out[-1].para == i:
                out[-1].pause = PAUSE["line"] if re.search(r"[.!?…][\"'”’)]*$", out[-1].text) and not new[0].text[:1].islower() else PAUSE["turn"]
            out += new
        if out[-1].para == i:
            out[-1].pause = PAUSE["para"]
    return out


class Pronunciations:
    """A two-column CSV: the word as printed, and how to say it. Longest words match first, ignoring case."""

    def __init__(self, rules: list[tuple[str, str]] = ()):
        self.rules = [(t.strip(), s.strip()) for t, s in rules if t.strip() and s.strip()]
        self._map = {t.lower(): s for t, s in self.rules}
        terms = sorted(self._map, key=len, reverse=True)
        self._re = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, terms)) + r")(?!\w)", re.I) if terms else None

    @classmethod
    def load(cls, path: Path) -> "Pronunciations":
        if not path.exists():
            return cls()
        with open(path, encoding="utf-8-sig", newline="") as f:
            return cls([(r[0], r[1]) for r in csv.reader(f) if len(r) >= 2 and r[0].strip().lower() != "word"])

    def save(self, path: Path):
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["word", "say as"])
            w.writerows(self.rules)
        tmp.replace(path)

    def apply(self, text: str) -> str:
        return self._re.sub(lambda m: self._map[m[1].lower()], text) if self._re else text


def spoken(text: str, rules: Pronunciations) -> str:
    """The text the voice actually reads. Captions always use the printed text instead."""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[\[\]【】<>*_#|~]", " ", text)
    text = re.sub(r"\s*[—–]+\s*", ", ", text)
    text = re.sub(r"\.\s\.\s\.(?:\s\.)*", "…", text)
    text = re.sub(r"\s*,(?:\s*,)+", ",", text)
    text = re.sub(r",\s*([.!?…\"”])", r"\1", text)
    return rules.apply(re.sub(r"\s+", " ", text).strip())
