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

PAGE = """<!doctype html><html><head><title>Lamp Roles</title></head><body>
<div class="head"><h1>Lamp Roles</h1><p class="copyright">Copyright © 2023 W3C.</p></div>
<section id="abstract" class="introductory"><h2>Abstract</h2><p>Lamps.</p></section>
<nav id="toc"><h2 class="introductory" id="table-of-contents">Table of Contents</h2></nav>
<section id="roles" class="normative"><div class="header-wrapper"><h2 id="x1-roles"><bdi class="secno">1. </bdi>Roles</h2><a class="self-link" href="#roles"></a></div>
<p>Authors <em class="rfc2119">MUST</em> use roles.</p>
<section id="definitions"><div class="header-wrapper"><h3 id="x1-1-definitions"><bdi class="secno">1.1 </bdi>Definitions</h3></div>
<section class="role notoc" id="lamp">
<h4 class="role-name" title="lamp"><code>lamp</code> <span class="type-indicator">role</span></h4>
<div class="role-description" id="desc-lamp">
<p>A thing that glows. User agents <em class="rfc2119">SHOULD</em> show it.</p>
<div class="header-wrapper"><h4 id="lamp-example">A lamp example</h4><a class="self-link" href="#lamp-example"></a></div>
<div class="note" role="note"><div role="heading" class="note-title marker"><span>Note</span></div><p>It is warm.</p></div>
<section id="lamp-conflicts"><div class="header-wrapper"><h4 id="lamp-conflicts-h">Conflicts</h4></div><p>None.</p></section>
</div>
<table class="role-features"><caption>Characteristics:</caption>
<thead><tr><th>Characteristic</th><th>Value</th></tr></thead>
<tbody><tr><th>Superclass Role:</th><td><a href="#thing"><code>thing</code></a></td></tr></tbody></table>
</section>
<section class="state deprecated notoc" id="aria-lit">
<h4 class="state-name" title="aria-lit"><code>aria-lit</code> <span class="type-indicator">state</span></h4>
<div class="state-description"><p>Whether the lamp is lit.</p></div>
</section>
</section>
</section>
<section id="references" class="appendix"><h2>References</h2><p>Light.</p></section>
<div class="dfn-panel" id="dfn-panel-for-lamp"><span>Referenced in</span></div>
<script>panels()</script>
</body></html>
"""


class Repository(unittest.TestCase):
    """The tool on a small specification made with ReSpec, in a temporary folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sources = self.root / "sources/lamps"
        self.sources.mkdir(parents=True)
        self.save(PAGE)

    def save(self, html, chapters=("roles",)):
        (self.sources / "lamps.html").write_text(html, encoding="utf-8")
        facts = {
            "kind": "respec", "title": "Lamp Roles", "status": "W3C Recommendation", "modified": "2023-06-06T00:00:00Z",
            "canonical": "https://example.org/lamps/", "copyright": "Copyright © 2023 W3C.",
            "licence": {"name": "a licence", "url": "https://example.org/licence"}, "chapters": list(chapters),
            "left-out": "the abstract", "html": {"file": "lamps.html", "url": "", "sha256": hashlib.sha256(html.encode()).hexdigest()},
        }
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def catalog(self):
        tool.run(self.root, "build", [])
        return json.loads((self.root / "catalogs/lamps/catalog.json").read_text(encoding="utf-8"))["catalog"]

    def test_a_chapter_is_a_group_and_its_sections_nested_controls(self):
        group, = self.catalog()["groups"]
        self.assertEqual((group["id"], group["title"]), ("roles", "1. Roles"))
        self.assertIn({"name": "label", "value": "1."}, group["props"])
        self.assertEqual(group["parts"][0]["prose"], "Authors MUST use roles.")
        definitions, = group["controls"]
        self.assertEqual([c["id"] for c in definitions["controls"]], ["lamp", "aria-lit"])

    def test_a_role_has_its_class_keywords_text_and_characteristics_in_order(self):
        lamp = self.catalog()["groups"][0]["controls"][0]["controls"][0]
        self.assertEqual((lamp["class"], lamp["title"]), ("role", "lamp role"))
        self.assertEqual([p["value"] for p in lamp["props"] if p["name"] == "keyword"], ["SHOULD"])
        self.assertEqual(lamp["links"][0]["href"], "https://example.org/lamps/#lamp")
        statement = lamp["parts"][0]
        self.assertTrue(statement["prose"].startswith("A thing that glows."))
        texts = [part.get("prose", "") for part in statement["parts"]]
        self.assertIn("Characteristic | Value", texts)
        self.assertIn("Superclass Role: | thing", texts)
        self.assertIn("note", [part["name"] for part in statement["parts"]])

    def test_a_deprecated_state_says_so(self):
        lit = self.catalog()["groups"][0]["controls"][0]["controls"][1]
        self.assertEqual(lit["class"], "state")
        self.assertIn({"name": "status", "ns": "https://github.com/cocreiamo/compliance/ns", "value": "deprecated"}, lit["props"])

    def test_the_chapters_left_out_are_not_read(self):
        self.assertNotIn("References", json.dumps(self.catalog()))

    def test_a_chapter_that_is_not_in_the_page_stops_the_build(self):
        self.save(PAGE, chapters=("roles", "lamps"))
        with self.assertRaisesRegex(Failure, "no such chapters"):
            tool.run(self.root, "build", [])

    def test_an_element_it_cannot_read_stops_the_build(self):
        self.save(PAGE.replace("<p>None.</p>", "<p>None.</p><form>Switch</form>"))
        with self.assertRaisesRegex(Failure, "unexpected <form"):
            tool.run(self.root, "build", [])

    def test_a_section_without_its_heading_first_stops_the_build(self):
        self.save(PAGE.replace('<section id="definitions"><div class="header-wrapper">', '<section id="definitions"><p>First.</p><div class="header-wrapper">'))
        with self.assertRaisesRegex(Failure, "does not start with its heading"):
            tool.run(self.root, "build", [])


if __name__ == "__main__":
    unittest.main()
