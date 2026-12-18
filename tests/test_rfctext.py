"""Run: python3 -m unittest discover tests"""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build as tool  # noqa: E402
from common import Failure  # noqa: E402

TXT = """Internet Engineering Task Force (IETF)                          E. Lamp
Request for Comments: 8594                                      May 2019

Table of Contents

   1.  Lamps . . . . . . . . . . . . . . . . . . . . . . . . . . . .   2

1.  Lamps

   Lamps MUST be tested before they are sold, and the test is written
   down.

   Colour:  white or
      yellow.



Lamp                          Informational                     [Page 1]
\f
RFC 8594                      Lamps                             May 2019


   so that a test can be

   repeated.

1.1.  Testing

   A test takes a minute.

2.  References

   [LIGHT]  Light.
"""


class Repository(unittest.TestCase):
    """The tool on a small RFC with only a plain text, in a temporary folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sources = self.root / "sources/rfc8594"
        self.sources.mkdir(parents=True)
        self.save(TXT)

    def save(self, txt, *, register=True):
        (self.sources / "rfc8594.txt").write_text(txt, encoding="utf-8")
        if register:
            facts = {
                "kind": "rfc-text", "rfc": 8594, "title": "Lamps", "modified": "2019-05-01T00:00:00Z",
                "canonical": "https://example.org/rfc8594", "sections": 1, "first": "Lamps",
                "txt": {"file": "rfc8594.txt", "url": "", "sha256": hashlib.sha256(txt.encode()).hexdigest()},
            }
            (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def catalog(self):
        return json.loads((self.root / "catalogs/rfc8594/catalog.json").read_text(encoding="utf-8"))["catalog"]

    def controls(self):
        return {control["id"]: control for group in self.catalog()["groups"] for control in group["controls"]}

    def test_each_block_is_a_control_numbered_in_its_section(self):
        tool.run(self.root, "build", [])
        self.assertEqual([g["title"] for g in self.catalog()["groups"]], ["1. Lamps", "1.1. Testing"])
        controls = self.controls()
        self.assertEqual(list(controls), ["rfc8594-1-1", "rfc8594-1-2", "rfc8594-1-3", "rfc8594-1.1-1"])
        first = controls["rfc8594-1-1"]
        self.assertEqual(first["props"], [{"name": "label", "value": "Section 1, paragraph 1"}])
        self.assertEqual(first["links"][0]["href"], "https://www.rfc-editor.org/rfc/rfc8594#section-1")
        self.assertEqual(first["parts"][0]["prose"], "Lamps MUST be tested before they are sold, and the test is written down.")

    def test_a_paragraph_cut_by_a_page_break_is_joined_again(self):
        tool.run(self.root, "build", [])
        self.assertEqual(self.controls()["rfc8594-1-2"]["parts"][0]["prose"], "Colour: white or yellow. so that a test can be")
        self.assertEqual(self.controls()["rfc8594-1-3"]["parts"][0]["prose"], "repeated.")

    def test_a_heading_that_wraps_is_one_title(self):
        self.save(TXT.replace("1.1.  Testing\n", "1.1.  Testing the Lamps Before They\n      Are Sold\n"))
        tool.run(self.root, "build", [])
        self.assertEqual(self.catalog()["groups"][1]["title"], "1.1. Testing the Lamps Before They Are Sold")

    def test_a_figure_may_start_at_the_margin(self):
        self.save(TXT.replace("   A test takes a minute.\n", "   A test takes a minute.\n\nOn  ^ Lamp\n    v Test\n"))
        tool.run(self.root, "build", [])
        self.assertEqual(self.controls()["rfc8594-1.1-2"]["parts"][0]["prose"], "On ^ Lamp v Test")

    def test_text_at_the_margin_stops_the_build(self):
        self.save(TXT.replace("   A test takes a minute.\n", "A test takes a minute.\n"))
        with self.assertRaisesRegex(Failure, "neither a heading nor indented"):
            tool.run(self.root, "build", [])

    def test_a_source_changed_alone_stops_the_build(self):
        self.save(TXT.replace("white", "red"), register=False)
        with self.assertRaisesRegex(Failure, "SHA-256"):
            tool.run(self.root, "build", [])

    def test_a_missing_section_stops_the_build(self):
        facts = json.loads((self.sources / "source.json").read_text(encoding="utf-8"))
        facts["sections"] = 2
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")
        with self.assertRaisesRegex(Failure, "body|sections"):
            tool.run(self.root, "build", [])


if __name__ == "__main__":
    unittest.main()
