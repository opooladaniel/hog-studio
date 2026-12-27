"""What a scene can hold, and a simple planner that picks scenes from the words.

The words planner needs no download and is instant, but it can be fooled ("a sea of papers").
director.py reads the text with a local AI model instead and gives much better scenes.
"""
from __future__ import annotations

import hashlib
import re

# Every place, with the description the AI model chooses by.
ABOUT = {
    "forest": "woods, jungle",
    "mountains": "peaks, cliffs, hills, a high ridge",
    "village": "small old town, market square, street of old houses",
    "city": "modern or futuristic streets",
    "castle": "castle, palace or fortress seen from outside",
    "hall": "throne room, temple, church, great hall, ballroom",
    "room": "old-fashioned room: cottage, cabin, study, bedroom, hut",
    "tavern": "inn, pub, bar, saloon, restaurant",
    "home": "modern apartment or house inside, kitchen, bedroom",
    "office": "office, lab, police station, shop, other modern workplace",
    "school": "classroom, lecture hall, academy lesson",
    "hospital": "hospital, clinic, sickroom with beds",
    "vehicle": "inside a car, train, bus, carriage or plane",
    "sea": "beach, coast, harbour, quay or dock, open water seen from land",
    "ship_deck": "standing outside on the deck of a ship or boat",
    "underwater": "beneath the sea or a lake",
    "desert": "sand, dry wasteland, red dead planet",
    "snow": "snowfield, tundra, glacier",
    "cave": "natural cave, mine, dug tunnel, burrow",
    "dungeon": "prison cell, crypt, underground stone rooms, labyrinth",
    "graveyard": "cemetery, tomb seen from outside",
    "ruins": "broken temple, ancient or abandoned stone buildings",
    "farm": "open fields, grassland, prairie, meadow, barn, country road",
    "garden": "park, garden, courtyard, lawn",
    "swamp": "marsh, bog, moor",
    "battlefield": "war, trench, army camp, arena",
    "space": "on a moon or alien planet's surface, or floating in space",
    "spaceship": "inside a spaceship, space station or submarine",
    "control_room": "small modern room full of screens and switches: ship's bridge, drill cabin, bunker, command centre",
    "void": "dream, afterlife, spirit world, magical otherworld, inside the mind",
}
_WORDS = {
    "forest": "forest forests wood woods woodland pine pines tree trees grove jungle undergrowth thicket",
    "mountains": "mountain mountains peak peaks cliff cliffs ridge summit valley pass crag hill hills hillside",
    "village": "village town hamlet market square cottage cottages mill well street streets houses",
    "city": "city cities skyscraper skyscrapers subway highway traffic taxi downtown neon mall sidewalk skyline",
    "castle": "castle fortress keep palace battlements drawbridge citadel tower towers rampart ramparts stronghold",
    "hall": "throne hall cathedral temple church chapel court courtroom altar pillars ballroom chamber",
    "room": "room bedroom cabin table chair fireplace hearth indoors candle library study hallway curtains",
    "tavern": "tavern inn pub saloon bar innkeeper barmaid bartender ale",
    "home": "apartment sofa couch television fridge kitchen microwave",
    "office": "office desk computer cubicle keyboard laboratory lab printer meeting",
    "school": "classroom school teacher students lecture blackboard professor homework",
    "hospital": "hospital nurse doctor surgeon ward clinic stretcher bandages",
    "vehicle": "car train carriage bus compartment cockpit windshield passenger",
    "sea": "sea ocean waves harbour harbor beach shore coast island tide",
    "ship_deck": "ship ships deck sail sails mast sailor sailors helm boat bosun rigging",
    "underwater": "underwater seabed seafloor diver coral depths",
    "desert": "desert dune dunes sand sands oasis camel wasteland",
    "snow": "tundra glacier icy frozen blizzard snowfield ice",
    "cave": "cave caves cavern caverns tunnel tunnels underground mine",
    "dungeon": "dungeon crypt catacombs cell prison skeleton skeletons labyrinth",
    "graveyard": "graveyard cemetery grave graves headstone headstones gravestone tomb",
    "ruins": "ruins ruin ruined crumbling rubble",
    "farm": "farm farmhouse barn field fields meadow prairie wheat barley corn",
    "garden": "garden gardens park courtyard lawn roses fountain",
    "swamp": "swamp marsh bog moor mire reeds",
    "battlefield": "battlefield battle army armies soldiers war warriors siege trenches trench legion regiment spears",
    "space": "planet planets galaxy asteroid nebula cosmos crater moonscape",
    "spaceship": "spaceship starship spacecraft airlock hyperspace orbit bridge console thrusters",
    "control_room": "monitors consoles joystick sonar radar bunker operator controls",
    "void": "dream dreamed void spirit soulspace otherworld limbo",
}
_TIME = {
    "night": "night midnight nightfall moon moonlight stars starlight dark",
    "dawn": "dawn sunrise daybreak morning",
    "day": "noon midday daylight afternoon sunny sunlight",
    "dusk": "dusk sunset twilight evening",
}
_WEATHER = {
    "rain": "rain raining rained storm thunder lightning downpour drizzle",
    "snow": "snow snowing snowed snowfall blizzard snowflakes",
    "fog": "fog mist misty foggy haze",
    "embers": "ablaze flames ash ashes inferno embers",
}
PLACES, TIMES = list(_WORDS), list(_TIME)
WEATHERS = ["clear", *_WEATHER]
INDOORS = {"room", "hall", "cave", "tavern", "home", "office", "school", "hospital", "vehicle", "dungeon", "spaceship", "control_room", "underwater", "void"}
# The 2D painter knows the first thirteen places. The others use the nearest one.
FLAT = {"tavern": "room", "home": "room", "office": "room", "school": "room", "hospital": "room", "vehicle": "room", "ship_deck": "sea",
        "underwater": "cave", "dungeon": "cave", "graveyard": "forest", "ruins": "castle", "farm": "village", "garden": "forest",
        "swamp": "forest", "spaceship": "space", "control_room": "room", "void": "space"}
# What a scene can show besides people. Things the AI may name, all built in code.
THINGS = """dragon wolf horse dog fox deer cow donkey cat bear bird snake spider monster ghost skeleton robot giant crowd soldiers
boat carriage car train aircraft spaceship tent campfire statue throne altar chest treasure book cauldron portal magic_circle
gravestone sword table bed computer flowers tree crystal cage door tower machine fire food map
lantern boots cup phone gun letter key bag pillar hook submarine glow eye wave sea_monster""".split()
HOLDS = ["lantern", "torch", "sword", "staff", "book", "cup", "phone", "gun", "letter", "bag"]     # what somebody can carry in their hand
ROOMS = {"room", "hall", "cave", "tavern", "home", "office", "school", "hospital", "vehicle", "dungeon", "spaceship", "control_room"}   # they have corners to look at
LENSES = ["normal", "close", "low", "high", "behind"]        # how the camera looks at a shot's subject
OUTFITS = ["cloak", "armor", "robe", "dress", "suit", "casual", "uniform", "spacesuit", "rags",
           "gentleman", "doctor", "worker", "cowboy", "pirate", "ninja", "chef", "barbarian"]
KINDS = ["man", "woman", "boy", "girl", "robot", "creature"]
HAIR = ["black", "brown", "blond", "red", "grey", "white", "none"]
COLOURS = ["red", "blue", "green", "purple", "black", "white", "brown", "gold", "grey", "teal", "pink", "orange"]
DOING = ["stand", "talk", "walk", "run", "fight", "magic", "sit", "lie", "kneel"]
MOODS = ["calm", "warm", "sad", "tense", "eerie", "grand"]     # shifts the colours
TONES = ["storybook", "grim"]                             # the whole book's look
MOST_PEOPLE = 3
MIN_SCENE, MAX_SCENE = 14.0, 50.0

_rx = lambda table: {k: re.compile(r"\b(?:" + "|".join(v.split()) + r")\b", re.I) for k, v in table.items()}
_PLACE_RX, _TIME_RX, _WEATHER_RX = _rx(_WORDS), _rx(_TIME), _rx(_WEATHER)


def names_place(place: str, text: str) -> bool:
    return bool(_PLACE_RX[place].search(text))


def names(place: str, text: str) -> list[str]:
    return _PLACE_RX[place].findall(text)


# The tables hold only whole words, so one pass over the words of a text counts the same as a search for every place.
_means = lambda table: {w: [k for k, v in table.items() if w in v.split()] for words in table.values() for w in words.split()}
_PLACE, _DAYTIME, _SKY = (_PLACE_RX, _means(_WORDS)), (_TIME_RX, _means(_TIME)), (_WEATHER_RX, _means(_WEATHER))
_WORD = re.compile(r"\w+")


def _count(table: tuple[dict, dict], text: str) -> dict[str, int]:
    rx, means = table
    out = dict.fromkeys(rx, 0)
    for word in _WORD.findall(text):
        if word.isascii():
            for k in means.get(word.lower(), ()):
                out[k] += 1
        else:                                                 # a few letters, such as the long s, match in ways lower() doesn't know
            for k, r in rx.items():
                out[k] += bool(r.fullmatch(word))
    return out


def _best(scores: dict[str, float], least: float = 1) -> str | None:
    k = max(scores, key=scores.get)
    return k if scores[k] >= least else None


def plan(lines: list[dict], seconds: float, seed: str = "") -> list[dict]:
    """Scenes as dicts: start (seconds), place, time, weather, people (0-2), seed."""
    paras: list[dict] = []                                   # joined back into paragraphs
    brk = False
    for x in lines[1:]:
        if paras and paras[-1]["para"] == x["para"] and not brk:
            paras[-1]["text"] += " " + x["text"]
        else:
            paras.append(dict(para=x["para"], start=x["start"], text=x["text"], fresh=brk))
        brk = x.get("brk", False)
    everything = " ".join(p["text"] for p in paras)
    usual = _best(_count(_PLACE, everything), 2) or "mountains"
    time = _best(_count(_DAYTIME, everything)) or "dusk"
    weather = "clear"

    cuts: list[dict] = []
    for i, p in enumerate(paras):
        near = " ".join(q["text"] for q in paras[i:i + 2] if q is p or not q["fresh"])
        ahead = [p]
        for q in paras[i + 1:i + 8]:
            if q["fresh"]:
                break
            ahead.append(q)
        length = p["start"] - cuts[-1]["start"] if cuts else 0
        now, sky, air = _count(_PLACE, near), _best(_count(_DAYTIME, p["text"])), _best(_count(_SKY, p["text"]))
        if not cuts or p["fresh"] and length > 4:
            wide = " ".join(q["text"] for q in ahead)
            place = _best(now) or _best(_count(_PLACE, wide)) or (cuts[-1]["place"] if cuts else usual)
            time = _best(_count(_DAYTIME, wide)) or time
            weather = _best(_count(_SKY, wide)) or "clear"
        else:
            old = cuts[-1]["place"]
            new = _best(now, 2)
            moved = new and new != old and now[new] > now[old] and length >= MIN_SCENE
            if sky:
                time = sky
            if air:
                weather = air
            if not moved and length < MAX_SCENE:
                continue
            place = new if moved else old
        cuts.append(dict(start=0.0 if not cuts else p["start"], place=place, time=time, weather=weather, text=""))
    if not cuts:
        cuts = [dict(start=0.0, place=usual, time=time, weather=weather)]

    out = []
    for i, c in enumerate(cuts):
        end = cuts[i + 1]["start"] if i + 1 < len(cuts) else seconds
        said = " ".join(p["text"] for p in paras if c["start"] <= p["start"] < end or i == 0 and p["start"] < end)
        talk = len(re.findall(r"[“\"][^”\"]{2,}[”\"]", said))
        people = 2 if talk >= 2 else 1 if talk or re.search(r"\b(?:he|she|I|they|him|her)\b", said) else 0
        out.append(dict(start=round(c["start"], 2), place=c["place"], time=c["time"], weather=c["weather"], people=people,
                        seed=int(hashlib.sha256(f"{seed}/{i}".encode()).hexdigest()[:6], 16)))
    return out


def _look(x) -> dict:
    """One person's appearance, with anything unknown left out."""
    x = x if isinstance(x, dict) else {}
    out = {k: x[k] for k, known in (("kind", KINDS), ("outfit", OUTFITS), ("colour", COLOURS), ("hair", HAIR)) if x.get(k) in known}
    if x.get("holds") in HOLDS:
        out["holds"] = x["holds"]
    if x.get("name"):
        out["name"] = str(x["name"])[:40]
    return out


def _beat(x) -> dict | None:
    """One planned camera shot: what it looks at, how, and sometimes another place it cuts away to."""
    if not isinstance(x, dict) or not x.get("see"):
        return None
    out = dict(start=round(float(x.get("start", 0)), 2), see=str(x["see"])[:40], lens=x.get("lens") if x.get("lens") in LENSES else "normal")
    if x.get("doing") in DOING:
        out["doing"] = x["doing"]
    if x.get("place") in PLACES:
        out["place"] = x["place"]
        out.update({k: True for k in ("young", "outside") if x.get(k)})
    aside = [dict(see=str(a["see"])[:40], **({"place": a["place"]} if a.get("place") in PLACES else {}), **({"outside": True} if a.get("outside") else {}))
             for a in list(x.get("aside") or [])[:6] if isinstance(a, dict) and (a.get("see") in THINGS or a.get("see") == "place" and a.get("place") in PLACES)]
    return {**out, "aside": aside} if aside else out


def check(items: list[dict], seconds: float) -> list[dict]:
    """Validate a plan, whoever made it."""
    out = []
    for x in items:
        if x.get("place") not in PLACES or x.get("time") not in TIMES or x.get("weather") not in WEATHERS:
            raise ValueError("A scene has an unknown place, time or weather.")
        people = min(MOST_PEOPLE, max(0, int(x.get("people", 0))))
        row = dict(start=round(float(x["start"]), 2), place=x["place"], time=x["time"], weather=x["weather"],
                   people=people, seed=int(x.get("seed", 0)) & 0xFFFFFF)
        if cast := [_look(p) for p in list(x.get("cast") or [])[:people]]:
            row["cast"] = cast
        if x.get("doing") in DOING:
            row["doing"] = x["doing"]
        if x.get("mood") in MOODS:
            row["mood"] = x["mood"]
        if show := list(dict.fromkeys(t for t in list(x.get("show") or []) if t in THINGS))[:2]:
            row["show"] = show
        if x.get("where"):
            row["where"] = str(x["where"])[:80]
        if x.get("era") == "now":
            row["era"] = "now"
        if x.get("lights") == "off":
            row["lights"] = "off"
        if beats := [b for b in map(_beat, list(x.get("beats") or [])[:400]) if b and b["start"] >= row["start"]]:
            row["beats"] = beats
        out.append(row)
    out.sort(key=lambda x: x["start"])
    if not out or out[0]["start"] != 0 or out[-1]["start"] >= seconds or any(a["start"] == b["start"] for a, b in zip(out, out[1:])):
        raise ValueError("Scenes must start at 0, each at its own time, and before the chapter ends.")
    return out


SHOT, SHORTEST_SHOT, LONG_SHOT = 6.0, 3.0, 9.0


def _directed(bare: dict, beats: list[dict], start: float, end: float, same: bool) -> list[dict]:
    """The shots of a storyboarded scene. Each one carries what the camera looks at: the place, everyone, a person's number or a thing."""
    out, names, there = [], [c.get("name") for c in bare.get("cast") or []], {}
    for n, b in enumerate(beats):
        see, row = b["see"], dict(bare)
        if b.get("doing"):
            row["doing"] = b["doing"]
        if away := b.get("place"):                             # a picture of somewhere else: nobody from this scene is in it
            row.update(place=away, people=0, show=[see] if see in THINGS else there.get(away, []), seed=(bare["seed"] * 31 + PLACES.index(away)) & 0xFFFFFF)
            for k in ("cast", "doing", "lights"):
                row.pop(k, None)
            if b.get("young"):                                 # somebody remembering: they are a child there
                me = next((c for c in bare.get("cast") or [] if c.get("name") == "narrator"), (bare.get("cast") or [{}])[0])
                row.update(people=1, doing="sit", time="day", weather="clear", mood="memory", cast=[dict(kind="girl" if me.get("kind") in ("woman", "girl") else "boy", outfit="casual", colour=me.get("colour", "red"),
                                                                           hair="brown" if me.get("hair") in ("white", "grey", "none", None) else me["hair"], name="young " + me.get("name", "one"))])
            elif b.get("outside") and away == "sea":
                row["offshore"] = True
            there[away] = row["show"]                          # what was last seen there is still there
        elif see in THINGS and see not in (row.get("show") or []):
            row["show"] = [see, *(row.get("show") or [])][:2]
        if see in THINGS and row.get("doing") in ("walk", "run"):
            row["doing"] = "stand"                             # the camera has stopped on the thing, so they have too
        if not away and see not in THINGS:
            row["aside"] = b.get("aside", [])
        aim = see if see in THINGS else str(names.index(see)) if see in names and not away else "people" if see == "everyone" and row["people"] else "place"
        at, stop = start if n == 0 else b["start"], beats[n + 1]["start"] if n + 1 < len(beats) else end
        out.append({**row, "start": at, "shot": len(out), "aim": aim, "lens": b["lens"], "cut": bool(out) or same})
        if stop - at > LONG_SHOT:                              # a long line gets a second angle
            out.append({**out[-1], "start": round((at + stop) / 2, 2), "shot": len(out), "lens": ("low" if b["lens"] != "low" else "normal") if aim == "place" or aim in THINGS else "normal" if b["lens"] == "close" else "close", "cut": True,
                        "aim": "people" if aim == "place" and row["people"] and not b.get("young") else "0" if b.get("young") else aim})
    return out


FACES, NAMED = 5, 2                                          # the most shots of people in a row, and when something the line names may cut in


def vary(shots: list[dict]) -> list[dict]:
    """Cut away from a room once it has been faces for a while: to what the line names, to what they are watching,
    outside, or to a corner of the room. The people keep talking over it."""
    run, last, corner, seen, there = 0, -99, 0, {}, {}
    for i, s in enumerate(shots):
        aside = s.pop("aside", None)
        if aside is None:                                     # already a thing or another place
            run, seen[s.get("aim")] = 0, i
            there[s["place"]] = s.get("show") or []
            continue
        run = 1 if not s["shot"] and i and shots[i - 1]["place"] != s["place"] else run + 1
        room = s["place"] in ROOMS
        again = i + 1 < len(shots) and shots[i + 1].get("aside") is None   # the story cuts away next anyway
        if not room or not s["shot"] or run <= NAMED or again and run <= FACES + 1:
            continue
        named = next((a for a in aside if not a.get("outside") and i - seen.get(a["see"] if a["see"] != "place" else a["place"], -99) > 8), None)
        out = next((a for a in aside if a.get("outside") and i - last > 24), None)
        if not named and run <= FACES:
            continue
        to = named or out
        if to and to.get("place"):
            s.update(place=to["place"], people=0, show=[to["see"]] if to["see"] in THINGS else list(there.get(to["place"], [])), seed=(s["seed"] * 31 + PLACES.index(to["place"])) & 0xFFFFFF, aim=to["see"], lens="normal")
            for k in ("cast", "doing", "lights"):
                s.pop(k, None)
            if to.get("outside"):
                last = i
                if to["place"] == "sea":
                    s["offshore"] = True
        elif to:
            s.update(show=[to["see"], *(t for t in s.get("show") or [] if t != to["see"])][:2], aim=to["see"], lens="close")
        else:
            s.update(aim="detail", corner=corner, lens="normal")
            corner += 1
        seen[to["see"] if to and to["see"] != "place" else to["place"] if to else "detail"] = i
        run = 0
    return shots


def shots(plan: list[dict], lines: list[dict], seconds: float) -> list[dict]:
    """Cut each scene into camera shots, changing at the start of a spoken line. Shot 0 shows the whole place.
    A scene the AI has storyboarded brings its own shots, in beats."""
    out, starts = [], [x["start"] for x in lines]
    for i, s in enumerate(plan):
        end, at, n = plan[i + 1]["start"] if i + 1 < len(plan) else seconds, s["start"], 0
        bare = {k: v for k, v in s.items() if k not in ("where", "beats")}
        same = i and all(plan[i - 1].get(k) == s.get(k) for k in ("place", "time", "weather", "seed"))
        beats = [b for b in s.get("beats") or [] if s["start"] <= b["start"] < end - 1]
        if beats:
            out += _directed(bare, beats, at, end, bool(same))
            continue
        while True:
            out.append({**bare, "start": at, "shot": n + (1 if same else 0), "cut": n > 0 or bool(same)})
            ahead = [t for t in starts if at + SHORTEST_SHOT <= t <= end - SHORTEST_SHOT]
            if not ahead or end - at < SHOT * 1.5:
                break
            at, n = min(ahead, key=lambda t: abs(t - at - SHOT)), n + 1
    return vary(out)
