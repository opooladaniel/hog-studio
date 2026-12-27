"""Who says each line? Finds the spoken parts of a chapter and the character behind each one.

A small model made for this (ModernBookNLP, MIT) weighs every line of talk against every person mentioned around it.
Without the model, plain rules do a simpler job."""
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field

from . import brief

VERSION = 1                                                   # raise it when the answers change
WINDOW, STEP = 1100, 750                                      # words the model sees at once, and how far it moves on
_WORD = re.compile(r"\w+(?:[’'-]\w+)*|[^\w\s]")
_SAY = (r"(?:said|says|say|asked|asks|replied|replies|answered|whispered|shouted|cried|called|muttered|murmured|told|added|continued|went on|began|agreed|admitted|announced|exclaimed|explained|insisted|inquired|"
        r"demanded|declared|observed|remarked|repeated|returned|growled|snapped|sighed|laughed|yelled|screamed|roared|hissed|breathed|gasped|croaked|grunted|groaned|moaned|mumbled|stammered|sobbed|spat|sneered|"
        r"joked|teased|offered|suggested|warned|promised|protested|pleaded|begged|urged|ordered|commanded|responded|spoke|interrupted|concluded|noted|commented|mused|wondered|read|sang|counted|recited|chuckled|smiled|nodded|grinned)")
_PRONOUN = {"he": "man", "him": "man", "his": "man", "she": "woman", "her": "woman", "i": "teller", "my": "teller", "me": "teller"}
_MEN = r"man|boy|gentleman|king|prince|lord|father|dad|brother|son|uncle|grandfather|husband|fellow|monk|priest|wizard|butler|guy|sir|emperor|duke|count"
_WOMEN = r"woman|girl|lady|queen|princess|mother|mom|mum|sister|daughter|aunt|grandmother|wife|witch|nurse|maid|nun|empress|duchess|countess|widow"
_ANY = r"captain|doctor|professor|soldier|guard|commander|officer|sergeant|driver|teacher|child|kid|stranger|voice|servant|merchant|innkeeper|knight|elder|master|student|engineer|medic|reporter|clerk|waiter|friend|baby|creature|robot|radio|operator|lawyer|policeman|detective|pilot|sailor|farmer|shopkeeper|barman|cook|chef|general|colonel|admiral|leader|chief|visitor|guest"
_SOMEBODY = re.compile(rf"\b(?:[Tt]he|[Aa]n?|[Hh]is|[Hh]er|[Mm]y|[Tt]heir|[Oo]ne|[Aa]nother)(?: (?!said|and|of|to|in|who)[a-z-]+){{0,2}}? (?P<w>{_MEN}|{_WOMEN}|{_ANY})\b")


@dataclass
class Talk:
    """One stretch of speech in a paragraph: where it is, who says it and how sure that is."""
    para: int
    start: int
    end: int
    who: str | None = None
    sure: float = 0.0


@dataclass
class Mention:
    para: int
    start: int
    end: int
    who: str | None                                           # a character, "narrator", or None for somebody without a name
    kind: str                                                 # name, pronoun or somebody
    sex: str | None = None
    label: str = ""


@dataclass
class Cast:
    """The people of a book, with every way their names are written."""
    names: dict[str, list[str]]
    sex: dict[str, str | None] = field(default_factory=dict)
    teller: bool = False

    @classmethod
    def of(cls, chapters: list[list[str]], most: int = 60) -> "Cast":
        found = brief.names(chapters, most)
        return cls(found, {n: brief.gender(n, chapters) or brief.gender(n, chapters, 1.4) or brief.gender(n, chapters, 99, 1) for n in found}, brief.teller(chapters))


# ------------------------------------------------------------------ the spoken parts
_OPEN, _CLOSE = "“\"", "”\""


def quotes(paras: list[str]) -> list[Talk]:
    """Everything between quotation marks that somebody really says. A word in quotes, such as a "gearhead", is not speech."""
    out, inside = [], False
    single = sum(p.count("“") + p.count('"') for p in paras) < 3 and sum(len(re.findall(r"(?:^|\s)‘", p)) for p in paras) > 5   # British books
    marks = re.compile(r"(?:(?<=\s)|^|(?<=[—(]))‘(?P<a>.+?)(?<=[.,!?…—])’(?=\W|$)" if single else r"“(?P<a>[^”]*)(?:”|$)|\"(?P<b>[^\"]*)(?:\"|$)")
    for i, p in enumerate(paras):
        for m in marks.finditer(p):
            said = (m["a"] if m["a"] is not None else m["b"]).strip()
            if said and speech(p, m.start(), m.end(), said):
                out.append(Talk(i, m.start(), m.end()))
    return out


def speech(p: str, a: int, b: int, said: str) -> bool:
    before, after = p[:a].rstrip(), p[b:].lstrip()
    if not before or before[-1:] in ".?!:”\"—…" and not re.search(r"\b(?:Mr|Mrs|Dr)\.$", before):
        return True                                           # it starts its own sentence
    if re.search(r"\b(?:an?|the|his|her|its|my|your|our|their|this|that|of|as|word|words|named)$", before, re.I) and not re.search(r"[.?!…,—-]$", said):
        return False                                          # he called me a “gearhead”
    if re.search(rf"\b{_SAY}\b[^.!?“”\"]{{0,40}}[,:]?$", before) or re.match(rf"[^.!?“”\"]{{0,40}}\b{_SAY}\b", after) and said[-1:] in ",.?!—…-":
        return True
    return before[-1:] == "," and said[-1:] in ".?!…" and said[:1].isupper()


# ------------------------------------------------------------------ the people around them
def mentions(paras: list[str], cast: Cast, talks: list[Talk]) -> list[Mention]:
    """Everybody the storyteller mentions outside the talk itself, in order."""
    alias = {a: n for n, more in cast.names.items() for a in more}
    rx = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(alias, key=len, reverse=True))) + r")(?!\w)") if alias else None
    out: list[Mention] = []
    for i, p in enumerate(paras):
        spoken = [(t.start, t.end) for t in talks if t.para == i]
        free = lambda a, b: not any(x < b and a < y for x, y in spoken)
        took: list[tuple[int, int]] = []

        def add(a, b, *rest):
            if free(a, b) and not any(x < b and a < y for x, y in took):
                took.append((a, b))
                out.append(Mention(i, a, b, *rest))
        for m in rx.finditer(p) if rx else ():
            add(m.start(), m.end(), alias[m[0]], "name", cast.sex.get(alias[m[0]]), m[0])
        for m in _SOMEBODY.finditer(p):
            w = m["w"]
            add(m.start(), m.end(), None, "somebody", "man" if re.fullmatch(_MEN, w) else "woman" if re.fullmatch(_WOMEN, w) else None, w)
        for m in re.finditer(r"\b(?:[Hh]e|[Ss]he|I|[Hh]is|[Hh]er|[Mm]y|him|me)\b", p):
            sex = _PRONOUN[m[0].lower()]
            if sex != "teller" or cast.teller:
                add(m.start(), m.end(), "narrator" if sex == "teller" else None, "pronoun", None if sex == "teller" else sex, m[0])
    out.sort(key=lambda m: (m.para, m.start))
    # he and she, and the professor, are somebody we have just met
    seen: list[Mention] = []
    for m in out:
        if m.kind == "name":
            seen.append(m)
        elif m.who is None:
            near = [s for s in seen[:-40:-1] if m.para - s.para <= (12 if m.kind == "pronoun" else 60)]
            if m.kind == "pronoun":
                m.who = next((s.who for s in near if s.sex == m.sex), None)
            else:
                title = next((s.who for s in near if any(re.search(rf"\b{re.escape(m.label)}\b", a, re.I) for a in cast.names.get(s.who, ()))), None)
                m.who = title
    return out


# ------------------------------------------------------------------ choosing
def by_rules(paras: list[str], talks: list[Talk], people: list[Mention]) -> list[Talk]:
    """Said Mara, Mara said, a name in the same paragraph, and otherwise people taking turns."""
    order: list[str] = []
    for k, t in enumerate(talks):
        p, mine = paras[t.para], [m for m in people if m.para == t.para]
        after = re.match(rf"\W*(?:{_SAY}\b(?: \w+ly)?\W+)?", p[t.end:])
        got = next((m for m in mine if m.who and t.end <= m.start <= t.end + after.end() + 2 and (re.search(rf"\b{_SAY}\b", p[t.end:m.end + 24]))), None)
        sure = .9
        if not got:
            got = next((m for m in reversed(mine) if m.who and m.end <= t.start and re.search(rf"\b{_SAY}\b[^.]*[,:]?\s*$", p[m.end:t.start])), None)
        if not got and k and talks[k - 1].para == t.para:
            t.who, t.sure = talks[k - 1].who, .8
        elif not got:
            got, sure = next((m for m in mine if m.who and m.kind != "pronoun"), None) or next((m for m in mine if m.who), None), .6
        if got:
            t.who, t.sure = got.who, sure
        elif not t.who:
            last = order[-1] if order else None
            t.who, t.sure = next((w for w in reversed(order) if w != last), None), .4
        if t.who and (not order or order[-1] != t.who):
            order.append(t.who)
    return talks


def by_model(paras: list[str], talks: list[Talk], people: list[Mention], score, progress=lambda part: None) -> list[Talk]:
    """Ask the model about overlapping windows, and keep its answer from the window where it was surest."""
    words = [(m.start(), m.end(), i) for i, p in enumerate(paras) for m in _WORD.finditer(p)]
    if not words or not talks or not people:
        return talks
    starts = [(i, a) for a, _, i in words]

    def span(x):
        a = bisect.bisect_left(starts, (x.para, x.start))
        b = bisect.bisect_left(starts, (x.para, x.end)) - 1
        return a, max(a, b)
    T, P = [(a, min(b, a + WINDOW // 2)) for a, b in map(span, talks)], [span(m) for m in people]
    first = 0
    while True:
        last = min(first + WINDOW, len(words))
        q = [k for k, (a, b) in enumerate(T) if first <= a and b < last]
        m = [k for k, (a, b) in enumerate(P) if first <= a and b < last]
        if q and m:
            text, where, para = "", [], words[first][2]
            for a, b, i in words[first:last]:
                if i != para:
                    text, para = text + "\n\n", i
                where.append((len(text), len(text) + b - a))
                text += paras[i][a:b] + " "
            at = lambda s: (where[s[0] - first][0], where[s[1] - first][1])
            chances = score(text, [at(T[k]) for k in q], [at(P[k]) for k in m])
            for k, row in zip(q, chances):
                total: dict = {}
                for j, c in zip(m, row):
                    x = people[j]
                    key = x.who or ("?", x.label if x.kind == "somebody" else "", x.sex)
                    total[key] = total.get(key, 0.) + float(c)
                who, c = max(total.items(), key=lambda x: x[1])
                if c > talks[k].sure:
                    talks[k].who, talks[k].sure = who, c
        progress(last / len(words))
        if last == len(words):
            return talks
        cut = min((a for a, b in T if first < a < last <= b), default=last)   # a long speech must fit in one window
        first = min(first + STEP, max(first + 1, cut - 200))
