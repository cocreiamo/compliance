"""Run: python3 -m unittest discover tests"""

import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build as tool  # noqa: E402
from common import Failure  # noqa: E402

GAP = "<span style='font:7.0pt \"Times New Roman\"'>&nbsp;&nbsp;&nbsp; </span>"

HTML = f"""<html><body>
<div class=WordSection1>
<p class=Notices>Notices</p>
<p class=MsoNormal>Copyright © OASIS Open 2020. All Rights Reserved.</p>
<p class=MsoNormal>This document may be copied, provided that the above copyright notice and this section are included on all such copies.</p>
<p class=Notices>Table of Contents</p>
</div>
<div class=WordSection2>
<div style='border:solid'><h1><a name="sec_Lamps"></a>1&nbsp;&nbsp;&nbsp; Lamps</h1></div>
<p class=MsoNormal>Lamps give light.</p>
<div style='border:solid'><p class=Code>GET /lamps HTTP/1.1<br>Host: host</p></div>
<div style='border:solid'><h2><a name="sec_Minimal"></a>1.1 Lamps Minimal Conformance Level</h2></div>
<p class=MsoNormal>In order to conform to the Lamps Minimal Conformance Level, a service:</p>
<p class=MsoListParagraph>1.{GAP}MUST give light</p>
<p class=MsoListParagraphCxSpMiddle>2.{GAP}MUST be switched off</p>
<div style='border:solid'><h2><a name="sec_Advanced"></a>1.2 Lamps Advanced Conformance Level</h2></div>
<p class=MsoNormal>In order to conform to the Lamps Advanced Conformance Level, a service:</p>
<p class=MsoCaption><span>1.{GAP}</span>MUST conform to at least the OData 4.0 Minimal Conformance Level</p>
<p class=MsoListParagraph>2.{GAP}MUST dim</p>
<p class=AppendixHeading1>Appendix A. Acknowledgments</p>
<p class=MsoNormal>Thanks.</p>
</div></body></html>"""


def docx(paragraphs):
    body = "".join(
        f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'
        for style, text in paragraphs
    )
    document = f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("word/document.xml", document)
    return out.getvalue()


DOCX = [
    ("Title", "Lamps"),
    ("Heading1", "Lamps"),
    ("Normal", "Lamps give light."),
    ("Code", "GET /lamps HTTP/1.1 Host: host"),
    ("Heading2", "OData 4.0 Minimal Conformance Level"),
    ("Normal", "In order to conform to the Lamps Minimal Conformance Level, a service:"),
    ("ListParagraph", "MUST give light"),
    ("ListParagraph", "MUST be switched off"),
    ("Heading2", "Lamps Advanced Conformance Level"),
    ("Normal", "In order to conform to the Lamps Advanced Conformance Level, a service:"),
    ("Caption", "MUST conform to at least the OData 4.0 Minimal Conformance Level"),
    ("ListParagraph", "MUST dim"),
    ("AppendixHeading1", "Acknowledgments"),
]


class Repository(unittest.TestCase):
    """The tool on a small specification in a temporary folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sources = self.root / "sources/lamps"
        self.sources.mkdir(parents=True)
        html = HTML.replace("Lamps Minimal Conformance Level</h2>", "OData 4.0 Minimal Conformance Level</h2>")
        self.save(html, docx(DOCX))

    def save(self, html, document):
        content = html.encode("windows-1252")
        (self.sources / "lamps.html").write_bytes(content)
        (self.sources / "lamps.docx").write_bytes(document)
        facts = {
            "kind": "oasis-word", "title": "Lamps", "status": "OASIS Standard", "modified": "2020-04-23T00:00:00Z",
            "prefix": "lamps", "first": "Lamps", "last": "Lamps",
            "levels": {"minimal": "1.1", "advanced": "1.2"},
            "html": {"file": "lamps.html", "url": "https://example.org/lamps.html", "encoding": "windows-1252", "sha256": hashlib.sha256(content).hexdigest()},
            "docx": {"file": "lamps.docx", "url": "https://example.org/lamps.docx", "sha256": hashlib.sha256(document).hexdigest()},
        }
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def catalog(self):
        return json.loads((self.root / "catalogs/lamps/catalog.json").read_text(encoding="utf-8"))["catalog"]

    def controls(self):
        return {control["id"]: control for group in self.catalog()["groups"] for control in group.get("controls", [])}

    def test_each_block_is_a_control_and_list_numbers_are_labels(self):
        tool.run(self.root, "build", [])
        controls = self.controls()
        self.assertEqual(list(controls), ["lamps-1-1", "lamps-1-2", "lamps-1.1-1", "lamps-1.1-2", "lamps-1.2-1", "lamps-1.2-2"])
        self.assertEqual(controls["lamps-1-2"]["parts"][0]["prose"], "```\nGET /lamps HTTP/1.1 Host: host\n```")
        items = controls["lamps-1.1-2"]["parts"][0]["parts"]
        self.assertEqual([(i["props"][0]["value"], i["prose"]) for i in items], [("1.", "MUST give light"), ("2.", "MUST be switched off")])
        self.assertEqual(controls["lamps-1-1"]["links"][0]["href"], "https://example.org/lamps.html#sec_Lamps")
        self.assertIn("copyright notice and this section are included", self.catalog()["metadata"]["remarks"])

    def test_a_level_holds_the_levels_it_must_conform_to(self):
        tool.run(self.root, "build", [])

        def ids(level):
            profile = json.loads((self.root / f"profiles/lamps-{level}/profile.json").read_text(encoding="utf-8"))
            return profile["profile"]["imports"][0]["include-controls"][0]["with-ids"]

        self.assertEqual(ids("minimal"), ["lamps-1.1-1", "lamps-1.1-2"])
        self.assertEqual(ids("advanced"), ["lamps-1.1-1", "lamps-1.1-2", "lamps-1.2-1", "lamps-1.2-2"])

    def test_nested_lists_and_pre_blocks_keep_every_item_and_line(self):
        html = HTML.replace(
            "<p class=MsoNormal>Lamps give light.</p>",
            "<p class=MsoNormal>Lamps give light.</p><ul><ul><li>white</li><li>warm</li></ul></ul><pre>a = 1\nb = 2</pre>",
        ).replace("Lamps Minimal Conformance Level</h2>", "OData 4.0 Minimal Conformance Level</h2>")
        paragraphs = list(DOCX)
        paragraphs[3:3] = [("ListParagraph", "white"), ("ListParagraph", "warm"), ("Code", "a = 1 b = 2")]
        self.save(html, docx(paragraphs))
        tool.run(self.root, "build", [])
        controls = self.controls()
        self.assertEqual([i["prose"] for i in controls["lamps-1-2"]["parts"][0]["parts"]], ["white", "warm"])
        self.assertEqual(controls["lamps-1-3"]["parts"][0]["prose"], "```\na = 1\nb = 2\n```")

    def test_a_word_not_in_the_authoritative_docx_stops_the_build(self):
        changed = [(style, value.replace("MUST dim", "MUST dim slowly")) for style, value in DOCX]
        html = HTML.replace("Lamps Minimal Conformance Level</h2>", "OData 4.0 Minimal Conformance Level</h2>")
        self.save(html, docx(changed))
        with self.assertRaisesRegex(Failure, "official"):
            tool.run(self.root, "build", [])


if __name__ == "__main__":
    unittest.main()
