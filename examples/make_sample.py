"""Builds lantern-road.epub, a tiny original story for testing. The story is CC0: use it for anything."""
import zipfile
from pathlib import Path

CH1 = """<h1>Chapter One: The Lantern Road</h1>
<p>Rain had followed Mara Quillon since noon. By nightfall it had caught her.</p>
<p>The forest road was two ruts and a rumour, and the pines leaned over it like old men sharing a secret. She lifted the lantern. The light went as far as the next tree and gave up.</p>
<p>“You could have stayed at the mill,” said the lantern.</p>
<p>“You could have stayed quiet,” said Mara.</p>
<p>It had been a good, ordinary lantern until Tuesday. Then her grandmother had died, and it had cleared its throat.</p>
<p>* * *</p>
<p>The village of Low Harrow sat in the valley with every window dark. No dogs barked. No smoke rose from the chimneys. In the middle of the market square stood a well, and around the well stood forty-one pairs of boots, neatly laced, with nobody in them.</p>
<p>“Ah…” said the lantern. “That is worse than I remember.”</p>
<p>Mara counted the boots twice. Dr. Aldous Venn had written of forty villagers. She set down her pack, and saw that the last pair was her size.</p>"""
CH2 = """<h1>Chapter Two: What the Sea Kept</h1>
<p>They reached the coast at dawn. The sea was flat and grey, and a ship lay on the beach on its side, as if it had tired of floating.</p>
<p>“Is anyone aboard?” Mara called. The waves answered. They usually did.</p>
<hr/>
<p>Inside the captain's cabin a candle was burning. It stood on a table beside a warm cup of tea and an open book. Mara read the last line on the page.</p>
<p>It said: <i>Mara read the last line on the page.</i></p>
<p>She closed the book very gently.</p>
<p>Author's note: thank you for reading! More chapters are on the way.</p>"""


def page(title, body):
    return ('<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml" '
            f'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>{title}</title></head><body>{body}</body></html>')


def build(path):
    # File names are deliberately out of order: readers must follow the spine, not the names.
    files = {"b-one.xhtml": page("One", CH1), "a-two.xhtml": page("Two", CH2),
             "copyright.xhtml": page("Copyright", "<h1>Copyright</h1><p>The Lantern Road. No rights reserved (CC0).</p>"),
             "nav.xhtml": page("Contents", '<nav epub:type="toc"><ol><li><a href="copyright.xhtml">Copyright</a></li>'
                               '<li><a href="b-one.xhtml">Chapter One: The Lantern Road</a></li>'
                               '<li><a href="a-two.xhtml">Chapter Two: What the Sea Kept</a></li></ol></nav>')}
    opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="i">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="i">lantern-road</dc:identifier>'
           '<dc:title>The Lantern Road</dc:title><dc:creator>Hog Studio</dc:creator><dc:language>en</dc:language></metadata><manifest>'
           + "".join(f'<item id="{n[:-6]}" href="{n}" media-type="application/xhtml+xml"{" properties=" + chr(34) + "nav" + chr(34) if n[:3] == "nav" else ""}/>' for n in files)
           + '</manifest><spine><itemref idref="copyright"/><itemref idref="b-one"/><itemref idref="a-two"/></spine></package>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OPS/book.opf", opf)
        for name, text in files.items():
            z.writestr("OPS/" + name, text)


if __name__ == "__main__":
    out = Path(__file__).with_name("lantern-road.epub")
    build(out)
    print("Wrote", out)
