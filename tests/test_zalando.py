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

PAGE = """<!DOCTYPE html><html><head><title>Lamps</title><style>p {}</style></head><body>
<div id="header"><h1>Lamp Guidelines</h1></div>
<div id="content">
<div id="toc" class="toc"><ul><li><a href="#security">Security</a></li></ul></div>
<div class="sect1">
<h2 id="security"><a class="link" href="#security">Security</a></h2>
<div class="sectionbody">
<div class="paragraph"><p>Lamps must be safe.<sup class="footnote">[<a id="_footnoteref_1" href="#_footnotedef_1">1</a>]</sup></p></div>
<div class="sect2">
<h3 id="104"><a class="link" href="#104"><span class="must-keyword"><strong>MUST</strong></span> secure lamps</a></h3>
<div class="paragraph"><p>Every lamp is <code>locked</code>.</p></div>
<div class="listingblock"><div class="content"><pre>lock: true</pre></div></div>
<div class="ulist"><ul><li><p>day</p></li><li><p>night</p><div class="ulist"><ul><li><p>late</p></li></ul></div></li></ul></div>
<div class="admonitionblock note"><table><tr><td class="icon"><i class="fa icon-note" title="Note"></i></td>
<td class="content">Keys are <strong>not</strong> shared.</td></tr></table></div>
</div>
<div class="sect2">
<h3 id="status-codes"><a class="link" href="#status-codes">Status codes</a></h3>
<table class="tableblock frame-all grid-all stretch"><thead><tr><th class="tableblock">Code</th><th class="tableblock">Use</th></tr></thead>
<tbody><tr><td class="tableblock"><p class="tableblock">200</p></td><td class="tableblock"><p class="tableblock">On</p></td></tr></tbody></table>
<div class="sect3 do-not-use">
<h4 id="status-code-205"><a class="link" href="#status-code-205">205 Reset <span class="status-code-hint">do not use</span></a></h4>
<div class="paragraph indent"><p>Never.</p></div>
</div>
</div>
</div>
</div>
</div>
<div id="footnotes"><hr><div class="footnote" id="_footnotedef_1"><a href="#_footnoteref_1">1</a>. Safe means safe.</div></div>
<div id="footer"><div id="footer-text">Last updated</div></div>
<script>track()</script>
</body></html>
"""


class Repository(unittest.TestCase):
    """The tool on a small page in a temporary folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sources = self.root / "sources/zalando-restful-api"
        self.sources.mkdir(parents=True)

    def save(self, html):
        (self.sources / "index.html").write_text(html, encoding="utf-8")
        facts = {
            "kind": "zalando", "title": "Lamp Guidelines", "version": "main", "modified": "2026-01-01T00:00:00Z",
            "canonical": "https://example.org/", "copyright": "Copyright the lamp makers.",
            "html": {"file": "index.html", "url": "https://example.org/index.html",
                     "sha256": hashlib.sha256(html.encode("utf-8")).hexdigest()},
        }
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def catalog(self):
        tool.run(self.root, "build", [])
        return json.loads((self.root / "catalogs/zalando-restful-api/catalog.json").read_text(encoding="utf-8"))["catalog"]

    def test_rules_and_sections_are_controls_nested_as_the_page_nests_them(self):
        self.save(PAGE)
        groups = self.catalog()["groups"]
        self.assertEqual([g["id"] for g in groups], ["zalando-security", "zalando-footnotes"])
        rule, codes = groups[0]["controls"]
        self.assertEqual((rule["id"], rule["title"], rule["class"]), ("zalando-104", "MUST secure lamps", "rule"))
        self.assertEqual(rule["props"], [{"name": "label", "value": "#104"}, {"name": "keyword", "value": "MUST"}])
        statement = rule["parts"][0]
        self.assertEqual(statement["prose"], "Every lamp is locked.")
        self.assertEqual([p["name"] for p in statement["parts"]], ["code", "item", "item", "note"])
        self.assertEqual(statement["parts"][0]["prose"], "```\nlock: true\n```")
        self.assertEqual(statement["parts"][2]["parts"][0]["prose"], "late")
        self.assertEqual(statement["parts"][3]["prose"], "Keys are not shared.")
        self.assertEqual(codes["parts"][0]["parts"][1]["prose"], "200 | On")
        inner = codes["controls"][0]
        self.assertEqual((inner["id"], inner["title"]), ("zalando-status-code-205", "205 Reset do not use"))
        self.assertIn({"name": "status", "value": "do-not-use"}, inner["props"])
        self.assertEqual(groups[1]["parts"][0]["prose"], "1. Safe means safe.")

    def test_a_block_the_reader_does_not_know_stops_the_build(self):
        self.save(PAGE.replace('<div class="paragraph indent"><p>Never.</p></div>', '<div class="sidebarblock"><p>Never.</p></div>'))
        with self.assertRaisesRegex(Failure, "unexpected <div class='sidebarblock'>"):
            tool.run(self.root, "build", [])

    def test_a_page_changed_by_hand_stops_the_build(self):
        self.save(PAGE)
        (self.sources / "index.html").write_text(PAGE.replace("Never.", "Always."), encoding="utf-8")
        with self.assertRaisesRegex(Failure, "SHA-256"):
            tool.run(self.root, "build", [])


if __name__ == "__main__":
    unittest.main()
