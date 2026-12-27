import re
import zipfile

import pytest

from hogstudio.epub import SCENE, BookError, clean_paras, page_events, read_book, read_text
from hogstudio.text import Pronunciations, lines, sentences, split_long, spoken


def test_reads_chapters_in_book_order_and_skips_front_matter(book):
    b = read_book(book)
    assert (b.title, b.author) == ("The Lantern Road", "Hog Studio")
    assert [c.title for c in b.chapters] == ["Copyright", "Chapter One: The Lantern Road", "Chapter Two: What the Sea Kept"]
    assert [c.keep for c in b.chapters] == [False, True, True]
    assert SCENE in b.chapters[1].paras
    assert b.chapters[1].paras[0].startswith("Rain had followed")            # the heading is not repeated
    assert b.chapters[2].removed and "Author's note" not in " ".join(b.chapters[2].paras)
    assert "It said: Mara read the last line on the page." in b.chapters[2].paras


def epub(path, pages, toc, extra=()):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="c.opf"/></rootfiles></container>')
        items = "".join(f'<item id="i{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in enumerate(pages))
        z.writestr("c.opf", f'<package><metadata/><manifest>{items}<item id="ncx" href="t.ncx" media-type="application/x-dtbncx+xml"/></manifest>'
                   f'<spine toc="ncx">{"".join(f"<itemref idref={chr(34)}i{i}{chr(34)}/>" for i in range(len(pages)))}</spine></package>')
        z.writestr("t.ncx", "<ncx><navMap>" + "".join(f'<navPoint><navLabel><text>{t}</text></navLabel><content src="{s}"/></navPoint>' for t, s in toc) + "</navMap></ncx>")
        for n, body in pages.items():
            z.writestr(n, f"<html><body>{body}</body></html>")
        for n, body in extra:
            z.writestr(n, body)


def test_several_chapters_in_one_page_and_one_chapter_over_two_pages(tmp_path):
    p = tmp_path / "x.epub"
    long = "<p>" + "Words go here. " * 40 + "</p>"
    epub(p, {"1.html": f'<h2 id="a">One</h2>{long}<h2 id="b">Two</h2>{long}', "2.html": "<p>Still chapter two.</p>"},
         [("Chapter One", "1.html#a"), ("Chapter Two", "1.html#b")])
    b = read_book(p)
    assert [c.title for c in b.chapters] == ["Chapter One", "Chapter Two"]
    assert b.chapters[1].paras[-1] == "Still chapter two."


def test_locked_and_broken_books_give_clear_errors(tmp_path):
    p = tmp_path / "x.epub"
    epub(p, {"1.html": "<p>a</p>"}, [], [("META-INF/encryption.xml", '<e><EncryptionMethod Algorithm="http://www.w3.org/2001/04/xmlenc#aes128-cbc"/></e>')])
    with pytest.raises(BookError, match="DRM"):
        read_book(p)
    p.write_bytes(b"not a zip")
    with pytest.raises(BookError, match="not a valid EPUB"):
        read_book(p)


def test_page_text_ignores_footnotes_and_survives_bad_html():
    got = page_events('<p>One<a epub:type="noteref" href="#n">1</a> two &amp; “three”<br/>four<p>five<aside epub:type="footnote"><p>no</p></aside><script>no</script>'.encode())
    assert [t for k, t in got if k == "text"] == ["One two & “three” four", "five"]


def test_scene_marks_and_notes():
    kept, gone = clean_paras(["***", "A.", "◇ ◇ ◇", "* * *", "B?", "“…”", "A/N: hello", "Read advance chapters on Patreon", "She read the note.", "---"])
    assert kept == ["A.", SCENE, "B?", "“…”", "She read the note."] and len(gone) == 2


def test_closing_notes_go_with_their_text():
    story = [f"Paragraph {i}." for i in range(10)]
    kept, gone = clean_paras(story + ["Author's Note:", "Sorry I am late.", "Latest Chapter In Patreon: Chapter 9", "https://example.com/x"])
    assert kept == story and len(gone) == 4
    kept, gone = clean_paras(["Author's Note:", "It rained."] + story)
    assert kept == ["It rained."] + story


def test_plain_text(tmp_path):
    p = tmp_path / "t.txt"
    p.write_text("Chapter 1: Rain\n\nIt rained.\n\nIt stopped.\n\nChapter 2\n\nChapter 2 was dry, he said.\n", encoding="utf-8")
    b = read_text(p)
    assert [(c.title, len(c.paras)) for c in b.chapters] == [("Chapter 1: Rain", 2), ("Chapter 2", 1)]


@pytest.mark.parametrize("text,want", [
    ("“Run.” He turned. She left.", ["“Run.”", "He turned.", "She left."]),
    ('"Run." He turned.', ['"Run."', "He turned."]),
    ("Wait… He turned.", ["Wait…", "He turned."]),
    ("Dr. Vale met J. Smith at 5.30 p.m. today.", ["Dr. Vale met J. Smith at 5.30 p.m. today."]),
    ("“Run!” he said. So did I. We ran.", ["“Run!” he said.", "So did I.", "We ran."]),
])
def test_sentences_keep_quotes_and_abbreviations(text, want):
    assert sentences(text) == want


def test_lines_lose_no_words():
    para = "“Stay,” she said… and he did. " * 30 + "word " * 200 + "x" * 700
    got = lines("Title", [para, SCENE, "End."])
    assert max(len(x.text) for x in got) <= 240
    letters = lambda s: re.sub(r"\s", "", s)
    assert letters("".join(x.text for x in got[1:])) == letters(para + "End.")
    assert got[-2].pause == 1.4


def test_pronunciations_change_speech_only_for_whole_words(tmp_path):
    p = Pronunciations([("Khârn", "Karn"), ("Primarch", "Prymark"), ("Primarchs", "Prymarks")])
    assert spoken("Khârn's primarchs—all [three]", p) == "Karn's Prymarks, all three"
    assert spoken("Subprimarch", p) == "Subprimarch"
    p.save(tmp_path / "p.csv")
    assert Pronunciations.load(tmp_path / "p.csv").rules == p.rules


def test_split_long_without_spaces():
    assert "".join(split_long("a" * 500, 100)) == "a" * 500


def test_counting_scene_words_matches_a_search_for_each_one():
    """One pass over the words must give what the slow way gives, or every finished video would show as out of date."""
    import random
    from hogstudio import scenes
    r = random.Random(5)
    known = [w for t in (scenes._WORDS, scenes._TIME, scenes._WEATHER) for v in t.values() for w in v.split()]
    odd = ["Forest's", "sea-side", "sea_side", "snow1", "\u017fea", "\u017fTORM", "dar\u212a", "m\u0131st", "M\u0130ST", "caf\u00e9", "\u201cRain\u201d", "\u2026", "ship\u2019s", "\u6d77sea", "sea\u0301", "pa\u00df"]
    slow = lambda rx, text: {k: len(x.findall(text)) for k, x in rx.items()}
    for _ in range(300):
        words = [r.choice([str.lower, str.upper, str.title])(r.choice(known)) if r.random() < .6 else r.choice(odd) for _ in range(40)]
        text = "".join(w + r.choice([" ", ", ", ".", "\n", "\u2014", "-", "'", "_", ""]) for w in words)
        for table in (scenes._PLACE, scenes._DAYTIME, scenes._SKY):
            assert scenes._count(table, text) == slow(table[0], text)
