"""Run: python3 -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import pdfclauses  # noqa: E402

# The layout text of a made-up standard, without its page frame: numbers with a dot after them, a contents whose leader
# pdftotext could not read, clauses and annex clauses that the contents leave out, and a table with list marks in it.
LINES = """Contents

1. Lamps����� 5
   1.1 Colour���� 5
Annex A (informative) Bulbs��� 7

1. Lamps
1.1 Colour
1.1.1 White
A lamp shall be white.

1.1.2 Yellow
A lamp may be yellow.

Table 1—Tests
Test                          Input        Output
a) Switch the lamp on.        Lamp         Light
b) Switch it off.
NOTE—A lamp is tested twice.

a) Write the test down.
Annex A (informative) Bulbs
A.1 Glass
Bulbs are of glass.
""".split("\n")


class PdfClausesTest(unittest.TestCase):
    def read(self):
        entries, after = pdfclauses.contents(LINES, "Contents")
        return entries, pdfclauses.sections(LINES[after:], entries)

    def test_contents_with_unreadable_leaders_and_numbers_with_a_dot(self):
        entries, _ = self.read()
        self.assertEqual([(e["number"], e["text"]) for e in entries],
                         [("1", "1. Lamps"), ("1.1", "1.1 Colour"), ("Annex A", "Annex A (informative) Bulbs")])

    def test_clauses_left_out_of_the_contents(self):
        _, found = self.read()
        self.assertEqual([entry["number"] for entry, _ in found], ["1", "1.1", "1.1.1", "1.1.2", "Annex A", "A.1"])
        groups = pdfclauses.tree(found, "lamp")
        self.assertEqual([c["id"] for c in groups[0]["controls"][0]["controls"]], ["lamp-1.1.1", "lamp-1.1.2"])
        self.assertEqual([c["id"] for c in groups[1]["controls"]], ["lamp-A.1"])

    def test_a_table_is_kept_whole_with_its_list_marks(self):
        _, found = self.read()
        parts = pdfclauses.blocks(dict((e["number"], body) for e, body in found)["1.1.2"], "p")
        self.assertEqual([part["name"] for part in parts], ["paragraph", "table", "item"])
        self.assertIn("a) Switch the lamp on.        Lamp         Light\nb) Switch it off.\nNOTE", parts[1]["prose"])
        groups = pdfclauses.tree(found, "lamp")
        self.assertEqual(pdfclauses.said(groups), pdfclauses.words("\n".join(LINES[LINES.index("1. Lamps", 5):])))


if __name__ == "__main__":
    unittest.main()
