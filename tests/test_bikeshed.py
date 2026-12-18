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

PAGE = """<!doctype html><html><head><title>Lamp Policy</title><style>.x {}</style></head><body>
<div class="head"><h1>Lamp Policy</h1></div>
<div class="p-summary"><h2 class="no-num no-toc no-ref heading settled" id="abstract">Abstract</h2><p>Lamps.</p></div>
<nav id="toc"><h2 class="no-num no-ref no-toc">Table of Contents</h2><ol class="toc"><li>1 Lamps</li></ol></nav>
<main>
<details class="wpt-tests-block"><summary>Tests</summary><ul><li>lamp.html</li></ul></details>
<section>
<h2 class="heading settled" data-level="1" id="lamps"><span class="secno">1. </span><span class="content">Lamps</span><a class="self-link" href="#lamps"></a></h2>
<p>Lamps give <a href="#light">light</a>.</p>
<h3 class="heading settled" data-level="1.1" id="switch"><span class="secno">1.1. </span><span class="content">Switch a lamp</span><a class="self-link" href="#switch"></a></h3>
<div class="algorithm">
<p>Given a <var>lamp</var>:</p>
<ol>
<li><p>Let <var>state</var> be <code>off</code>.</p></li>
<li>If it is dark:<ol><li>Turn it on.</li></ol></li>
</ol>
</div>
<p class="note" role="note"><span class="marker">Note:</span> Dark is <del>late</del> early.</p>
<details class="mdn-anno"><summary>MDN</summary>Supported.</details>
<dl><dt>Bright</dt><dt>Brighter</dt><dd>More light.</dd></dl>
<pre class="idl highlight def"><c- b>interface</c-> Lamp {};</pre>
<h4 class="heading settled" data-level="1.1.1" id="dim"><span class="secno">1.1.1. </span><span class="content">Dim</span><a class="self-link" href="#dim"></a></h4>
<div class="example" id="example-1"><a class="self-link" href="#example-1"></a><p>Half.</p></div>
</section>
</main>
<div data-fill-with="conformance">
<h2 class="no-ref no-num heading settled" id="w3c-conformance"><span class="content">Conformance</span><a class="self-link" href="#w3c-conformance"></a></h2>
<p>Lamps conform.</p>
</div>
<h2 class="no-num no-ref heading settled" id="index"><span class="content">Index</span></h2>
<ul class="index"><li>lamp</li></ul>
<script>panels()</script>
</body></html>
"""


class Repository(unittest.TestCase):
    """The tool on a small specification in a temporary folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sources = self.root / "sources/lamps"
        self.sources.mkdir(parents=True)

    def save(self, html):
        (self.sources / "lamps.html").write_text(html, encoding="utf-8")
        facts = {
            "kind": "bikeshed", "prefix": "lamps", "title": "Lamp Policy", "status": "W3C Working Draft 1 January 2026",
            "modified": "2026-01-01T00:00:00Z", "canonical": "https://example.org/lamps/", "copyright": "Copyright © 2026 W3C.",
            "html": {"file": "lamps.html", "url": "https://example.org/lamps/", "sha256": hashlib.sha256(html.encode("utf-8")).hexdigest()},
        }
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def groups(self):
        tool.run(self.root, "build", [])
        return json.loads((self.root / "catalogs/lamps/catalog.json").read_text(encoding="utf-8"))["catalog"]["groups"]

    def test_chapters_are_groups_and_sections_controls_without_what_the_page_adds(self):
        self.save(PAGE)
        chapter, conformance = self.groups()
        self.assertEqual((chapter["id"], chapter["title"]), ("lamps-lamps", "1. Lamps"))
        self.assertEqual(chapter["parts"][0]["prose"], "Lamps give light.")
        switch = chapter["controls"][0]
        self.assertEqual(switch["props"], [{"name": "label", "value": "1.1."}])
        self.assertEqual(switch["links"][0]["href"], "https://example.org/lamps/#switch")
        statement = switch["parts"][0]
        self.assertEqual(statement["prose"], "Given a lamp:")
        names = [(p["name"], p.get("props")) for p in statement["parts"]]
        self.assertEqual(names[0], ("item", [{"name": "marker", "value": "1."}]))
        self.assertEqual(statement["parts"][1]["parts"][0]["prose"], "Turn it on.")
        self.assertEqual(statement["parts"][2]["name"], "note")
        self.assertEqual(statement["parts"][2]["prose"], "Note: Dark is ~~late~~ early.")
        self.assertEqual(statement["parts"][3]["props"], [{"name": "label", "value": "Bright Brighter"}])
        self.assertEqual(statement["parts"][4]["prose"], "```\ninterface Lamp {};\n```")
        self.assertEqual(switch["controls"][0]["parts"][0]["parts"][0]["name"], "example")
        self.assertEqual(conformance["parts"][0]["prose"], "Lamps conform.")

    def test_older_pages_with_conformance_after_main_and_informative_sections(self):
        page = PAGE.replace('<div data-fill-with="conformance">', "").replace(
            "<p>Lamps conform.</p>\n</div>", "<p>Lamps conform.</p>\n").replace(
            '<h4 class="heading settled" data-level="1.1.1" id="dim">', '<section class="informative"><h4 class="heading settled" data-level="1.1.1" id="dim">').replace(
            "<p>Half.</p></div>", "<p>Half.</p></div><section class=\"informative\"><p>Only a hint.</p></section></section>").replace(
            'id="w3c-conformance"', 'id="conformance"')
        self.save(page)
        chapter, conformance = self.groups()
        self.assertEqual(conformance["parts"][0]["prose"], "Lamps conform.")
        dim = chapter["controls"][0]["controls"][0]
        self.assertEqual(dim["parts"][0]["parts"][1]["prose"], "Only a hint.")

    def test_a_block_the_reader_does_not_know_stops_the_build(self):
        self.save(PAGE.replace("<p>Half.</p>", "<figure><p>Half.</p></figure>"))
        with self.assertRaisesRegex(Failure, "unexpected <figure"):
            tool.run(self.root, "build", [])

    def test_a_page_changed_by_hand_stops_the_build(self):
        self.save(PAGE)
        (self.sources / "lamps.html").write_text(PAGE.replace("Half.", "Full."), encoding="utf-8")
        with self.assertRaisesRegex(Failure, "SHA-256"):
            tool.run(self.root, "build", [])


if __name__ == "__main__":
    unittest.main()
