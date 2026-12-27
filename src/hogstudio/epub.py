"""Read an EPUB into clean chapters, using only the standard library.

Chapters follow the book's reading order (the spine), never file names, and take
their titles from the table of contents. Paragraphs come out as plain text, with
SCENE marking a scene break.
"""
from __future__ import annotations

import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

SCENE = "<SCENE>"
MAX_FILE = 200 * 1024 * 1024
MAX_EXPANDED = 600 * 1024 * 1024
MAX_ENTRIES = 20_000
MAX_DOC = 40 * 1024 * 1024


class BookError(ValueError):
    """A problem with the book that the person can act on."""


@dataclass
class Chapter:
    title: str
    paras: list[str]
    keep: bool = True                                  # narrate it? front matter starts off
    removed: list[str] = field(default_factory=list)   # author notes taken out, for review

    @property
    def words(self) -> int:
        return sum(len(p.split()) for p in self.paras if p != SCENE)


@dataclass
class Book:
    title: str
    author: str
    language: str
    chapters: list[Chapter]

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- page text

BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "section",
          "article", "tr", "dt", "dd", "figcaption", "pre", "body", "header", "footer", "main", "ul", "ol", "table"}
SKIP = {"script", "style", "head", "nav", "svg", "math", "rt", "rp", "template"}
VOID = {"br", "hr", "img", "input", "meta", "link", "col", "area", "base", "wbr", "source", "embed", "param", "track"}
NOTE_TYPES = {"footnote", "footnotes", "endnote", "endnotes", "rearnote", "rearnotes", "noteref", "pagebreak"}


class _Page(HTMLParser):
    """Flattens one XHTML page to ('text', paragraph) / ('head', heading) / ('scene',) / ('anchor', id) events."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.events: list[tuple[str, str]] = []
        self.buf: list[str] = []
        self.stack: list[tuple[str, bool]] = []   # (tag, starts a skipped region)
        self.skipping = 0
        self.heading = ""

    def flush(self):
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        self.buf.clear()
        if text:
            self.events.append(("head" if self.heading else "text", text))

    def handle_starttag(self, tag, attrs, closed=False):
        a = {k: (v or "") for k, v in attrs}
        kinds = set((a.get("epub:type", "") + " " + a.get("role", "").replace("doc-", "")).split())
        skip = tag in SKIP or bool(kinds & NOTE_TYPES)
        if tag in BLOCKS and not self.skipping:
            self.flush()
        for key in ("id", "name"):
            if a.get(key) and not self.skipping:
                # An anchor inside a paragraph belongs to that paragraph, so it goes in front of it.
                self.events.append(("anchor", a[key]))
        if tag == "br" and not self.skipping:
            self.buf.append(" ")
        if tag == "hr" and not self.skipping:
            self.flush()
            self.events.append(("scene", ""))
        if tag in VOID or closed:
            return
        self.stack.append((tag, skip))
        self.skipping += skip
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and not self.skipping:
            self.heading = tag

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs, closed=True)

    def handle_endtag(self, tag):
        if tag in VOID or not any(t == tag for t, _ in self.stack):
            return
        if tag in BLOCKS and not self.skipping:
            self.flush()
        while self.stack:                                # tolerate unclosed inner tags
            t, skip = self.stack.pop()
            self.skipping -= skip
            if t == self.heading:
                self.heading = ""
            if t == tag:
                break

    def handle_data(self, data):
        if not self.skipping:
            self.buf.append(data)


def _decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    m = re.search(rb"""(?:encoding|charset)=["']?([\w-]+)""", raw[:600])
    for enc in ("utf-8-sig", m and m[1].decode("ascii"), "cp1252"):
        try:
            if enc:
                return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            pass
    return raw.decode("utf-8", "replace")


def page_events(raw: bytes) -> list[tuple[str, str]]:
    page = _Page()
    page.feed(_decode(raw))
    page.close()
    page.flush()
    return page.events


# ---------------------------------------------------------------- clean-up rules

_SCENE = re.compile(r"^(?:[\W_]\s*){1,12}$")
_NOTE = re.compile(
    r"^\W*(?:a/n\b|(?:author|translator|editor)(?:['’]?s?['’]?)?\s+(?:notes?|thoughts|comments?)\b|t/?l\s*(?:note|:)|tn\s*:|"
    r"(?:read|get|unlock)\b.{0,40}\b(?:advance|early|extra|bonus)\s+chapters?\b|"
    r"(?:support|join|follow|find)\s+(?:me|us)\s+(?:on|at)\b|.{0,60}\bpatreon\.com/|(?:\S+\s+){0,4}https?://\S+\W*$|"
    r"(?:the\s+)?(?:link\s+to\s+(?:the\s+)?)?latest\s+(?:posted\s+)?chapters?\s+(?:in|on|at)\s+patreon|"
    r"if\s+you\s+(?:want|would\s+like|wish)\s+to\s+(?:see|read|support)\b.{0,60}\b(?:chapters?\s+of\s+this|patreon|ahead)\b|(?:please\s+)?(?:rate|vote)\s+and\s+review\b)", re.I)
_NOTE_HEAD = re.compile(r"^\W*(?:a/n|t/?n|(?:author|translator|editor)(?:['’]?s?['’]?)?\s+(?:notes?|thoughts))\W*$", re.I)
_FRONT = re.compile(r"\b(?:cover|title\s*page|copyright|contents|dedication|acknowledge?ments?|about\s+the\s+(?:author|publisher)|"
                    r"also\s+by|praise\s+for|colophon|imprint|newsletter|glossary|bibliography|index|appendix|"
                    r"transcriber['’]?s?\s+note|project\s+gutenberg)\b", re.I)
_STORY = re.compile(r"\b(?:chapter|prologue|epilogue|interlude|part|book|volume|arc|episode|side\s+story)\b|^\W*(?:\d+|[ivxlc]+)\b", re.I)
_LEGAL = re.compile(r"all rights reserved|\bisbn\b|library of congress|printed in|no part of this (?:book|publication)|project gutenberg", re.I)


def is_scene_break(text: str) -> bool:
    return bool(_SCENE.match(text)) and not re.search(r"[!?…\"“”]", text) or text.strip().lower() in {"ooo", "oooo", "xxx"}


def looks_like_front_matter(title: str, paras: list[str]) -> bool:
    """Guess whether a listener would skip this. Short pages get judged on their words, long ones on their title only."""
    text = " ".join(p for p in paras if p != SCENE)
    if _STORY.search(title) and len(text) > 400:
        return False
    if _FRONT.search(title):
        return True
    return len(text) < 80 or (len(text) < 3000 and bool(_LEGAL.search(text)))


def clean_paras(paras: list[str], title: str = "") -> tuple[list[str], list[str]]:
    """Drop repeated titles and author notes, and collapse scene breaks. Returns (kept, removed notes)."""
    out: list[str] = []
    paras, removed = cut_closing_note(paras)
    norm = lambda s: re.sub(r"\W+", "", s).lower()
    for p in paras:
        if p == SCENE or is_scene_break(p):
            if out and out[-1] != SCENE:
                out.append(SCENE)
        elif _NOTE.match(p):
            removed.append(p)
        elif title and len([x for x in out if x != SCENE]) < 1 and norm(p) and norm(p) in norm(title):
            continue                                     # the heading again: it is already read as the title
        else:
            out.append(p)
    while out and out[-1] == SCENE:
        out.pop()
    return out, removed


def cut_closing_note(paras: list[str]) -> tuple[list[str], list[str]]:
    """A bare "Author's Note:" near the end takes the few short paragraphs after it along."""
    for i, p in enumerate(paras):
        if _NOTE_HEAD.match(p):
            rest = [x for x in paras[i:] if x != SCENE]
            if len(rest) <= 9 and i > len(paras) * .6 and sum(map(len, rest)) < 2500:
                return paras[:i], rest
    return paras, []


# ---------------------------------------------------------------- the package

def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


class _Zip:
    def __init__(self, path: Path):
        if path.stat().st_size > MAX_FILE:
            raise BookError("This file is larger than 200 MB, so it was not opened.")
        try:
            self.zip = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            raise BookError("This file is not a valid EPUB. It may be damaged or only renamed to .epub.") from None
        infos = self.zip.infolist()
        if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_EXPANDED:
            raise BookError("This EPUB unpacks to an unreasonable size, so it was not opened.")
        self.names = {i.filename: i for i in infos}
        self.lower = {n.lower(): n for n in self.names}

    def read(self, name: str) -> bytes:
        real = name if name in self.names else self.lower.get(name.lower())
        if real is None:
            raise KeyError(name)
        if self.names[real].file_size > MAX_DOC:
            raise BookError(f"A page inside this EPUB is too large to read: {name}")
        try:
            return self.zip.read(real)
        except (RuntimeError, NotImplementedError, zipfile.BadZipFile) as e:
            raise BookError(f"A page inside this EPUB can't be read: {name}") from e

    def xml(self, name: str) -> ET.Element:
        try:
            return ET.fromstring(self.read(name))
        except ET.ParseError as e:
            raise BookError(f"This EPUB has a damaged index file ({name}).") from e


def _check_drm(z: _Zip):
    try:
        root = z.xml("META-INF/encryption.xml")
    except KeyError:
        return
    for el in root.iter():
        if _name(el.tag) == "EncryptionMethod" and "font" not in el.get("Algorithm", "").lower() \
                and "obfuscation" not in el.get("Algorithm", "").lower():
            raise BookError("This EPUB is locked with DRM. Hog Studio only opens books without DRM.")


def _toc(z: _Zip, manifest: dict, spine_el, base: str) -> list[tuple[str, str, str]]:
    """Table of contents as (page, anchor, title), from the EPUB 3 nav page or the older NCX file."""
    def split(href, folder):
        path, _, frag = href.partition("#")
        return posixpath.normpath(posixpath.join(folder, unquote(path))), unquote(frag)

    entries: list[tuple[str, str, str]] = []
    nav = next((m for m in manifest.values() if "nav" in m["props"]), None)
    if nav:
        try:
            src = _decode(z.read(nav["path"]))
            folder = posixpath.dirname(nav["path"])
            part = re.search(r"<nav\b[^>]*epub:type\s*=\s*[\"'][^\"']*\btoc\b.*?</nav>", src, re.S | re.I)
            for m in re.finditer(r"<a\b[^>]*?href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", part[0] if part else "", re.S | re.I):
                title = " ".join(t for k, t in page_events(f"<p>{m[2]}</p>".encode()) if k in ("text", "head"))
                if title:
                    entries.append((*split(m[1], folder), title))
        except KeyError:
            pass
    if entries:
        return entries
    ncx = manifest.get(spine_el.get("toc", "")) or next((m for m in manifest.values() if "ncx" in m["type"]), None)
    if ncx:
        try:
            folder = posixpath.dirname(ncx["path"])
            for point in z.xml(ncx["path"]).iter():
                if _name(point.tag) != "navPoint":
                    continue
                title = src = ""
                for child in point:
                    if _name(child.tag) == "navLabel":
                        title = re.sub(r"\s+", " ", "".join(child.itertext())).strip()
                    elif _name(child.tag) == "content":
                        src = child.get("src", "")
                if title and src:
                    entries.append((*split(src, folder), title))
        except (KeyError, BookError):
            pass
    return entries


def read_epub(path: str | Path) -> Book:
    path = Path(path)
    if not path.is_file():
        raise BookError(f"File not found: {path}")
    z = _Zip(path)
    _check_drm(z)
    try:
        container = z.xml("META-INF/container.xml")
        opf_path = next(e.get("full-path") for e in container.iter() if _name(e.tag) == "rootfile")
        opf = z.xml(opf_path)
    except (KeyError, StopIteration, TypeError):
        raise BookError("This file has no EPUB contents list, so it can't be read as a book.") from None
    base = posixpath.dirname(opf_path)

    meta: dict[str, str] = {}
    manifest: dict[str, dict] = {}
    spine_el = None
    for el in opf.iter():
        n = _name(el.tag)
        if n in ("title", "creator", "language") and (el.text or "").strip():
            meta.setdefault(n, re.sub(r"\s+", " ", el.text).strip())
        elif n == "item" and el.get("id") and el.get("href"):
            manifest[el.get("id")] = dict(path=posixpath.normpath(posixpath.join(base, unquote(el.get("href")))),
                                          type=el.get("media-type", ""), props=el.get("properties", "").split())
        elif n == "spine":
            spine_el = el
    if spine_el is None:
        raise BookError("This EPUB has no reading order, so its chapters can't be found.")

    toc = _toc(z, manifest, spine_el, base)
    marks: dict[str, dict[str, str]] = {}
    for page, frag, title in toc:
        marks.setdefault(page, {}).setdefault(frag, title)

    raw: list[tuple[str, bool, list[str]]] = []          # title, title came from the contents list, paragraphs
    for ref in spine_el:
        item = manifest.get(ref.get("idref", ""))
        if _name(ref.tag) != "itemref" or not item or "nav" in item["props"]:
            continue
        if item["type"] and "html" not in item["type"] and "xml" not in item["type"]:
            continue
        try:
            events = page_events(z.read(item["path"]))
        except KeyError:
            continue                                     # listed but missing: read the rest of the book
        here = marks.get(item["path"], {})
        first_text = next((i for i, e in enumerate(events) if e[0] in ("text", "head")), len(events))
        anchors = {v: i for i, (k, v) in reversed(list(enumerate(events))) if k == "anchor"}
        # Several contents entries can point into one page. Entries that land before the first words are the page start.
        cuts = {anchors[f]: t for f, t in here.items() if f and anchors.get(f, -1) > first_text}
        start_title = here.get("") or next((t for f, t in here.items() if f and anchors.get(f, 0) <= first_text), "")
        current: list = [start_title, bool(start_title), []]
        parts = [current]
        for i, (kind, text) in enumerate(events):
            if i in cuts:
                current = [cuts[i], True, []]
                parts.append(current)
            if kind == "scene":
                current[2].append(SCENE)
            elif kind in ("text", "head"):
                if kind == "head" and not current[0] and not any(p != SCENE for p in current[2]):
                    current[0] = text
                else:
                    current[2].append(text)
        for title, listed, paras in parts:
            if not title and not paras:
                continue
            if not title and toc and raw:                # a page split off from the chapter before it
                raw[-1][2].extend(paras)
            else:
                raw.append((title, listed, paras))

    chapters = []
    for title, _listed, paras in raw:
        paras, removed = clean_paras(paras, title)
        if not paras:
            continue
        title = title or f"Section {len(chapters) + 1}"
        chapters.append(Chapter(title, paras, not looks_like_front_matter(title, paras), removed))
    if not any(c.words for c in chapters):
        raise BookError("No readable text was found. The book may be made of scanned pictures.")
    if not any(c.keep for c in chapters):
        for c in chapters:
            c.keep = True
    return Book(meta.get("title", path.stem), meta.get("creator", ""), meta.get("language", "en"), chapters)


def read_text(path: str | Path) -> Book:
    """Read a .txt file. Lines such as "Chapter 3: Rain" start chapters. With none, it is one chapter."""
    path = Path(path)
    if path.stat().st_size > MAX_DOC:
        raise BookError("This text file is larger than 40 MB, so it was not opened.")
    text = _decode(path.read_bytes()).replace("\r\n", "\n").replace("\r", "\n")
    head = re.compile(r"^\s*((?:chapter|prologue|epilogue|interlude|part)\b.{0,80})$", re.I)
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text)]
    if sum(1 for b in blocks if b) < 3:
        blocks = [b.strip() for b in text.split("\n")]
    raw: list[tuple[str, list[str]]] = [("", [])]
    for b in blocks:
        if not b:
            continue
        first, _, rest = b.partition("\n")
        if head.match(first) and not re.search(r"[.!?,][\"”]?$", first):
            raw.append((first.strip(), []))
            b = rest
        if b.strip():
            raw[-1][1].append(re.sub(r"\s+", " ", b).strip())
    chapters = []
    for title, paras in raw:
        paras, removed = clean_paras(paras, title)
        if paras:
            chapters.append(Chapter(title or path.stem, paras, True, removed))
    if not chapters:
        raise BookError("This text file is empty.")
    return Book(path.stem, "", "en", chapters)


def read_book(path: str | Path) -> Book:
    ext = Path(path).suffix.lower()
    if ext == ".epub":
        return read_epub(path)
    if ext == ".txt":
        return read_text(path)
    raise BookError("Only .epub and .txt files can be opened.")
