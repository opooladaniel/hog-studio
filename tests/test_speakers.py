"""Who says each line, and characters with their own voices."""
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

from hogstudio import library, speakermodel, speakers, text
from hogstudio.server import create_app

PAGE = ["The lamp was out. “Is anyone there?” Mara asked. “Hello?” Nobody answered her.",
        "Tobias laughed. “Only me,” he said.",
        "An old woman called him a “gearhead” and went away.",
        "“Come here!” the old woman shouted.",
        "Nobody moved."]
BOOK = [PAGE, ["Mara said nothing. She sat down, and she sighed. Mara laughed. She looked at Tobias."] * 4, ["Tobias said nothing. He sat down, and he sighed. Tobias nodded. He was tired."] * 4]


def nearest(text_, talks, people):
    """Stands in for the model: whoever is mentioned closest to a line says it."""
    far = np.array([[min(abs(a - y), abs(x - b)) for x, y in people] for a, b in talks], float)
    return (far == far.min(1, keepdims=True)) * .9


def test_only_speech_counts_as_speech():
    assert [PAGE[t.para][t.start:t.end] for t in speakers.quotes(PAGE)] == ["“Is anyone there?”", "“Hello?”", "“Only me,”", "“Come here!”"]


def test_people_are_followed_through_their_names_and_he_or_she():
    cast = speakers.Cast.of(BOOK)
    assert cast.sex == {"Mara": "woman", "Tobias": "man"}
    talks = speakers.quotes(PAGE)
    who = [t.who for t in speakers.by_model(PAGE, talks, speakers.mentions(PAGE, cast, talks), nearest)]
    assert who[:3] == ["Mara", "Mara", "Tobias"] and who[3][2] == "woman"


def test_a_short_book_needs_only_one_clear_she():
    assert speakers.Cast.of([["“Hello,” said Mara. Mara called. Mara sat down. She waited."]]).sex == {"Mara": "woman"}


def test_a_long_chapter_is_read_in_pieces():
    paras = PAGE * 80
    talks = speakers.quotes(paras)
    sizes = []

    def score(t, q, m):
        sizes.append(len(t.split()))
        return nearest(t, q, m)
    speakers.by_model(paras, talks, speakers.mentions(paras, speakers.Cast.of(BOOK), talks), score)
    speech = ["He waited. " * 300, "“" + "And so it was. " * 100 + "”", "Mara asked for more."] * 3
    long = speakers.quotes(speech)
    speakers.by_model(speech, long, speakers.mentions(speech, speakers.Cast.of(BOOK), long), nearest)
    assert len(long) == 3 and all(t.sure for t in long)
    assert len(sizes) > 2 and max(sizes) <= speakers.WINDOW and all(t.who for t in talks)


def test_lines_are_cut_where_the_voice_changes_and_join_again_for_the_pictures():
    a = PAGE[0].index("“Is")
    got = text.lines("One", PAGE[:1], voices={0: [(a, a + 18, "x")]})
    assert [(x.text, x.voice) for x in got[1:]] == [("The lamp was out.", None), ("“Is anyone there?”", "x"), ("Mara asked. “Hello?” Nobody answered her.", None)]
    rows = [dict(start=i, end=i + 1, text=x.text, para=x.para, brk=False, **(dict(voice=x.voice) if x.voice else {})) for i, x in enumerate(got)]
    assert [x["text"] for x in library.together(rows)] == ["One.", PAGE[0]]
    assert text.lines("One", PAGE) == text.lines("One", PAGE, voices={})


@pytest.fixture
def acted(project, fake):
    fake.who.score = nearest
    project.data["chapters"] = [dict(title=f"Chapter {i}", paras=c, keep=True, removed=[]) for i, c in enumerate(BOOK, 1)]
    project.give_voices(True, {}, fake)
    project.give_voices(True, {"Mara": "kokoro:bm_george", "Tobias": "", "man": "", "woman": ""}, fake)
    return project


def test_characters_get_their_own_voices_and_mistakes_can_be_put_right(acted, fake):
    assert acted.status(1, fake)["audio"] == "none"
    acted.listen(1, fake.who)
    made = acted.narrate(1, fake)
    assert [x["text"] for x in made["lines"] if x.get("voice")] == ["“Is anyone there?”", "“Hello?”"]
    assert acted.status(1, fake)["audio"] == "ready"
    acted.set_talk(1, 2, "Mara")
    assert acted.status(1, fake)["audio"] == "old"
    said = len(fake.engines["kokoro"].said)
    assert "“Only me,”" in [x["text"] for x in acted.narrate(1, fake)["lines"] if x.get("voice")]
    assert len(fake.engines["kokoro"].said) - said == 3       # only the paragraph that changed
    acted.update_chapter(1, text="\n\n".join([*PAGE, "The end."]))
    assert acted.talk(1) is None
    acted.listen(1, fake.who)
    assert acted.talk(1)[2]["who"] == "Mara"                  # a correction outlives an edit


def test_without_it_nothing_changes(acted, fake):
    acted.give_voices(False, {}, fake)
    assert not any(x.get("voice") for x in acted.narrate(1, fake)["lines"]) and acted.talk(1) is None


def test_a_louder_voice_is_brought_to_the_narrators_level(acted, fake):
    say = fake.engines["kokoro"].say
    fake.engines["kokoro"].say = lambda t, v, s: (say(t, v, s)[0] * (1.8 if v == "bm_george" else 1), 24000)
    acted.listen(1, fake.who)
    rows = acted.narrate(1, fake)["lines"]
    pcm, rate = library.media.read_wav(acted.path("audio", 1, "wav"))
    level = [library.loudness([pcm[int(x["start"] * rate):int(x["end"] * rate)]]) for x in rows]
    assert max(level) < 1.1 * min(level)


def test_the_screens_requests(tmp_path, book, fake):
    app = create_app(tmp_path / "home")
    c = TestClient(app, base_url="http://127.0.0.1", headers={"x-hog-studio": "1"})
    book_id = app.state.lib.add(book).id
    assert c.get(f"/api/books/{book_id}").json()["speakers"]["on"] is False
    assert c.put(f"/api/books/{book_id}/speakers", json=dict(on=True)).status_code == 200
    got = c.get(f"/api/books/{book_id}").json()["speakers"]
    assert got["on"] and got["people"] and got["others"]["man"].startswith("kokoro:")
    assert c.put(f"/api/books/{book_id}/speakers", json=dict(on=True, voices={"man": "kokoro:nobody"})).status_code == 400
    assert c.get(f"/api/books/{book_id}/chapters/1/talk").json() == dict(found=False, talk=[])
    assert c.put(f"/api/books/{book_id}/chapters/1/talk", json=dict(line=0, who=None)).status_code == 400


def test_the_model_is_made_smaller_without_losing_much():
    w = np.random.default_rng(1).normal(size=(5, 70)).astype("<f4")
    q = np.frombuffer(speakermodel.pack(w, False), np.uint8).reshape(5, 3, 16)
    s = np.frombuffer(speakermodel.pack(w, True), "<f4").reshape(5, 3, 1)
    back = (np.stack((q & 15, q >> 4), -1).reshape(5, 3, 32).astype(np.float32) - 8) * s
    assert np.abs(back.reshape(5, -1)[:, :70] - w).max() < .35
    recipe = json.loads((speakermodel.HERE / "speakers.json").read_text())
    ends = [p["at"] + p["length"] for p in recipe["parts"]]
    assert ends[-1] <= recipe["size"] and all(a <= p["at"] for a, p in zip(ends, recipe["parts"][1:]))


def test_the_models_design_comes_with_the_app():
    graph = speakermodel.HERE / "speakers.onnx"               # holds no weights, so it is small
    assert 1_000_000 < graph.stat().st_size < 5_000_000
