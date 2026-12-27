"""The first reading: what kind of story is this, and who is in it? Done once for a book, before any scene is chosen."""
from __future__ import annotations

import re

from . import scenes

GENRES = ["fantasy", "science fiction", "horror", "thriller", "mystery", "romance", "historical", "adventure", "drama", "comedy", "children's story", "true story"]
ERAS = {"long ago": "swords, castles, sailing ships, no engines", "old days": "about 1700 to 1945: carriages, gas lamps, early trains, cars and telephones", "today": "phones, computers, cars, television", "future": "spaceships, robots, new technology"}
TONES = ["light", "warm", "serious", "dark", "frightening"]
FIELDS = dict(genre=GENRES, era=list(ERAS), tone=TONES)
MOST = 12                                                     # characters looked up before the first chapter

BRIEF = """You prepare the art director of an animated film of a book. Read the pieces of the book and say what kind of story it is.

- world: one short sentence, at most 25 words, that tells an artist what this world looks like: the kind of country or place, the technology, and what everything is built of. Only what the text shows. No names and no plot.
- genre: the closest one.
- era: when it happens. """ + "; ".join(f"{k} ({v})" for k, v in ERAS.items()) + """. Judge by the objects people use. If people move between times, choose the one where most of the story happens.
- tone: light (funny, playful), warm (kind, hopeful, tender), serious (calm or realistic), dark (war, cruelty, grief, danger) or frightening (horror, dread). Judge the whole book, not one scene."""


def shape() -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["world", "genre", "era", "tone"], "properties": {
        "world": {"type": "string", "minLength": 10, "maxLength": 230}, **{k: {"enum": v} for k, v in FIELDS.items()}}}


def pieces(chapters: list[list[str]]) -> str:
    """The opening, and a few lines from later chapters, so one odd first page doesn't decide for the whole book."""
    real = [c for c in chapters if sum(len(p.split()) for p in c) >= 120] or [c for c in chapters if c]
    if not real:
        return ""

    def cut(paras: list[str], first: int, most: int) -> str:
        words = " ".join(paras).split()
        return " ".join(words[first:first + most])
    out = ["The opening:\n" + cut(real[0], 0, 800)]
    if len(real) == 1:
        long = sum(len(p.split()) for p in real[0])
        return "\n\n".join([*out, *(f"Later:\n{cut(real[0], long * k // 4, 130)}" for k in (2, 3) if long > 1600)])
    later = real[1:]
    for c in later[::max(1, -(-len(later) // 6))][:6]:
        out.append("Later:\n" + cut(c, sum(len(p.split()) for p in c) // 3, 130))
    return "\n\n".join(out)


def check(got: dict) -> dict:
    """Only known words, whoever filled it in."""
    out = {k: got[k] for k, allowed in FIELDS.items() if got.get(k) in allowed}
    world = " ".join(str(got.get("world") or "").split())
    if len(world) > 200:                                      # end at a comma or a word, not in the middle of one
        cut = world[:200]
        world = (cut[:cut.rfind(",")] if cut.rfind(",") > 90 else cut[:cut.rfind(" ")] if " " in cut else cut).rstrip(" ,;") + "."
    return {**out, **({"world": world} if world else {})}


def line(story: dict | None) -> str:
    """The brief as the reading for characters sees it."""
    if not story:
        return ""
    return f"The book: {story.get('genre', 'a story')}, {story.get('tone', 'serious')}, set {dict(zip(ERAS, ('long ago', 'in the old days', 'today', 'in the future'))).get(story.get('era'), 'in its own time')}. {story.get('world', '')}".strip()


def colours(story: dict | None) -> str:
    """The studio's two sets of colours, chosen by the tone of the book."""
    return "grim" if story and story.get("tone") in ("dark", "frightening") else "storybook"


# ------------------------------------------------------------------ who is in the book
_TITLE = r"(?:Mr|Mrs|Ms|Miss|Dr|Sir|Lady|Lord|Captain|Doctor|Professor|King|Queen|Prince|Princess|Count|Countess|Father|Mother|Brother|Sister|Uncle|Aunt|Sergeant|Colonel|General|Major|Master)"
_name = re.compile(rf"(?:\b{_TITLE}\.? )?\b[A-Z][a-zà-ÿ]+(?:[-’'][A-Z][a-z]+)?(?: (?:de |von |van |of |the )?[A-Z][a-zà-ÿ]+)?")
_quotes = re.compile(r"[“\"][^”\"]*[”\"]")
_acts = r"(?:said|asked|replied|answered|whispered|shouted|told|cried|muttered|nodded|smiled|laughed|looked|turned|stood|sat|walked|ran|went|came|took|put|held|shook|leaned|reached|opened|watched|stared|frowned|grinned|sighed|knew|thought|felt|heard|saw|wanted|had|was|did|would|could|pulled|pushed|stepped|spoke|called|gave|got|made|kept|began|stopped|waited|listened|raised|dropped)"
_NOT = {"the", "a", "an", "and", "but", "chapter", "god", "lord", "sir", "madam", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february", "march", "april", "may", "june", "july",
        "august", "september", "october", "november", "december", "english", "french", "german", "american", "british", "roman", "christmas", "easter", "part", "book", "north", "south", "east", "west", "nobody", "everyone", "everybody", "someone", "somebody", "nothing", "everything", "one"}


def people(chapters: list[list[str]], most: int = MOST) -> list[str]:
    """The names that do things in the book, most often first. A name the model later calls a place or a ship is dropped there."""
    return list(names(chapters, most))


def names(chapters: list[list[str]], most: int = MOST) -> dict[str, list[str]]:
    """The same, each with every other way the book writes the name."""
    text = " ".join(p for c in chapters for p in c)
    told, small = _quotes.sub(" ", text), set(re.findall(r"\b[a-z]{2,}\b", text))
    count: dict[str, int] = {}
    for m in _name.finditer(text):
        name = m[0]
        first = re.sub(rf"^{_TITLE}\.? ", "", name).split()[0]
        if " " in name and first.lower() in small | _NOT:     # "Then Mara", "The Count"
            rest = name.split(" ", 1)[1]
            name, first = rest, rest.split()[0]
        if first.lower() in _NOT or first.lower() in small and " " not in name:
            continue
        count[name] = count.get(name, 0) + 1
    count = {n: c for n, c in count.items() if not re.fullmatch(r"(?:Mr|Mrs|Ms|Miss|Dr|Sir|Lord|Lady)\.?|(?:of|de|the) .*|.* St", n)}
    count = {n: c for n, c in count.items() if not (n.endswith("s") and count.get(n[:-1], 0) > c * .2)}   # Martians
    owner: dict[str, str] = {}
    whole: dict[str, list[str]] = {}
    for n in sorted((n for n in count if " " in n and count[n] > 1), key=lambda n: -len(n.split())):
        for w in set(n.split()):
            whole.setdefault(w, []).append(n)
    for n in sorted(count, key=lambda n: -len(n.split())):    # Finch and Nora are both Nora Finch, when only one name fits
        words = set(n.split())
        fits = {owner.get(k, k) for k in min((whole.get(w, []) for w in words), key=len) if words < set(k.split())}
        if len(fits) == 1:
            owner[n] = fits.pop()
    total: dict[str, int] = {}
    for n, c in count.items():
        total[owner.get(n, n)] = total.get(owner.get(n, n), 0) + c
    lively, spare = [], most * 4                              # only the most named are worth a closer look
    for n, c in sorted(total.items(), key=lambda x: -x[1])[:spare]:
        if c < 3:
            break
        words = "|".join(re.escape(w) for w in [n, *(k for k, v in owner.items() if v == n)])
        does = len(re.findall(rf"\b(?:{words}) {_acts}\b|\b(?:said|asked|replied|answered|whispered|cried|told) (?:{words})\b", told))
        if does >= max(2, c * .06):
            lively.append(n)
    return {n: [n, *sorted(k for k, v in owner.items() if v == n)] for n in lively[:most]}


def teller(chapters: list[list[str]]) -> bool:
    """Is the book told by somebody who says I?"""
    told = _quotes.sub(" ", " ".join(p for c in chapters for p in c))
    return len(re.findall(r"\b(?:I|[Mm]y|me)\b", told)) > max(12, len(told.split()) * .012)


_looks = re.compile(r"\b(?:hair|haired|wore|wears|wearing|dress|dressed|cloak|robes?|coat|armou?r|beard|bearded|tall|uniform|suit|jacket|shirt|hood|helmet|bald|blond\w*|years old|boots|gown|hat|stout|slender|gr[ae]y|scar)\b", re.I)
_role = re.compile(r"\b(?:short|old|young|girl|boy|woman|man|eyes|skin|captain|doctor|knight|soldier|engineer|teacher|priest|king|queen|company|work(?:s|ed))\b", re.I)


def said_of(name: str, chapters: list[list[str]], most: int = 420) -> str:
    """The sentences in the whole book that say the most about how somebody looks. "She was tall" counts for the name just before it."""
    words = [w for w in re.findall(r"\w+", name) if len(w) > 2 and not re.fullmatch(_TITLE + "|the|and|of", w)] or [name]
    rx, found = re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b"), []
    for c in chapters:
        for p in c:
            if not rx.search(p):
                continue
            rows = re.split(r"(?<=[.!?”\"]) +(?=[A-Z“\"])", p)
            for i, s in enumerate(rows):
                if rx.search(s):
                    if i + 1 < len(rows) and re.match(r"(?:He|She|His|Her)\b", rows[i + 1]):
                        s += " " + rows[i + 1]
                    found.append(s[:240])

    def worth(i: int) -> float:                               # how it looks, near the name, told by the storyteller and not shouted by somebody
        x = found[i]
        at, spoken = [m.start() for m in rx.finditer(x)] or [0], x.lstrip()[:1] in "“\"‘"
        close = sum(2 if min(abs(m.start() - p) for p in at) < 80 else .5 for m in _looks.finditer(x))
        return close + .7 * min(2, len(_role.findall(x))) + 1.2 * (i == 0) - spoken - (len(x) / 400 if close else max(0, 90 - len(x)) / 60)   # a first meeting often describes somebody
    order = sorted(range(len(found)), key=lambda i: (-worth(i), i))
    out = ""
    for i in order[:6]:
        if len(out) + len(found[i]) > most and out:
            break
        out += (" / " if out else "") + found[i]
    return out[:most] or "(nothing said)"


# ------------------------------------------------------------------ places that fit the world
_THEN = {"city": "village", "office": "room", "home": "room", "school": "hall", "hospital": "room", "control_room": "room", "spaceship": "ship_deck"}


def fits(place: str, story: dict | None, modern: bool) -> str:
    """No tower blocks in a story of castles, unless these very lines speak of modern things."""
    return _THEN.get(place, place) if story and story.get("era") == "long ago" and not modern and _THEN.get(place, place) in scenes.PLACES else place


# ------------------------------------------------------------------ checks against the words, because small models guess
_AHEAD = re.compile(r"\b(?:space ?ships?|star ?ships?|spacecraft|androids?|robots?|cyborgs?|hologra\w+|warp|hyperspace|space stations?|star systems?|lasers?|plasma|colony|colonies|orbital|clones?|genetically|interstellar|galax\w+|mechs?|servitors?|airlocks?)\b", re.I)
_TODAY = re.compile(r"\b(?:cell ?phones?|smart ?phones?|phones?|laptops?|computers?|internet|emails?|texted|television|tv|google|wi-?fi|apps?|website|videos?|jeans|t-shirts?|hoodie|credit cards?|parking lot|supermarket|microwave|helicopters?)\b", re.I)
_STEAM = re.compile(r"\b(?:carriages?|coachman|gas-?(?:light|lamp)s?|telegrams?|telegraph|railway|steam(?:er|ship|boat)?s?|cabs?|muskets?|pistols?|parlou?r|waistcoats?|top hat|dressing-gown|hansom|gentlem[ae]n|madam|footm[ae]n|governess|typewriter)\b", re.I)
_CASTLE = re.compile(r"\b(?:knights?|swords?|castles?|kingdoms?|wizards?|mages?|dragons?|squires?|taverns?|spears?|shields?|bows?|archers?|elves|elven|dwarves|sorcer\w+|goblins?|throne|peasants?|minstrels?|chainmail|catapults?)\b", re.I)
_GRIEF = re.compile(r"\b(?:blood\w*|corpses?|dead|death|die[ds]?|dying|kill\w*|murder\w*|scream\w*|terror|horror|horrible|wounds?|war|grave|torture\w*|slaughter\w*|rotting|despair|agony|drowned|bodies|tomb|ghastly|dread\w*)\b", re.I)


def _rate(rx: re.Pattern, text: str, words: int) -> float:
    return 1000 * len(rx.findall(text)) / max(1, words)


def honest(story: dict, chapters: list[list[str]]) -> dict:
    """An era needs its objects, and a dark book needs dark words."""
    text = " ".join(p for c in chapters for p in c)
    words = max(1, len(text.split()))
    seen = {"future": _rate(_AHEAD, text, words), "today": _rate(_TODAY, text, words), "old days": _rate(_STEAM, text, words), "long ago": _rate(_CASTLE, text, words)}
    era = story.get("era")
    if era and seen[era] < .12 and max(seen.values()) > max(.25, 3 * seen[era]):
        story = {**story, "era": max(seen, key=seen.get)}
    if story.get("tone") in ("dark", "frightening") and _rate(_GRIEF, text, words) < 1.6:
        story = {**story, "tone": "serious"}
    return story


_BEASTS = re.compile(r"\b(?:gryphon|griffin|turtle|tortoise|(?:dor)?mouse|rat|hare|rabbit|dodo|lion|lioness|tiger|bear|fox|badger|mole|toad|frog|owl|eagle|raven|caterpillar|lizard|cat|dog|wolf|horse|monkey|ape|dragon|goblin|troll|orc|ogre)\b", re.I)


def gender(name: str, chapters: list[list[str]], lean: float = 2.2, least: int = 3) -> str | None:
    """Man or woman, when the words around a name leave little doubt. A lower `lean` or `least` settles for likely."""
    if re.match(r"(?:Mrs|Ms|Miss|Lady|Queen|Princess|Countess|Aunt|Sister|Mother)\b", name):
        return "woman"
    if re.match(r"(?:Mr|Sir|Lord|King|Prince|Count|Uncle|Brother|Father)\b", name):
        return "man"
    words = [w for w in re.findall(r"\w+", name) if len(w) > 2 and not re.fullmatch(_TITLE + "|the|and|of", w)] or [name]
    rx = re.compile(r"(?<!Madame )(?<!Mrs )(?<!Mrs\. )(?<!Miss )\b(?:" + "|".join(map(re.escape, words)) + rf")\b(?=[^.!?]{{0,60}}[.!?,;]?[^.!?]{{0,40}}?\b(?P<p>[Hh]e|[Hh]is|him|himself|[Ss]he|[Hh]er|hers|herself)\b)")
    text = _quotes.sub(" ", " ".join(p for c in chapters for p in c))
    she = he = 0
    for k, m in enumerate(rx.finditer(text)):
        woman = m["p"].lower() in ("she", "her", "hers", "herself")
        she, he = she + woman, he + (not woman)
        if k > 400:
            break
    return "woman" if she >= least and she > lean * he else "man" if he >= least and he > lean * she else None


def beast(name: str, chapters: list[list[str]]) -> bool:
    """The Gryphon is a creature. Wolf Larsen is a man."""
    if not _BEASTS.search(name):
        return False
    text = " ".join(p for c in chapters for p in c)
    return len(re.findall(rf"\b(?:the|The) (?:\w+ )?{re.escape(name)}\b", text)) > .5 * text.count(name)


_hue = r"(?:black|dark|brown|chestnut|auburn|blond\w*|golden|fair|flaxen|yellow|sandy|red|ginger|copper|gr[ae]y\w*|white|silver|bald)"


def settle(looks: dict[str, dict], chapters: list[list[str]], steady) -> dict[str, dict]:
    """Put right what the words of the book contradict, and give hair some variety where the book says nothing."""
    out = {}
    for name, look in looks.items():
        look = dict(look)
        if name != "narrator":
            if beast(name, chapters):
                look["kind"] = "creature"
            elif look["kind"] in ("man", "woman", "boy", "girl") and (sure := gender(name, chapters)):
                look["kind"] = {"man": {"woman": "man", "girl": "boy"}, "woman": {"man": "woman", "boy": "girl"}}[sure].get(look["kind"], look["kind"])
        if look["kind"] == "girl" and look["outfit"] in ("suit", "gentleman"):
            look["outfit"] = "dress"
        if look["kind"] in ("man", "boy") and look["outfit"] == "dress":
            look["outfit"] = "suit"
        out[name] = look
    hair = [l["hair"] for l in out.values()]
    for name, look in out.items():
        told = re.search(rf"\b{_hue}\b[\w ,-]{{0,20}}\b(?:hair|haired|beard|curls|locks|braid)|\bhair[\w ,]{{0,20}}\b{_hue}\b|\b(?:old|elderly|aged)\b", said_of(name, chapters), re.I)
        if not told and (look["hair"] in ("grey", "white", "none") and look["kind"] not in ("creature", "robot") or hair.count(look["hair"]) > max(2, len(hair) * .4)):
            look["hair"] = steady(name)
    return out
