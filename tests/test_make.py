import json
import subprocess

import numpy as np
import pytest
from fastapi.testclient import TestClient

from hogstudio import director, media, scenes
from hogstudio.epub import SCENE
from hogstudio.library import Cancelled, Library, caption_cues
from hogstudio.paint import H, W, Scene


def test_only_changed_lines_are_narrated_again(project, fake):
    engine = fake.engines["kokoro"]
    project.narrate(2, fake)
    first = len(engine.said)
    assert first == len(set(engine.said)) and project.status(2, fake)["audio"] == "ready"
    project.narrate(2, fake)
    assert len(engine.said) == first
    ch = project.chapter(2)
    project.update_chapter(2, text="\n".join("***" if p == "<SCENE>" else p for p in ch["paras"]).replace("since noon", "since dawn"))
    assert project.status(2, fake)["audio"] == "old"
    project.narrate(2, fake)
    assert len(engine.said) == first + 1 and "since dawn" in engine.said[-1]
    from hogstudio.text import Pronunciations
    Pronunciations([("Quillon", "Kwillon")]).save(project.dir / "pronunciations.csv")
    timing = project.narrate(2, fake)
    assert len(engine.said) == first + 2 and "Kwillon" in engine.said[-1]
    assert "Quillon" in project.path("audio", 2, "srt").read_text(encoding="utf-8")
    ends = [x["end"] for x in timing["lines"]]
    assert ends == sorted(ends) and ends[-1] < timing["seconds"]


def test_stopping_keeps_finished_lines(project, fake):
    engine, calls = fake.engines["kokoro"], iter([False, False, False, True])
    with pytest.raises(Cancelled):
        project.narrate(2, fake, cancelled=lambda: next(calls))
    assert len(engine.said) == 3
    project.narrate(2, fake)
    assert len(engine.said) == len(set(engine.said))


def test_suspicious_lines_are_marked(project, fake):
    engine, say = fake.engines["kokoro"], fake.engines["kokoro"].say
    engine.say = lambda t, v, s: (np.zeros(2400, np.float32), 24000) if "forest road" in t else say(t, v, s)
    assert [x["text"][:15] for x in project.narrate(2, fake)["lines"] if x.get("check")] == ["The forest road"]


def test_captions_cover_every_word():
    text = "“Go,” he said. " + "A long sentence, with a comma, that keeps on going until it is far too wide for one caption. " * 3
    cues = caption_cues([dict(start=1, end=9, text=text)])
    assert " ".join(c["text"] for c in cues).split() == text.split()
    assert max(len(c["text"]) for c in cues) <= 80 and cues[0]["start"] == 1 and abs(cues[-1]["end"] - 9) < .01


def test_scenes_follow_the_story(project, fake):
    project.narrate(2, fake)
    got = project.scenes(2)
    assert [(s["place"], s["time"]) for s in got] == [("forest", "night"), ("village", "night")]
    assert got[0]["weather"] == "rain"
    got[1]["place"] = "castle"
    project.set_scenes(2, got)
    assert project.scenes(2)[1]["place"] == "castle"
    with pytest.raises(ValueError):
        project.set_scenes(2, [{**got[0], "place": "../etc"}])


class FakeAI:
    def __init__(self):
        self.asked = 0

    def load(self, *a):
        pass

    def plan(self, items, known, progress, cancelled, title, story=None):
        self.asked += 1
        scene = dict(where="the forest road", place="forest", time="night", weather="rain", people=["Maren"], doing="walk", show=["horse"], line=1)
        return [scene, {**scene, "where": "the inn", "place": "tavern", "line": len(items) // 2, "people": ["Maren", "the innkeeper"], "doing": "talk", "show": []}], {"Maren": dict(kind="woman", outfit="cloak", colour="red", hair="black")}


def test_the_ai_plan_is_used_kept_and_can_be_edited(project, fake):
    timing = project.narrate(2, fake)
    project.data["planner"], ai = "good", FakeAI()
    project.direct(2, ai)
    project.direct(2, ai)
    got, by = project.scenes_by(2)
    assert ai.asked == 1 and by == "ai" and [s["place"] for s in got] == ["forest", "tavern"] and got[0]["start"] == 0
    assert got[0]["cast"][0]["colour"] == got[1]["cast"][0]["colour"] == "red" and got[1]["people"] == 2
    cut = scenes.shots(got, timing["lines"], timing["seconds"])
    assert {s["start"] for s in got} <= {s["start"] for s in cut} and all(x["start"] in [0, *(y["start"] for y in timing["lines"])] or x["start"] in [s["start"] for s in got] for x in cut)
    got[0]["place"] = "swamp"
    project.set_scenes(2, got)
    assert project.scenes_by(2)[1] == "you" and project.scenes(2)[0]["cast"][0]["name"] == "Maren"


def test_ai_answers_are_kept_honest():
    from hogstudio.director import tidy
    row = {"where": "x", "place": "home", "time": "day", "people": ["Al", "Al", ""], "doing": "sit"}
    window = [dict(line=1, text="Al sat in the kitchen with his dog."), dict(line=5, text="Snow fell on the yard.")]
    got = tidy([{**row, "from": 2, "weather": "snow", "show": []}, {**row, "from": 1, "weather": "snow", "show": ["dragon", "dog"]}, {**row, "from": 9, "weather": "clear", "show": []}], window, None)
    assert [(s["line"], s["weather"], s["show"], s["people"]) for s in got] == [(1, "clear", ["dog"], ["Al"]), (5, "snow", [], ["Al"])]


def test_animals_and_crowds_are_not_people():
    from hogstudio.director import tidy
    row = {"where": "x", "place": "snow", "time": "day", "weather": "clear", "doing": "walk", "show": [], "from": 1}
    get = lambda text, people: tidy([{**row, "people": people}], [dict(line=1, text=text)], None)[0]
    a = get("The dogs stopped. “I am tired,” said Inge.", ["Inge", "dogs", "the narrator"])
    assert a["people"] == ["Inge"] and a["show"] == ["dog"]
    assert get("I watched the crowd.", ["the narrator", "the crowd"])["people"] == ["narrator"]
    assert get("Mara lifted the lantern.", ["Mara", "the lantern"])["people"] == ["Mara"]
    assert get("Wolf Larsen turned.", ["Wolf Larsen"])["people"] == ["Wolf Larsen"]


def test_clear_words_settle_the_time_of_day():
    from hogstudio.director import tidy
    row = {"where": "road", "place": "forest", "weather": "clear", "people": [], "doing": "walk", "show": [], "time": "day"}
    window = [dict(line=1, text="Rain had followed her since noon. By nightfall it had caught her."), dict(line=2, text="The village was quiet.")]
    assert [s["time"] for s in tidy([{**row, "from": 1}, {**row, "from": 2}], window, None)] == ["night", "night"]
    assert tidy([{**row, "from": 1}], [dict(line=1, text="“Wait until midnight,” he said.")], None)[0]["time"] == "day"


def test_names_places_and_kinds_are_tidied():
    from hogstudio.director import believable, same_person, spot
    assert same_person("the Count", ["Count Dracula", "Mina"]) == "Count Dracula"
    assert same_person("the captain", ["Captain Rusk", "Captain Vane"]) == "the captain"
    assert spot("great bedroom with log fire", "hall") == "room" and spot("bedroom", "home") == "home" and spot("the great hall", "hall") == "hall"
    lines = [dict(text="T"), dict(text="Mina wore her blue dress. She smiled."), dict(text="Grub the goblin grinned.")]
    creature = dict(kind="creature", outfit="dress", colour="blue", hair="brown")
    assert believable("Mina", creature, lines)["kind"] == "woman" and believable("Grub", creature, lines)["kind"] == "creature"


def test_the_ai_reads_every_line_once():
    from hogstudio.director import WINDOW, passages
    items = [dict(text="Title", para=-1)] + [dict(text=f"Line {i} " + "word " * (i % 40), para=i // 3, brk=i % 50 == 0) for i in range(1, 400)]
    windows = passages(items)
    assert " ".join(p["text"] for w in windows for p in w).split() == " ".join(x["text"] for x in items[1:]).split()
    assert all(sum(len(p["text"].split()) for p in w) <= WINDOW + 120 for w in windows)


def test_long_chapters_get_several_scenes():
    lines = [dict(start=0, end=1, text="T", para=-1)] + [dict(start=i * 10, end=i * 10 + 9, text="They talked.", para=i) for i in range(1, 60)]
    got = scenes.plan(lines, 600)
    gaps = np.diff([s["start"] for s in got] + [600])
    assert len(got) > 8 and gaps.max() <= 62 and len({s["seed"] for s in got}) == len(got)


@pytest.mark.parametrize("place", scenes.PLACES)
def test_every_place_draws(place):
    for i, time in enumerate(scenes.TIMES):
        for weather in scenes.WEATHERS:
            f = Scene(place, time, weather, i % 3, i).frame(3, 10)
            assert f.shape == (H, W, 3) and f.dtype == np.uint8 and f.std() > 5
    a, b = (Scene(place, "night", "rain", 1, 5).frame(2, 9) for _ in range(2))
    assert (a == b).all()


def test_video_matches_the_audio(project, fake):
    project.update_chapter(3, text="They reached the sea at dawn.\n***\nInside the cabin a candle glowed.")
    timing = project.narrate(3, fake)
    project.data["look"] = "2d"
    project.film(3)
    p = subprocess.run([media.ffmpeg(), "-hide_banner", "-i", str(project.path("video", 3, "mp4")), "-map", "0:v", "-f", "null", "-"], capture_output=True, text=True)
    assert "1920x1080" in p.stderr and p.returncode == 0
    h, m, s = p.stderr.split("Duration: ")[1].split(",")[0].split(":")
    assert abs(int(h) * 3600 + int(m) * 60 + float(s) - timing["seconds"]) < .3
    assert project.path("video", 3, "png").exists() and project.status(3, fake)["video"] == "ready"


@pytest.fixture
def client(tmp_path, fake):
    from hogstudio.server import create_app
    app = create_app(tmp_path / "home")
    app.state.voices.engines = fake.engines
    return TestClient(app, base_url="http://127.0.0.1", headers={"X-Hog-Studio": "1"})


def test_app_from_upload_to_mp3(client, book):
    import time
    r = client.post("/api/books", files={"file": ("a.epub", book.read_bytes())})
    bid = r.json()["id"]
    assert client.post(f"/api/books/{bid}/make", json=dict(chapters=[3], what="audio")).status_code == 200
    for _ in range(100):
        if client.get("/api/jobs").json()[-1]["state"] == "done":
            break
        time.sleep(.1)
    info = client.get("/api/books/" + bid).json()
    assert info["rows"][2]["audio"] == "ready" and client.get(f"/files/{bid}/3.mp3").content[:3] == b"ID3"
    assert client.get("/api/scene.png?place=sea&time=dusk&weather=clear").content[1:4] == b"PNG"
    assert client.delete("/api/books/" + bid).status_code == 200 and client.get("/api/books/" + bid).status_code == 404


def test_app_refuses_other_websites_and_bad_input(client, book):
    assert client.get("/api/state", headers={"Host": "evil.example"}).status_code == 403
    assert client.post("/api/stop", headers={"X-Hog-Studio": ""}).status_code == 403
    assert client.post("/api/books", files={"file": ("a.epub", b"junk")}).status_code == 400
    assert client.get("/api/books/..%2f..").status_code == 404
    bid = client.post("/api/books", files={"file": ("a.epub", book.read_bytes())}).json()["id"]
    assert client.put(f"/api/books/{bid}/settings", json=dict(voice="kokoro:nobody", speed=1)).status_code == 400
    assert client.get(f"/files/{bid}/2.json").status_code == 404
    assert client.get("/api/scene.png?place=nowhere&time=dusk&weather=clear").status_code == 400


def test_the_same_book_opens_once(tmp_path, book):
    lib = Library(tmp_path / "home")
    assert lib.add(book) is lib.add(book) and len(lib.all()) == 1
    assert json.loads((lib.all()[0].dir / "book.json").read_text(encoding="utf-8"))["title"] == "The Lantern Road"


def test_3d_frames_arrive_in_order_even_if_a_window_closes(monkeypatch):
    import threading
    from hogstudio import draw3d
    d = draw3d.Drawer()
    scene = dict(place="sea", time="day", weather="clear", people=0, seed=1)
    stop = threading.Event()
    lost = []

    def artist():
        while not stop.is_set():
            job = d.take(.2)
            if not job:
                continue
            if job["from"] == 1.0 and not lost:              # this window closes without answering
                lost.append(job)
                d.out[job["id"]]["at"] -= 100
                continue
            first = round(job["from"] * 24)
            pics = np.stack([np.full((H, W, 3), (first + i) % 250, np.uint8) for i in range(job["count"])])
            d.give(job["id"], pics.tobytes())
    threading.Thread(target=artist, daemon=True).start()
    try:
        assert [int(f[0, 0, 0]) for f in d.frames(scene, 60, 2.5)] == list(range(60))
        assert lost and not d.out and not d.todo
    finally:
        stop.set()


def test_3d_problems_are_explained():
    import threading
    from hogstudio.draw3d import DrawError, Drawer
    d = Drawer()
    scene = dict(place="sea", time="day", weather="clear", people=0, seed=1)
    threading.Thread(target=lambda: d.give(d.take()["id"], b"", "no WebGL"), daemon=True).start()
    with pytest.raises(DrawError, match="Choose 2D"):
        next(d.frames(scene, 1, 1))


def test_3d_draws_everything_a_plan_can_hold():
    import re
    from pathlib import Path
    import hogstudio
    web = Path(hogstudio.__file__).parent / "web/three"
    js, more, cast = ((web / f).read_text(encoding="utf-8") for f in ("scenes3d.js", "places3d.js", "cast3d.js"))
    body = js[js.index("const PLACES = {"):js.index("export const PLACE_NAMES")] + more[more.index("export const MORE"):]
    assert set(re.findall(r"^  (\w+)\(s\) \{", body, re.M)) == set(scenes.PLACES)
    things = cast[cast.index("const THINGS = {"):cast.index("\nfunction stand")]
    assert set(re.findall(r"^  (\w+)(?::|\(s)", things, re.M)) == set(scenes.THINGS)
    table = lambda name: set(re.findall(r"(\w+): \"#", re.search(rf"const {name} = {{(.*?)}}", cast)[1]))
    assert table("DYE") == set(scenes.COLOURS) and table("HAIR") | {"none"} == set(scenes.HAIR)
    models = (web / "models3d.js").read_text(encoding="utf-8")
    outfits = models[models.index("const OUTFIT = {"):models.index("export const OUTFITS")]
    assert set(re.findall(r"^  (\w+): \(", outfits, re.M)) == set(scenes.OUTFITS)
    files = {f.stem for f in (web / "models").glob("*.glb")}
    listed = set(re.search(r"PEOPLE = `(.*?)`", models, re.S)[1].split()) | set(re.findall(r"(\w+): 0\.\d", re.search(r"BEASTS = {(.*?)}", models)[1])) | {"clips", "skeleton", "dragon", "robot"}
    assert listed == files
    from hogstudio.director import _named
    assert set(_named) == set(scenes.THINGS)


def test_changing_the_look_marks_the_video_as_old(project, fake):
    timing = project.narrate(3, fake)
    one = project.video_id(3, timing)
    project.data["look"] = "2d"
    assert project.video_id(3, timing) != one


def test_the_voice_can_be_deleted_to_free_space(client):
    lib, voices = client.app.state.lib, client.app.state.voices
    from hogstudio.voices import Kokoro
    voices.engines = {"kokoro": Kokoro(lib.root)}
    folder = voices.engines["kokoro"].dir
    folder.mkdir(parents=True)
    (folder / "kokoro-v1.0.fp16.onnx").write_bytes(b"x" * 1000)
    assert client.get("/api/storage").json()["voice"] == 1000
    assert client.delete("/api/voice").status_code == 200 and client.get("/api/storage").json()["voice"] == 0


def test_clothes_and_hair_fit_the_story():
    lines = lambda t: [dict(text=t, start=0, line=0)]
    look = dict(kind="woman", outfit="casual", colour="grey", hair="white")
    past = director.dressed({"Mara Quillon": look}, {"forest", "village"}, lines("Mara lifted the lantern. The villagers had gone, and her grandmother was dead."))["Mara Quillon"]
    assert past["outfit"] == "cloak" and past["hair"] != "white"
    now = director.dressed({"Mara": look}, {"forest"}, lines("Mara dropped the lantern by the castle and took out her phone. Her white hair was wet."))["Mara"]
    assert now["outfit"] == "casual" and now["hair"] == "white"


def test_storyboard_shows_what_the_line_is_about():
    scene = dict(place="control_room", people=["narrator", "Peter Bell"], doing="fight", beats=[], show=[])
    pick = lambda text, see, at="here", lens="normal": dict(line=0, text=text, see=see, at=at, lens=lens)
    got = director.steady([pick("We were a long way out.", "narrator"), pick("The hook swung over the wall.", "narrator"), pick("It had a sharp point.", "Peter Bell"),
                           pick("“Is that a tree?” said Peter.", "narrator"), pick("I folded my arms.", "Peter Bell")], scene, "none", wet=True)
    assert [b["see"] for b in got] == ["place", "hook", "hook", "Peter Bell", "narrator"]
    assert [b.get("place") for b in got] == [None, "underwater", "underwater", None, None]     # a giant hook doesn't fit in a cabin
    assert got[1]["lens"] != got[2]["lens"] and all(b["doing"] != "fight" for b in got)
    assert "cat" not in director.things_in("Did they catch him?") and "tree" not in director.things_in("It was as tall as a tree.") and director.things_in("No dogs barked.") == []


def test_storyboard_becomes_timed_shots():
    plan = scenes.check([dict(start=0, place="village", time="night", weather="clear", people=1, seed=5, doing="walk", lights="off", cast=[dict(kind="woman", name="Mara", holds="lantern")],
                              beats=[dict(start=0, see="place", lens="high"), dict(start=6, see="Mara", lens="close"), dict(start=11, see="boots", lens="low"), dict(start=15, see="wave", lens="low", place="sea"), dict(start=18, see="x", lens="silly")])], 25)
    got = scenes.shots(plan, [dict(start=0)], 25)
    assert [s["aim"] for s in got] == ["place", "0", "boots", "wave", "place"] and [s["start"] for s in got] == [0, 6, 11, 15, 18]
    assert got[2]["show"] == ["boots"] and got[2]["doing"] == "stand" and got[3]["place"] == "sea" and got[3]["people"] == 0 and "cast" not in got[3]
    assert got[0]["cast"][0]["holds"] == "lantern" and got[0]["lights"] == "off" and got[4]["lens"] == "normal"


def test_long_room_scenes_breathe_and_memories_are_shown():
    assert director.remembered("I was nine years old. Snow was falling, and I stood by the stove in my uncle's kitchen.", "control_room", True) == "home"
    assert director.remembered("When I was a girl, I shared a room with my brother.", "control_room", True) == "home"
    assert director.remembered("The kitchen was on fire.", "hall", False) is None and director.remembered("“When I was a boy we had a farm,” he said.", "hall", False) is None
    beat = lambda i, text="We waited.": dict(start=i * 5, see="narrator", lens=("close", "normal")[i % 2], text=text)
    row = dict(start=0, place="control_room", time="night", weather="clear", people=1, seed=5, cast=[dict(kind="woman", name="narrator")])
    def cut(beats, chapter, wet=False, **k):
        director.breathe(beats, {**row, **k}, chapter, wet)
        assert not any("text" in b for b in beats)
        return scenes.shots(scenes.check([{**row, **k, "beats": beats}]
                                         , len(beats) * 5), [dict(start=0)], len(beats) * 5)
    def longest(got):
        most = run = 0
        for s in got:
            run = run + 1 if s["aim"] == "0" else 0
            most = max(most, run)
        return most
    ship = cut([beat(i) for i in range(40)], "The drillship was forty miles off the shore. The crew slept.")
    assert longest(ship) == 5 and 1 <= sum(s["place"] == "sea" for s in ship) <= 2 and all(s["people"] == 0 and s.get("offshore") for s in ship if s["place"] == "sea")
    assert len({s["corner"] for s in ship if s["aim"] == "detail"}) >= 3 and not any("aside" in s for s in ship)
    bunker = cut([beat(i) for i in range(24)], "They hid in the bunker.")
    assert longest(bunker) == 5 and {s["place"] for s in bunker} == {"control_room"}
    named = cut([beat(i, "She picked up the phone and dialled." if i == 4 else "We waited.") for i in range(8)], "They hid in the bunker.")
    assert named[4]["aim"] == "phone" and named[4]["show"][0] == "phone" and longest(named) == 4
    sunk = cut([beat(i, "The camera drifted past the post." if i == 4 else "We waited.") for i in range(8)], "", True)
    assert sunk[4]["place"] == "underwater" and sunk[4]["show"] == ["pillar"] and sunk[4]["people"] == 0
    field = cut([beat(i) for i in range(24)], "They walked.", place="farm")
    assert all(s["aim"] == "0" for s in field)
    looks = director.dressed({"narrator": dict(kind="woman", outfit="casual", colour="grey", hair="black"), "Bo": dict(kind="man", outfit="casual", colour="red", hair="black")}, {"home"}, [dict(text="I waved to Bo.")])
    assert looks["narrator"]["colour"] not in ("grey", "red")
    plan = scenes.check([dict(start=0, place="control_room", time="night", weather="clear", people=1, seed=5, cast=[dict(kind="woman", name="narrator", colour="gold")],
                              beats=[dict(start=0, see="place"), dict(start=5, see="place", place="home", young=True), dict(start=10, see="place", place="sea", outside=True)])], 16)
    got = scenes.shots(plan, [dict(start=0)], 16)
    assert got[1]["cast"][0]["kind"] == "girl" and got[1]["people"] == 1 and got[1]["mood"] == "memory" and got[2]["offshore"] and got[2]["people"] == 0


def test_looks_and_styles():
    import re
    from pathlib import Path
    from hogstudio import styles
    assert styles.style({"people": {"as": "2d", "head": 999, "size": 100, "outline": True, "nope": 1}, "back": {"as": "3d", "sky": "red", "light": "#AABBCC"}, "x": 1}) == {"people": {"as": "2d", "head": 160}, "back": {"light": "#aabbcc"}}
    assert styles.style("x") == {} and styles.style({"back": [1], "places": {"nowhere": {"bright": 60}, "forest": {"bright": 100, "paint": "ink"}}}) == {"places": {"forest": {"bright": 100}}}
    assert styles.look({"kind": "woman", "outfit": "pyjamas", "colour": "#FF6600", "hair": "url(x)", "skin": "tan"}) == {"kind": "woman", "colour": "#FF6600", "skin": "tan"}
    shot = dict(place="forest", people=2, cast=[dict(name="Ada", colour="red", holds="cup"), dict(name="young Ada", colour="red", hair="brown")])
    looks = {"Ada": dict(colour="blue", outfit="pirate", hair="white", holds="nothing")}
    got = styles.apply([shot], {"back": {"haze": 50}, "places": {"forest": {"bright": 60}}}, looks)[0]
    assert got["cast"] == [dict(name="Ada", colour="blue", outfit="pirate", hair="white"), dict(name="young Ada", colour="blue", hair="brown")]
    assert got["style"] == {"back": {"haze": 50, "bright": 60}} and shot["cast"][0]["colour"] == "red"
    assert styles.apply([shot], {}, {}) == [shot]                # nothing changed: videos made before stay up to date
    crowd = styles.apply([dict(place="forest", people=2)], {}, {"Person 2": dict(outfit="chef")})[0]["cast"]
    assert crowd[0]["colour"] == "red" and crowd[1]["outfit"] == "chef"
    web = Path(scenes.__file__).parent / "web"
    wear = (web / "three" / "people2d.js").read_text(encoding="utf-8")
    assert set(re.findall(r"^  (\w+): \(", wear[wear.index("const WEAR = {"):wear.index("// ----")], re.M)) == set(scenes.OUTFITS)
    assert set(re.findall(r'"(\w+)"', re.search(r"HAIRSTYLES = \[(.*?)\]", wear).group(1))) == set(styles.HAIRSTYLES)
    skins = re.search(r"const SKINS = \{(.*?)\}", (web / "three" / "cast3d.js").read_text(encoding="utf-8")).group(1)
    assert re.findall(r"(\w+): \"", skins) == styles.SKINS
    screen = (web / "look.js").read_text(encoding="utf-8")
    for part, rules in styles.SETTINGS.items():
        for k in rules:
            assert k == "as" or f'["{k}", ' in screen, (part, k)


def test_look_is_saved(client, book):
    bid = client.post("/api/books", files={"file": ("a.epub", book.read_bytes())}).json()["id"]
    assert client.get("/api/books/" + bid).json()["style"] == {}
    r = client.put(f"/api/books/{bid}/look", json=dict(style={"people": {"as": "2d"}, "bad": 1}, looks={"Mara": {"hair": "red", "x": "y"}}, everywhere=True))
    info = client.get("/api/books/" + bid).json()
    assert r.status_code == 200 and info["style"] == {"people": {"as": "2d"}} and info["looks"] == {"Mara": {"hair": "red"}}
    one = dict(start=0, place="forest", time="day", weather="clear", people=1, seed=1, cast=[dict(name="Mara", hair="black")])
    assert client.post(f"/api/books/{bid}/dress", json=dict(style={}, looks={"Mara": {"hair": "red"}}, scenes=[one])).json()[0]["cast"][0]["hair"] == "red"
    new = client.post("/api/books", files={"file": ("b.txt", b"Chapter 1\n\nHello there. This is a small book for a test.")}).json()["id"]
    assert client.get("/api/books/" + new).json()["style"] == {"people": {"as": "2d"}}


def test_changing_the_look_makes_the_video_out_of_date(project, fake):
    project.narrate(2, fake)
    timing = project.timing(2)
    before = project.video_id(2, timing)
    project.set_style({}, {})
    assert project.video_id(2, timing) == before
    project.set_style({"back": {"as": "2d"}}, {})
    assert project.video_id(2, timing) != before


def test_captions_do_not_join_letters():
    from hogstudio.video import font
    f = font(16)
    assert f.getlength("fi") == f.getlength("f") + f.getlength("i") and f.getlength("fl") == f.getlength("f") + f.getlength("l")


def test_remembered_status_never_goes_stale(tmp_path, project, fake):
    """The book page remembers what it worked out. Whatever changes, it must say what working it out again says."""
    from hogstudio.text import Pronunciations
    p, n = project, 2
    p.data.update(look="2d", planner="words")
    p.narrate(n, fake)
    p.film(n)
    fresh = lambda: [p.status(i, fake) for i in range(1, len(p.chapters) + 1)]
    seen = []

    def same(what):
        assert p.statuses(fake) == fresh() == p.statuses(fake), what
        seen.append(tuple(p.statuses(fake)[n - 1][k] for k in ("audio", "video")))
    same("made")
    assert seen == [("ready", "ready")]
    title, paras = p.chapter(n)["title"], list(p.chapter(n)["paras"])
    p.update_chapter(n, title="Another name"); same("title")
    p.update_chapter(n, title=title); same("title back")
    p.update_chapter(n, text="Something else entirely."); same("text")
    p.update_chapter(n, text="\n\n".join("***" if x == SCENE else x for x in paras)); same("text back")
    p.data["speed"] = 1.2; same("speed")
    p.data["speed"] = 1.0; same("speed back")
    p.data["voice"] = "kokoro:bm_george"; same("voice")
    p.data["voice"] = "kokoro:nobody"; same("a voice that is gone")
    p.data["voice"] = "kokoro:af_heart"; same("voice back")
    word = next(w for w in paras[0].split() if w.isalpha() and len(w) > 3)
    Pronunciations([(word, "Zog")]).save(p.dir / "pronunciations.csv"); same("pronunciations")
    (p.dir / "pronunciations.csv").unlink(); same("pronunciations gone")
    p.data["look"] = "3d"; same("look")
    p.set_style({"back": {"as": "2d"}}, {}); same("style")
    p.data["look"] = "2d"; same("look back")
    p.data["title"] += "!"; same("book title")
    p.data["title"] = p.data["title"][:-1]; same("book title back")
    p.set_scenes(n, [dict(start=0, place="castle", time="night", weather="rain", people=0, seed=1)]); same("scenes by hand")
    p.film(n); same("filmed again")
    assert seen[-1] == ("ready", "ready") and ("old", "old") in seen and ("ready", "old") in seen
    p.path("video", n, "mp4").unlink(); same("video deleted")
    p.path("audio", n, "mp3").unlink(); same("audio deleted")
    assert seen[-1] == ("none", "none")


def test_the_library_page_shows_the_opening_as_it_is_now(project, fake):
    p = project
    p.data["planner"] = "words"
    assert p.front() == (None, None)
    p.narrate(2, fake)
    first = p.front()[1]
    assert first == p.front()[1] == {**p.styled(p.scenes(2)[:1])[0], "tone": p.tone}
    p.set_scenes(2, [dict(start=0, place="castle", time="night", weather="rain", people=0, seed=1)])
    assert p.front()[1]["place"] == "castle"
    p.data["tone"] = "grim"
    assert p.front()[1]["tone"] == "grim"
    p.data["look"] = "2d"
    assert p.front() == (None, None)
