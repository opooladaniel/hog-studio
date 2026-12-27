"""How a book looks: 2D or 3D people, 2D or 3D backgrounds, and what the person making the video changed about them."""
from __future__ import annotations

import re

from . import scenes

_HEX = re.compile(r"#[0-9a-fA-F]{6}")
COLOUR = "colour"
# Every setting: a list of choices, or (least, normal, most) in percent. The screen is built from this too.
SETTINGS = {
    "people": {"as": ["3d", "2d", "art"], "pixels": ["fine", "medium", "chunky"], "moves": ["drawn", "smooth", "snappy"], "size": (75, 100, 130), "head": (70, 100, 160),
               "outline": (0, 100, 300), "bright": (50, 100, 160), "contrast": (50, 100, 160), "colour": (0, 100, 200), "warmth": (-100, 0, 100)},
    "back": {"as": ["3d", "2d"], "paint": ["painted", "flat", "pixel", "ink"], "steps": (0, 50, 100), "outline": (0, 100, 300), "bright": (40, 100, 160), "contrast": (50, 100, 160),
             "colour": (0, 100, 200), "warmth": (-100, 0, 100), "haze": (10, 100, 300), "blur": (0, 100, 200), "sky": COLOUR, "light": COLOUR},
    "all": {"pixels": ["fine", "medium", "chunky"], "colours": (0, 100, 200), "dither": (0, 100, 110), "glow": (0, 100, 250), "edges": (0, 100, 200)},
}
SKINS = ["light", "fair", "tan", "brown", "dark", "green", "blue", "grey"]
HAIRSTYLES = ["short", "long", "ponytail", "bun", "curly", "spiky", "bald"]
LOOKS = {"kind": scenes.KINDS, "outfit": scenes.OUTFITS, "hair": scenes.HAIR, "colour": scenes.COLOURS, "colour2": scenes.COLOURS, "skin": SKINS, "height": ["short", "normal", "tall"],
         "hat": ["auto", "yes", "none"], "hairstyle": HAIRSTYLES, "beard": ["none", "short", "long"], "holds": ["nothing", *scenes.HOLDS]}
_OWN_COLOUR = {"hair", "colour", "colour2"}                    # these also take any colour, as #rrggbb
UNNAMED = [f"Person {i}" for i in range(1, scenes.MOST_PEOPLE + 1)]   # stand in for people the story doesn't name


def _part(got, rules: dict, all_of_it: bool = False) -> dict:
    out = {}
    for k, rule in rules.items():
        v = got.get(k) if isinstance(got, dict) else None
        if v is None:
            continue
        if rule == COLOUR:
            if isinstance(v, str) and _HEX.fullmatch(v):
                out[k] = v.lower()
        elif isinstance(rule, list):
            if v in rule and (all_of_it or v != rule[0]):
                out[k] = v
        elif isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
            v = round(min(rule[2], max(rule[0], v)))
            if all_of_it or v != rule[1]:
                out[k] = v
    return out


def style(got) -> dict:
    """Only known settings inside their limits, and only those that differ from normal."""
    got = got if isinstance(got, dict) else {}
    out = {part: x for part, rules in SETTINGS.items() if (x := _part(got.get(part), rules))}
    rules = {k: v for k, v in SETTINGS["back"].items() if k not in ("as", "paint", "steps")}
    places = got.get("places") if isinstance(got.get("places"), dict) else {}
    if one := {p: x for p in scenes.PLACES if (x := _part(places.get(p), rules, True))}:
        out["places"] = one
    return out


def look(got) -> dict:
    got = got if isinstance(got, dict) else {}
    return {k: v for k, allowed in LOOKS.items() if isinstance(v := got.get(k), str) and (v in allowed or k in _OWN_COLOUR and _HEX.fullmatch(v))}


def dress(cast: list[dict], people: int, looks: dict) -> list[dict]:
    """Put the changes on whoever is in a scene."""
    out = []
    for i in range(people):
        who = cast[i] if i < len(cast) else {}
        name = who.get("name") or UNNAMED[min(i, len(UNNAMED) - 1)]
        mine = looks.get(name) or {}
        if name.startswith("young ") and name not in looks:     # a memory: the same person as a child
            mine = {k: v for k, v in (looks.get(name[6:]) or {}).items() if k in ("colour", "skin") or k == "hair" and v not in ("grey", "white", "none")}
        if who or mine:
            who = {**({} if who else {"colour": ["red", "blue", "green"][i % 3], "name": UNNAMED[i]}), **who, **mine}
            if who.get("holds") == "nothing":
                who.pop("holds")
        out.append(who)
    return out if any(out) else []


def apply(plan: list[dict], got: dict, looks: dict) -> list[dict]:
    """Finished shots, wearing the book's style."""
    out = []
    for s in plan:
        s = dict(s)
        if looks and s.get("people") and (cast := dress(s.get("cast") or [], s["people"], looks)):
            s["cast"] = [c or {"colour": ["red", "blue", "green"][i % 3]} for i, c in enumerate(cast)]
        if got:
            mine = {k: v for k, v in got.items() if k != "places"}
            if here := got.get("places", {}).get(s["place"]):
                mine["back"] = {**mine.get("back", {}), **here}
            if mine:
                s["style"] = mine
        out.append(s)
    return out
