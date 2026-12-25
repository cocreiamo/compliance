"""Run: python3 -m unittest discover tests

The reader of NIST publications on pages.nist.gov, on a made-up page.
"""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build as tool  # noqa: E402
import nistpages  # noqa: E402
from common import Failure  # noqa: E402

PAGE = """<!DOCTYPE html><html><head><title>Lamps</title></head><body>
<nav class="navbar"><a href="/">Home</a></nav>
<div class="page-switch">View this document as: <b>a single page</b></div>
<div class="container">
  <div class="row">
<p>Tue, 26 Aug 2025 08:51:12 -0500</p>
<h1 id="abstract">
    ABSTRACT <a href="#abstract" class="header-link"><i class="fa fa-link"></i></a>
</h1>
<p>About lamps.</p>
<h1 id="lamps" data-section="1">
    Lamps <a href="#lamps" class="header-link"><i class="fa fa-link"></i></a>
</h1>
<p><em>This section is normative.</em></p>
<h2 id="introduction" data-section="1">Glow</h2>
<p>Lamps <strong>SHALL</strong> glow<sup id="fnref:a" role="doc-noteref"><a href="#fn:a" class="footnote">1</a></sup>.</p>
<div latex-literal="true" class="language-plaintext highlighter-rouge"><div class="highlight"><pre class="highlight"><code>\\clearpage
</code></pre></div></div>
<h3 id="bright" data-section="1">Bright</h3>
<ol>
  <li>Bright lamps <strong>SHOULD NOT</strong> blind.</li>
</ol>
<h2 id="dim" data-section="1">Dim</h2>
<p>Dim lamps <strong>MAY</strong> rest.</p>
<div class="footnotes" role="doc-endnotes">
  <ol>
    <li id="fn:a"><p>Or shine.</p></li>
  </ol>
</div>
<h1 id="appA" data-section="A">Strength</h1>
<h2 id="introduction" data-section="A">Introduction</h2>
<p>Strong lamps.</p>
  </div>
</div>
<footer class="site-footer">Footer</footer>
</body></html>
"""


def made(page: str) -> tuple[Path, dict]:
    folder = Path(tempfile.mkdtemp())
    (folder / "page.html").write_text(page, encoding="utf-8")
    facts = {
        "kind": "nist-pages", "title": "Lamps", "version": "1", "modified": "2026-01-01", "prefix": "lamps",
        "file": "page.html", "url": "https://example.org/page.html", "canonical": "https://example.org/lamps.html",
        "sha256": {"page.html": hashlib.sha256(page.encode("utf-8")).hexdigest()}, "remarks": "Made up.",
    }
    return folder, facts


def controls(items: list[dict]) -> list[dict]:
    out = []
    for item in items:
        out.append(item)
        out += controls(item.get("controls", []))
    return out


class NistPagesTest(unittest.TestCase):
    def test_numbers_keywords_and_frame(self):
        folder, facts = made(PAGE)
        catalog = nistpages.build("lamps", facts, folder)["catalog"]
        groups = catalog["groups"]
        self.assertEqual([g["id"] for g in groups], ["lamps-abstract", "lamps-1", "lamps-a"])
        found = {c["id"]: c for c in controls(groups)}
        self.assertEqual(sorted(found), ["lamps-1", "lamps-1.1", "lamps-1.1.1", "lamps-1.2", "lamps-a", "lamps-a.1", "lamps-abstract"])
        glow = found["lamps-1.1"]
        self.assertEqual(glow["props"][0], {"name": "label", "value": "1.1"})
        self.assertEqual([p["value"] for p in glow["props"] if p["name"] == "keyword"], ["SHALL"])
        self.assertEqual(glow["links"][0]["href"], "https://example.org/lamps.html#introduction")
        self.assertEqual(glow["parts"][0]["prose"], "Lamps SHALL glow1.")
        bright = found["lamps-1.1.1"]
        self.assertEqual([p["value"] for p in bright["props"] if p["name"] == "keyword"], ["SHOULD NOT"])
        # The footnotes stay where the page puts them; the build date and the LaTeX instructions are left out.
        text = json.dumps(catalog)
        self.assertIn("Or shine.", json.dumps(found["lamps-1.2"]))
        self.assertNotIn("clearpage", text)
        self.assertNotIn("2025", text)
        self.assertNotIn("Footer", text)
        self.assertEqual(groups[0]["title"], "ABSTRACT")
        self.assertNotIn("props", groups[0])

    def test_a_skipped_level_fails(self):
        folder, facts = made(PAGE.replace('<h3 id="bright"', '<h4 id="bright"').replace("Bright</h3>", "Bright</h4>"))
        with self.assertRaises(Failure):
            nistpages.build("lamps", facts, folder)

    def test_a_changed_page_fails(self):
        folder, facts = made(PAGE)
        (folder / "page.html").write_text(PAGE.replace("Dim lamps", "Dark lamps"), encoding="utf-8")
        with self.assertRaises(Failure):
            nistpages.build("lamps", facts, folder)

    def test_registered(self):
        self.assertIs(tool.readers()["nist-pages"], nistpages)


if __name__ == "__main__":
    unittest.main()
