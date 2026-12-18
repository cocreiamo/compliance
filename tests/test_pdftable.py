"""Run: python3 -m unittest discover tests

Tables of a PDF whose rows are entries, and the PDF layouts of white papers: contents with no title, a list of tables
after them, front matter before the text, appendices and headings with a dot after their number.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import pdfclauses  # noqa: E402
import pdftable  # noqa: E402
from common import Failure  # noqa: E402


def page(*rows):
    """A page of words, from rows of (y, [(x, text), ...]): each row one line, each word 5 points wide per letter."""
    return [[{"text": text, "x": x, "right": x + 5 * len(text), "y": y, "bottom": y + 10} for x, text in row]
            for y, row in rows]


def tokens(x, text):
    out, at = [], x
    for word in text.split():
        out.append((at, word))
        at += 5 * len(word) + 3
    return out


# A made-up profile of lamps over two pages: a heading row, practices whose text runs beside their tasks, tasks with a
# priority and a mark, a task that goes on at the top of the next page, the header repeated, and the page frame.
PAGES = [
    page((20, tokens(40, "LAMP 1")),
         (50, tokens(150, "Table 1. Lamps")),
         (70, tokens(40, "Practice") + tokens(200, "Task") + tokens(400, "Priority")),
         (90, tokens(40, "Light Things (LT)")),
         (110, tokens(40, "Glow Well (LT.1): Lamps") + tokens(200, "LT.1.1: Glow.") + tokens(400, "High")),
         (122, tokens(40, "glow.")),
         (140, tokens(200, "LT.1.2: Glow") + [(380, "A")] + tokens(400, "Low")),
         (152, tokens(200, "brightly.")),
         (500, [(300, "8")])),
    page((20, tokens(40, "LAMP 1")),
         (70, tokens(40, "Practice") + tokens(200, "Task") + tokens(400, "Priority")),
         (90, tokens(200, "Again.")),
         (110, tokens(40, "Dim (LT.2): Rest.") + tokens(200, "LT.2.1: Dim.") + tokens(400, "Medium")),
         (500, [(300, "9")])),
]

SPEC = {
    "caption": "Table 1. Lamps",
    "until": "References",
    "columns": ["Practice", "Task", "Priority"],
    "header": ["Practice", "Task", "Priority"],
    "marker": "[AI]",
    "levels": [
        {"column": "Practice", "single": True, "start": "(.+) \\(([A-Z]{2})\\)", "id-group": 2, "group": True, "class": "group"},
        {"column": "Practice", "id": "\\(([A-Z]{2}\\.\\d+)\\)", "class": "practice", "parent": ["^([A-Z]{2})\\.\\d+$", "\\1"]},
        {"column": "Task", "start": "^([A-Z]{2}\\.\\d+\\.\\d+):", "class": "task", "parent": ["^([A-Z]{2}\\.\\d+)\\.\\d+$", "\\1"]},
    ],
    "fields": [{"column": "Priority", "name": "priority", "as": "prop"}],
}

# The same table as pdftotext -layout gives it, frame left out: the words in another order, the header twice.
LAID_OUT = """Table 1. Lamps
Practice   Task   Priority
Light Things (LT)
Glow Well (LT.1): Lamps   LT.1.1: Glow.   High
glow.   LT.1.2: Glow   A   Low
brightly.
Practice   Task   Priority
Again.
Dim (LT.2): Rest.   LT.2.1: Dim.   Medium""".split("\n")


class PdfTableTest(unittest.TestCase):
    def test_rows_become_groups_and_nested_controls(self):
        head, groups, controls = pdftable.table(PAGES, SPEC, LAID_OUT, "lamp")
        self.assertEqual([part["prose"] for part in head], ["Table 1. Lamps", "Practice | Task | Priority"])
        self.assertEqual(controls, [])
        [group] = groups
        self.assertEqual((group["id"], group["title"]), ("lamp-LT", "Light Things (LT)"))
        glow, dim = group["controls"]
        self.assertEqual((glow["title"], glow["parts"][0]["prose"]), ("Glow Well (LT.1)", "Lamps glow."))
        first, second = glow["controls"]
        self.assertEqual((first["id"], first["parts"][0]["prose"]), ("lamp-LT.1.1", "Glow."))
        self.assertEqual(second["parts"][0]["prose"], "Glow brightly. Again.")  # it goes on over the page
        props = {prop["name"]: prop["value"] for prop in second["props"]}
        self.assertEqual((props["marker"], props["priority"]), ("A", "Low"))
        self.assertEqual([c["id"] for c in dim["controls"]], ["lamp-LT.2.1"])

    def test_a_lost_word_stops_the_build(self):
        with self.assertRaisesRegex(Failure, "lost"):
            pdftable.table(PAGES, SPEC, LAID_OUT + ["Bulbs"], "lamp")

    def test_an_entry_that_does_not_name_itself_stops_the_build(self):
        pages = [list(PAGES[0]), PAGES[1]]
        pages[0] = [[dict(w, text="(LT.9):") if w["text"] == "(LT.1):" else w for w in line] for line in pages[0]]
        with self.assertRaisesRegex(Failure, "does not name itself"):
            pdftable.table(pages, SPEC, LAID_OUT, "lamp")

    def test_the_region_runs_from_the_caption_to_until(self):
        lines = ["Some text.", "Table 1. Lamps", "Practice   Task", "References", "[1] A book."]
        self.assertEqual(pdftable.region(lines, SPEC, 0), (1, 3))


# A white paper: contents with no title, whose first entry opens them, levels it leaves out, a list of tables after it,
# acknowledgments before the text, headings with a dot after their number, and appendices.
PAPER = """Abstract
Lamps glow.
Executive Summary.............................1
1. Lamps......................................2
   1.1.1. White...............................2
Appendix A. Bulbs.............................3
List of Tables
Table 1: Lamps................................2
Acknowledgments
We thank the lamps.
Executive Summary
Lamps are good.
1. Lamps
1.1. Colour
1.1.1. White
A lamp shall be white.
1.2. Size
Lamps are small.
Appendix A. Bulbs
Bulbs are of glass.
""".split("\n")


class WhitePaperTest(unittest.TestCase):
    def test_contents_with_no_title_and_front_matter_before_the_text(self):
        entries, after = pdfclauses.contents(PAPER, r"Executive Summary\.+1", "List of Tables")
        self.assertEqual([(e["number"], e["text"]) for e in entries],
                         [("", "Executive Summary"), ("1", "1. Lamps"), ("1.1.1", "1.1.1. White"), ("Appendix A", "Appendix A. Bulbs")])
        start = pdfclauses.start_of_body(PAPER, after, "Executive Summary")
        self.assertEqual(PAPER[start + 1], "Lamps are good.")
        found = pdfclauses.sections(PAPER[start:], entries)
        self.assertEqual([e["number"] for e, _ in found], ["", "1", "1.1", "1.1.1", "1.2", "Appendix A"])
        self.assertEqual(found[2][0]["text"], "1.1. Colour")
        groups = pdfclauses.tree(found, "lamp")
        self.assertEqual([g["id"] for g in groups], ["lamp-executive-summary", "lamp-1", "lamp-appendix-a"])
        self.assertEqual([c["id"] for c in groups[1]["controls"]], ["lamp-1.1", "lamp-1.2"])
        self.assertEqual(pdfclauses.said(groups), pdfclauses.words("\n".join(PAPER[start:])))

    def test_a_body_that_is_not_there_stops_the_build(self):
        with self.assertRaisesRegex(Failure, "no line after the contents"):
            pdfclauses.start_of_body(PAPER, 9, "Foreword")


if __name__ == "__main__":
    unittest.main()
