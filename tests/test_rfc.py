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

XML = """<?xml version='1.0' encoding='utf-8'?>
<rfc number="9205" version="3">
<middle>
<section pn="section-1"><name>Lamps</name>
<t pn="section-1-1">Lamps <bcp14>MUST</bcp14> be tested; see <xref target="LIGHT" derivedContent="LIGHT"/>.</t>
<ul pn="section-1-2"><li><t pn="section-1-2.1">white,</t></li><li>yellow.</li></ul>
<section pn="section-1.1"><name>Testing</name>
<dl pn="section-1.1-1"><dt>Colour:</dt><dd>See <xref target="LIGHT" section="4.2" sectionFormat="comma" derivedContent="LIGHT"/> and <xref target="section-1" derivedContent="Section 1"/>.</dd></dl>
<t pn="section-1.1-2">Write to <eref target="mailto:lamps@example.org" brackets="angle"/> or read <xref target="LIGHT" section="3" sectionFormat="of" derivedContent="LIGHT"/>.</t>
</section>
</section>
</middle>
<back><references><reference anchor="LIGHT"/></references></back>
</rfc>
"""

TXT = """RFC 9205                Building Protocols with HTTP               June 2022

1.  Lamps

   Lamps MUST be tested; see [LIGHT].

   *  white,

   *  yellow.

1.1.  Testing

   Colour:  See [LIGHT], Section 4.2 and Section 1.

   Write to <mailto:lamps@example.org> or read Section 3 of [LIGHT].

2.  References
"""


class Repository(unittest.TestCase):
    """The tool on a small RFC in a temporary folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sources = self.root / "sources/rfc9205"
        self.sources.mkdir(parents=True)
        self.save(XML, TXT)

    def save(self, xml, txt, *, register=True):
        (self.sources / "rfc9205.xml").write_text(xml, encoding="utf-8")
        (self.sources / "rfc9205.txt").write_text(txt, encoding="utf-8")
        if register:
            facts = {
                "kind": "rfc", "rfc": 9205, "series": "BCP 56", "title": "Lamps", "modified": "2022-06-08T09:57:04Z",
                "canonical": "https://example.org/rfc9205", "sections": 1,
                "xml": {"file": "rfc9205.xml", "url": "", "sha256": hashlib.sha256(xml.encode()).hexdigest()},
                "txt": {"file": "rfc9205.txt", "url": "", "sha256": hashlib.sha256(txt.encode()).hexdigest()},
            }
            (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def catalog(self):
        return json.loads((self.root / "catalogs/rfc9205/catalog.json").read_text(encoding="utf-8"))["catalog"]

    def controls(self):
        return {control["id"]: control for group in self.catalog()["groups"] for control in group["controls"]}

    def test_each_paragraph_is_a_control_named_after_its_official_anchor(self):
        tool.run(self.root, "build", [])
        self.assertEqual([g["title"] for g in self.catalog()["groups"]], ["1. Lamps", "1.1. Testing"])
        controls = self.controls()
        self.assertEqual(list(controls), ["rfc9205-1-1", "rfc9205-1-2", "rfc9205-1.1-1", "rfc9205-1.1-2"])
        first = controls["rfc9205-1-1"]
        self.assertEqual(first["props"], [{"name": "label", "value": "Section 1, paragraph 1"}])
        self.assertEqual(first["links"][0]["href"], "https://www.rfc-editor.org/rfc/rfc9205#section-1-1")
        self.assertEqual(first["parts"][0]["prose"], "Lamps MUST be tested; see [LIGHT].")

    def test_list_items_are_parts(self):
        tool.run(self.root, "build", [])
        items = self.controls()["rfc9205-1-2"]["parts"][0]["parts"]
        self.assertEqual([item["prose"] for item in items], ["white,", "yellow."])
        term = self.controls()["rfc9205-1.1-1"]["parts"][0]["parts"][0]
        self.assertEqual(term["props"], [{"name": "label", "value": "Colour:"}])

    def test_references_are_written_as_in_the_plain_text(self):
        tool.run(self.root, "build", [])
        self.assertEqual(self.controls()["rfc9205-1.1-1"]["parts"][0]["parts"][0]["prose"],
                         "See [LIGHT], Section 4.2 and Section 1.")
        self.assertEqual(self.controls()["rfc9205-1.1-2"]["parts"][0]["prose"],
                         "Write to <mailto:lamps@example.org> or read Section 3 of [LIGHT].")

    def test_a_word_missing_from_the_plain_text_stops_the_build(self):
        self.save(XML, TXT.replace("Lamps MUST be tested", "Lamps MUST be checked"))
        with self.assertRaisesRegex(Failure, "official"):
            tool.run(self.root, "build", [])

    def test_a_source_changed_alone_stops_the_build(self):
        self.save(XML.replace("yellow", "red"), TXT, register=False)
        with self.assertRaisesRegex(Failure, "SHA-256"):
            tool.run(self.root, "build", [])

    def test_check_fails_when_the_catalog_was_edited(self):
        tool.run(self.root, "build", [])
        target = self.root / "catalogs/rfc9205/catalog.json"
        target.write_text(target.read_text(encoding="utf-8").replace("white", "black"), encoding="utf-8")
        with self.assertRaisesRegex(Failure, "run build"):
            tool.run(self.root, "check", [])

    def test_the_catalog_is_the_same_every_time(self):
        tool.run(self.root, "build", [])
        first = (self.root / "catalogs/rfc9205/catalog.json").read_bytes()
        tool.run(self.root, "build", [])
        self.assertEqual(first, (self.root / "catalogs/rfc9205/catalog.json").read_bytes())

    def test_numbers_figures_and_inner_references_are_written_as_in_the_plain_text(self):
        xml = XML.replace(
            '<ul pn="section-1-2"><li><t pn="section-1-2.1">white,</t></li><li>yellow.</li></ul>',
            '<ol pn="section-1-2" type="1" start="1"><li derivedCounter="1.">white,</li><li derivedCounter="2.">yellow.</li></ol>'
            '<figure pn="figure-1"><name>Two lamps</name><artwork pn="section-1-3.1">o  o</artwork></figure>'
            '<t pn="section-1-4">See <xref target="section-1.1" derivedContent="Section 1.1">Testing</xref>,'
            ' <xref target="LIGHT" format="none" derivedContent="">the light</xref> and'
            ' <xref target="LIGHT" section="B.1" sectionFormat="of" derivedContent="LIGHT"/>.</t>',
        )
        txt = TXT.replace(
            "   *  white,\n\n   *  yellow.\n",
            "   1.  white,\n\n   2.  yellow.\n\n      o  o\n\n                       Figure 1: Two lamps\n\n"
            "   See Testing (Section 1.1), the light and Appendix B.1 of\n   [LIGHT].\n",
        )
        self.save(xml, txt)
        tool.run(self.root, "build", [])
        controls = self.controls()
        self.assertEqual([item["props"][0]["value"] for item in controls["rfc9205-1-2"]["parts"][0]["parts"]], ["1.", "2."])
        self.assertEqual(controls["rfc9205-figure-1"]["props"][0]["value"], "Figure 1: Two lamps")
        self.assertEqual(controls["rfc9205-figure-1"]["parts"][0]["prose"], "```\no  o\n```")
        self.assertEqual(controls["rfc9205-1-4"]["parts"][0]["prose"],
                         "See Testing (Section 1.1), the light and Appendix B.1 of [LIGHT].")

    def test_artsets_bare_quotations_and_emphasis_are_read_as_the_plain_text_shows_them(self):
        xml = XML.replace(
            '<ul pn="section-1-2"><li><t pn="section-1-2.1">white,</t></li><li>yellow.</li></ul>',
            '<figure pn="figure-1"><name>Two lamps</name><artset><artwork type="svg"><svg/></artwork>'
            '<artwork type="ascii-art">o  o</artwork></artset></figure>'
            '<blockquote pn="section-1-3">keep the <em>lamp_light</em> on</blockquote>',
        )
        txt = TXT.replace(
            "   *  white,\n\n   *  yellow.\n",
            "      o  o\n\n                       Figure 1: Two lamps\n\n      keep the _lamp_light_ on\n",
        )
        self.save(xml, txt)
        tool.run(self.root, "build", [])
        controls = self.controls()
        self.assertEqual(controls["rfc9205-figure-1"]["parts"][0]["prose"], "```\no  o\n```")
        self.assertEqual(controls["rfc9205-1-3"]["parts"][0]["parts"][0]["prose"], "keep the lamp_light on")

    def test_powers_links_named_tables_and_lists_in_quotations_are_written_as_in_the_plain_text(self):
        xml = XML.replace(
            '<ul pn="section-1-2"><li><t pn="section-1-2.1">white,</t></li><li>yellow.</li></ul>',
            '<t pn="section-1-2">Up to 2<sup>31</sup> lamps; see <eref target="https://example.org/" brackets="none">the shop</eref>'
            ' and Section <xref target="LIGHT" section="5" sectionFormat="bare" derivedContent="LIGHT">"colours"</xref> of'
            ' <xref target="LIGHT" derivedContent="LIGHT"/>.</t>'
            '<table pn="table-1"><name>Two Lamps</name><thead><tr><th>Name</th></tr></thead><tbody><tr><td>Red</td></tr></tbody></table>'
            '<blockquote pn="section-1-4"><t pn="section-1-4.1">Rules:</t><ol pn="section-1-4.2" type="A">'
            '<li derivedCounter="A.">dim</li></ol></blockquote>',
        )
        txt = TXT.replace(
            "   *  white,\n\n   *  yellow.\n",
            "   Up to 2^31 lamps; see the shop (https://example.org/) and Section 5\n   (\"colours\") of [LIGHT].\n\n"
            "                              +======+\n                              | Name |\n"
            "                              +======+\n                              | Red  |\n"
            "                              +------+\n\n                         Table 1: Two\n                         Lamps\n\n"
            "      Rules:\n\n      A.  dim\n",
        )
        self.save(xml, txt)
        tool.run(self.root, "build", [])
        controls = self.controls()
        self.assertEqual(controls["rfc9205-1-2"]["parts"][0]["prose"],
                         'Up to 2^31 lamps; see the shop (https://example.org/) and Section 5 ("colours") of [LIGHT].')
        self.assertEqual(controls["rfc9205-table-1"]["props"][0]["value"], "Table 1: Two Lamps")
        quoted = controls["rfc9205-1-4"]["parts"][0]["parts"]
        self.assertEqual(quoted[1]["parts"][0]["props"][0]["value"], "A.")

    def test_a_word_the_plain_text_breaks_is_joined_only_when_named(self):
        self.save(XML, TXT.replace("Lamps MUST be tested", "Lamps MUST be tes\n   ted"))
        with self.assertRaisesRegex(Failure, "official"):
            tool.run(self.root, "build", [])
        facts = json.loads((self.sources / "source.json").read_text(encoding="utf-8"))
        facts["broken"] = ["tes|ted"]
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")
        tool.run(self.root, "build", [])
        facts["broken"] = ["no|where"]
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")
        with self.assertRaisesRegex(Failure, "found 0 times"):
            tool.run(self.root, "build", [])


if __name__ == "__main__":
    unittest.main()
