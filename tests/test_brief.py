"""The first readings of a book: what kind of story it is, and who is in it."""
import pytest

from hogstudio import brief, director, scenes

FANTASY = [["Sir Aldric drew his sword. He was a tall knight with a grey beard, and he wore black armour.", "“Stay back,” said Sir Aldric. The dragon turned its head."],
           ["Maren pulled her red cloak close. She had long black hair. Maren looked at the castle.", "“He is late,” said Maren. She waited. Then Maren walked on, and she sang."],
           ["Aldric sat by the fire of the tavern. He was tired. The knights raised their spears.", "Maren said nothing. Her sword lay on the table. The Gryphon looked at them. The Gryphon stood up.", "The Gryphon said goodbye. Then Aldric laughed, and he put down his shield."]]


def test_the_people_of_a_book_are_found_with_their_descriptions():
    names = brief.people(FANTASY)
    assert {"Sir Aldric", "Maren", "Gryphon"} == set(names)
    assert "black hair" in brief.said_of("Maren", FANTASY) and "grey beard" in brief.said_of("Sir Aldric", FANTASY)
    assert brief.gender("Maren", FANTASY) == "woman" and brief.gender("Sir Aldric", FANTASY) == "man"
    assert brief.beast("Gryphon", FANTASY) and not brief.beast("Wolf Larsen", [["Wolf Larsen laughed."]])


def test_a_storyteller_is_noticed():
    assert brief.teller([["I went down to the sea. My boots were wet and I was cold. " * 6]]) and not brief.teller(FANTASY)


def test_an_era_needs_its_objects_and_a_dark_book_needs_dark_words():
    odd = dict(genre="fantasy", era="future", tone="frightening", world="Castles")
    put_right = brief.honest(odd, FANTASY)
    assert put_right["era"] == "long ago" and put_right["tone"] == "serious"
    assert brief.honest(dict(era="long ago", tone="dark"), [["Blood and death. The knight and his sword."]]) == dict(era="long ago", tone="dark")


def test_what_the_book_contradicts_is_put_right():
    wrong = dict(outfit="cloak", colour="red", hair="grey")
    got = brief.settle({"Maren": dict(wrong, kind="man"), "Gryphon": dict(wrong, kind="woman"), "Sir Aldric": dict(wrong, kind="man")}, FANTASY, lambda n: "brown")
    assert got["Maren"]["kind"] == "woman" and got["Gryphon"]["kind"] == "creature"
    assert got["Sir Aldric"]["hair"] == "grey"                # the book says so


def test_places_fit_the_world_unless_the_lines_say_otherwise():
    long_ago = dict(era="long ago")
    assert brief.fits("city", long_ago, False) == "village" and brief.fits("city", long_ago, True) == "city"
    assert brief.fits("city", None, False) == brief.fits("city", dict(era="today"), False) == "city"
    assert set(brief._THEN) | set(brief._THEN.values()) <= set(scenes.PLACES)


def test_odd_books_do_not_break_the_first_reading():
    for texts in ([], [[]], [["One."]], [["漢字だけの本です。"] * 40], [["word " * 5000]]):
        assert isinstance(brief.pieces(texts), str) and brief.people(texts) == [] and not brief.teller(texts)
        brief.honest(dict(era="today", tone="dark"), texts)
    assert brief.check(dict(genre="cooking", era=7, world=None, tone="dark", more=1)) == dict(tone="dark")
    assert brief.line(None) == "" and "dark" in brief.line(dict(tone="dark")) and len(brief.pieces([["word " * 90000]] * 400).split()) < 2000


class Reader:
    """Stands in for the model."""
    def __init__(self, odd=False):
        self.odd, self.asked = odd, []

    def load(self, *a):
        pass

    def study(self, texts, title, *a):
        self.asked.append("study")
        if self.odd:
            raise director.OddAnswer("?")
        return dict(genre="horror", era="long ago", tone="dark", world="Stone and mud")

    def meet(self, texts, story, *a):
        self.asked.append("meet")
        if self.odd:
            raise director.OddAnswer("?")
        return {"Maren": dict(kind="woman", outfit="robe", colour="gold", hair="red")}

    def plan(self, items, known, progress, cancelled, title, story=None):
        self.story, self.known = story, dict(known)
        return [dict(where="road", place="forest", time="night", weather="clear", people=["Maren"], doing="walk", show=[], line=1)], {}


def test_a_book_is_studied_once_and_every_chapter_knows_it(project, fake):
    project.data.update(planner="good", tone="auto")
    ai = Reader()
    assert project.tone == "storybook" and not project.studied
    project.study(ai)
    project.study(ai)
    assert ai.asked == ["study", "meet"] and project.studied and project.tone == "grim"
    project.narrate(2, fake)
    project.direct(2, ai)
    assert ai.story["genre"] == "horror" and "Maren" in ai.known
    assert project.scenes_by(2)[1] == "ai" and project.scenes(2)[0]["cast"][0]["colour"] == "gold"
    project.set_story(dict(genre="comedy", era="today", tone="light", world="Shops"))
    assert project.tone == "storybook" and project.scenes_by(2)[1] == "words"      # planned again next time
    project.data["tone"] = "grim"
    assert project.tone == "grim"                             # a choice made by hand stays


def test_a_model_that_cannot_do_it_still_makes_the_film(project, fake):
    project.data["planner"] = "good"
    ai = Reader(odd=True)
    project.study(ai)
    project.narrate(2, fake)
    project.direct(2, ai)
    assert project.studied and project.story is None and project.scenes_by(2)[1] == "ai"


def test_looks_changed_before_are_kept(project):
    project.data.update(planner="good", cast={"Maren": dict(kind="woman", outfit="dress", colour="blue", hair="brown")})
    project.study(Reader())
    assert project.data["cast"]["Maren"]["colour"] == "blue"


@pytest.mark.parametrize("body, code", [({"genre": "comedy", "era": "x"}, 200), ({"world": "w" * 900}, 422)])
def test_the_brief_can_be_corrected_in_the_app(tmp_path, body, code):
    from fastapi.testclient import TestClient
    from hogstudio.server import create_app
    app = create_app(tmp_path)
    book = tmp_path / "b.txt"
    book.write_text("Chapter 1\n\nMaren walked home. " + "It rained. " * 40, encoding="utf-8")
    p = app.state.lib.add(book)
    with TestClient(app, base_url="http://127.0.0.1") as web:
        web.headers.update({"X-Hog-Studio": "1"})
        r = web.put(f"/api/books/{p.id}/brief", json=body)
        if r.status_code == 403:
            pytest.skip("needs the window's key")
        assert r.status_code == code
        if code == 200:
            assert web.get(f"/api/books/{p.id}").json()["brief"] == {"genre": "comedy"}
