"""Run: python3 -m unittest discover tests

Readers for texts that are built in another folder, with --root: The Open Group's HTML pages and PDF standards.
"""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build as tool  # noqa: E402
import pdfclauses  # noqa: E402
from common import Failure  # noqa: E402

PAGE = """<!DOCTYPE HTML><html><head><title>Lamp Conventions</title></head><body>
<div class="NAVHEADER"><a href="prev.html">Previous</a></div>
<center>Copyright</center>
<a name="top" id="top"></a>
<h2><a name="tag_1" id="tag_1"></a>1. Lamp Conventions</h2>
<h3><a name="tag_1_01" id="tag_1_01"></a>1.1 Lamp Guidelines</h3>
<p>The following guidelines apply.</p>
<dl compact>
<dd></dd>
<dt><b>Guideline&nbsp;1:</b></dt>
<dd>Lamps <tt>should</tt> glow.</dd>
</dl>
<a href="#top"><span>return to top of page</span></a>
<center>Copyright</center>
</body></html>
"""

LAID_OUT = """Cover
\f                                    2                         LAMP 1 (2026)
Contents
Foreword ........................................ 3
1         Scope ................................. 3
2         Light ................................. 3
2.1           Glow .............................. 4
\f                                    3                         LAMP 1 (2026)
Foreword
This standard is about lamps.

1         Scope
Lamps shall glow.

   NOTE 1: Bulbs too.

2         Light
\f                                    4                         LAMP 1 (2026)
      2.1           Glow
      Lamps glow.
      2.1.1         Bright glow
      Bright lamps glow more.

      Table 1: Glow

      Lamp      Glow
      red       yes
      2.1.2
      bulb
      the part that glows
"""

ANNEXED = """Contents
1         Scope ................................. 1
Annex A (normative) Lamp controls ............... 2
\f
1         Scope
Lamps shall glow.
                    Annex A
                   (normative)
                 Lamp controls
A.1 General
The controls of Table A.1 apply.
          Table A.1 — Lamp controls
5     Light controls
5.1   Glow of the                Control
      lamp
                                 The lamp shall glow when it is
                                 switched on.
5.2   Colour of the light and Control
      of its                     The light shall be warm.
      reflections
A.2 Use
Control
Lamps should be used.
"""


class Readers(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_an_open_group_page_keeps_its_text_between_top_and_the_link_back(self):
        folder = self.root / "sources" / "lamp"
        folder.mkdir(parents=True)
        (folder / "page.html").write_text(PAGE, encoding="utf-8")
        facts = {"kind": "opengroup", "title": "Lamp", "version": "1", "modified": "2026-01-01", "url": "https://example.org/lamp.html",
                 "file": "page.html", "prefix": "lamp", "remarks": "Lamps.", "sha256": {"page.html": hashlib.sha256(PAGE.encode()).hexdigest()}}
        (folder / "source.json").write_text(json.dumps(facts), encoding="utf-8")
        # Built from another folder, as a repository that uses these tools does.
        subprocess.run([sys.executable, str(ROOT / "tools" / "build.py"), "--root", str(self.root), "build"], check=True, capture_output=True)
        group = json.loads((self.root / "catalogs" / "lamp" / "catalog.json").read_text(encoding="utf-8"))["catalog"]["groups"][0]
        self.assertEqual((group["id"], group["props"][0]["value"]), ("lamp-tag_1", "1"))
        guidelines = group["controls"][0]
        self.assertEqual(guidelines["title"], "1.1 Lamp Guidelines")
        item = guidelines["parts"][0]["parts"][0]
        self.assertEqual((item["props"][0]["value"], item["prose"]), ("Guideline 1:", "Lamps should glow."))

    def test_a_pdf_standard_is_read_by_its_contents_and_the_numbers_that_come_next(self):
        lines = pdfclauses.lines_of(LAID_OUT, [r"^\s*\d+\s+LAMP 1 \(2026\)\s*$"])
        entries, after = pdfclauses.contents(lines, "Contents")
        self.assertEqual([e["number"] for e in entries], ["", "1", "2", "2.1"])
        found = pdfclauses.sections(lines[after:], entries)
        self.assertEqual([e["text"] for e, _ in found],
                         ["Foreword", "1         Scope", "2         Light", "2.1           Glow", "2.1.1 Bright glow", "2.1.2 bulb"])
        groups = pdfclauses.tree(found, "lamp")
        self.assertEqual([g["id"] for g in groups], ["lamp-foreword", "lamp-1", "lamp-2"])
        scope = groups[1]["parts"][0]["parts"]
        self.assertEqual([(p["name"], p["prose"]) for p in scope], [("paragraph", "Lamps shall glow."), ("note", "NOTE 1: Bulbs too.")])
        bright = groups[2]["controls"][0]["controls"][0]
        self.assertEqual(bright["title"], "2.1.1 Bright glow")
        self.assertEqual([p["name"] for p in bright["parts"][0]["parts"]], ["paragraph", "paragraph", "table"])
        self.assertEqual(pdfclauses.said(groups), pdfclauses.words("\n".join(lines[after:])))

    def test_a_heading_of_the_contents_that_is_not_in_the_text_stops_the_build(self):
        lines = pdfclauses.lines_of(LAID_OUT.replace("2         Light\n", "2         Darkness\n"), [r"LAMP 1 \(2026\)"])
        entries, after = pdfclauses.contents(lines, "Contents")
        with self.assertRaisesRegex(Failure, "not in the text"):
            pdfclauses.sections(lines[after:], entries)

    def test_the_letters_a_pdf_spaces_out_are_joined_by_the_gaps_between_its_words(self):
        def word(left, right, text):
            return f'<word xMin="{left}" yMin="0.0" xMax="{right}" yMax="10.0">{text}</word>'

        def line(top, *words):
            return f'<line xMin="0.0" yMin="{top}" xMax="99.0" yMax="{top + 10}">{"".join(words)}</line>'

        boxes = ('<page width="99" height="99"><flow><block>'
                 + line(0.0, word(0, 6, "T"), word(6.5, 17, "he"), word(20, 30, "lamp"), word(30.4, 34, "s"), word(37, 40, "glow"))
                 + line(20.0, word(0, 5, "2"), word(10, 11, "."), word(16, 20, "1"), word(25, 30, "Gl"), word(30.5, 35, "o"))
                 + line(21.0, word(35.5, 40, "w"))
                 + line(40.0, word(0, 10, "lamp")) + line(39.0, word(10.5, 20, ", noun"))
                 + '</block></flow></page>')
        text = "T he lamp s glow\n2  .  1  Gl o\n           w\n         , noun\nlamp\n"
        self.assertEqual(pdfclauses.joined(text, boxes, 0.1), "The lamps glow\n2  .  1  Glow\nlamp, noun\n")
        # The heading is found by its letters, whatever the spaces.
        found = pdfclauses.sections(["2  .  1  Glow", "Lamps glow."], [{"number": "2.1", "text": "2.1 Glow"}], letters=True)
        self.assertEqual([(entry["text"], body) for entry, body in found], [("2.1 Glow", ["Lamps glow."])])


    def test_an_annex_has_its_numbered_clauses_and_a_table_whose_rows_are_clauses(self):
        lines = pdfclauses.lines_of(ANNEXED, [])
        entries, after = pdfclauses.contents(lines, "Contents")
        moved: dict = {}
        found = pdfclauses.sections(lines[after:], entries, tables=[r"Table A\.1 — "], moved=moved)
        self.assertEqual([(e["number"], e.get("label"), e["text"]) for e, _ in found], [
            ("1", None, "1         Scope"),
            ("Annex A", None, "Annex A (normative) Lamp controls"),
            ("A.1", None, "A.1 General"),
            ("A.5", "5", "5 Light controls"),
            ("A.5.1", "5.1", "5.1 Glow of the lamp"),
            ("A.5.2", "5.2", "5.2 Colour of the light and of its reflections"),
            ("A.2", None, "A.2 Use"),
        ])
        # The columns of a row are read apart: the title, then the text.
        self.assertEqual([line.strip() for line in found[5][1]], ["Control", "The light shall be warm."])
        groups = pdfclauses.tree(found, "lamp", subheads=["Control"])
        annex = groups[1]
        self.assertEqual(annex["id"], "lamp-annex-a")
        self.assertEqual([c["id"] for c in annex["controls"]], ["lamp-A.1", "lamp-A.5", "lamp-A.2"])
        light = annex["controls"][1]
        self.assertEqual([(c["id"], c["props"][0]["value"]) for c in light["controls"]], [("lamp-A.5.1", "5.1"), ("lamp-A.5.2", "5.2")])
        glow = light["controls"][0]
        self.assertEqual([p["prose"] for p in glow["parts"][0]["parts"]], ["Control", "The lamp shall glow when it is switched on."])
        use = annex["controls"][2]
        self.assertEqual([p["prose"] for p in use["parts"][0]["parts"]], ["Control", "Lamps should be used."])
        read = pdfclauses.reading(lines[after:], moved)
        self.assertEqual(pdfclauses.said(groups), pdfclauses.words("\n".join(read)))
        self.assertEqual(sorted(pdfclauses.words("\n".join(read))), sorted(pdfclauses.words("\n".join(lines[after:]))))


if __name__ == "__main__":
    unittest.main()
