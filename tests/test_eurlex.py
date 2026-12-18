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
import eurlex  # noqa: E402

LAW = """<html xmlns="http://www.w3.org/1999/xhtml"><body>
<div class="eli-subdivision" id="art_1"><p class="title-article-norm">Article 1</p>
<div class="eli-title"><p class="stitle-article-norm">Lamps</p></div>
<div class="norm"><span class="no-parag">1. </span><div class="norm inline-element">
<p class="norm inline-element">A seller shall:</p>
<div class="grid-container grid-list"><div class="list grid-list-column-1"><span>(a) </span></div>
<div class="grid-list-column-2"><p class="norm">test each lamp;<a><span class="superscript">3</span></a></p></div></div>
<div class="grid-container grid-list"><div class="list grid-list-column-1"><span>(b) </span></div>
<div class="grid-list-column-2"><p class="norm">keep the result.</p></div></div></div></div>
<div class="norm"><span class="no-parag">1a. </span><div class="norm inline-element">Paragraph 1 does not apply to candles.</div></div>
</div>
<div class="eli-subdivision" id="art_1a"><p class="title-article-norm">Article 1a</p>
<div class="eli-title"><p class="stitle-article-norm">Change of another law</p></div>
<p class="norm">The following paragraph is added:</p>
<div class="norm"><span class="no-parag">‘5. </span><div class="norm inline-element">Lamps are goods.’</div></div>
</div>
<div id="anx_I"><p class="title-annex-1">ANNEX I</p>
<p class="title-annex-2">COLOURS</p>
<p class="norm">White and yellow.</p></div>
</body></html>"""

ORIGINAL = """<html xmlns="http://www.w3.org/1999/xhtml"><body>
<div id="rct_1"><table><tr><td><p>(1)</p></td> <td><p>Dark rooms are dangerous <a>(<span class="oj-super oj-note-tag">1</span>)</a>.</p></td></tr></table></div>
</body></html>"""


class Repository(unittest.TestCase):
    """The tool on a small law in a temporary folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sources = self.root / "sources/lamps"
        self.sources.mkdir(parents=True)
        self.save(LAW)

    def save(self, text, *, register=True):
        source = text.encode("utf-8")
        (self.sources / "lamps.xhtml").write_bytes(source)
        if register:
            facts = {
                "kind": "eur-lex",
                "celex": "02000R0001-20000101",
                "regulation": "Regulation (EU) 2000/1",
                "title": "Lamps Act",
                "modified": "2000-01-01T00:00:00Z",
                "eli": "https://example.org/lamps",
                "articles": 2,
                "sha256": hashlib.sha256(source).hexdigest(),
                "acts": [{
                    "id": "recital", "celex": "32000R0001", "regulation": "Regulation (EU) 2000/1", "recitals": 1,
                    "file": "lamps-original.xhtml", "sha256": hashlib.sha256(ORIGINAL.encode("utf-8")).hexdigest(),
                }],
            }
            (self.sources / "lamps-original.xhtml").write_text(ORIGINAL, encoding="utf-8")
            (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def run_tool(self, command):
        return tool.run(self.root, command, [])

    def catalog(self):
        return json.loads((self.root / "catalogs/lamps/catalog.json").read_text(encoding="utf-8"))["catalog"]

    def controls(self):
        return {control["id"]: control for group in self.catalog()["groups"] for control in group["controls"]}

    def test_each_paragraph_is_a_control_with_its_points(self):
        self.run_tool("build")
        self.assertEqual(list(self.controls()), ["lamps-recital-1", "lamps-1.1", "lamps-1.1a", "lamps-1a", "lamps-annex-i"])
        statement = self.controls()["lamps-1.1"]["parts"][0]
        self.assertEqual(statement["prose"], "A seller shall:")
        self.assertEqual([part["prose"] for part in statement["parts"]], ["test each lamp;", "keep the result."])

    def test_an_act_as_the_official_journal_printed_it_gives_the_same_shape(self):
        journal = """<html xmlns="http://www.w3.org/1999/xhtml"><body>
<div class="eli-subdivision" id="art_1"><p class="oj-ti-art">Article 1</p>
<div class="eli-title"><p class="oj-sti-art">Lamps</p></div>
<div id="001.001"><p class="oj-normal">1.   A seller shall:</p>
<table><col/><col/><tbody><tr><td><p class="oj-normal">(a)</p></td><td><p class="oj-normal">test each lamp:</p>
<table><tbody><tr><td><p class="oj-normal">(i)</p></td><td><p class="oj-normal">by day;</p></td></tr></tbody></table></td></tr></tbody></table>
<table><tbody><tr><td><p class="oj-normal">(b)</p></td><td><p class="oj-normal">keep the result.</p></td></tr></tbody></table>
<p class="oj-normal">Candles are not lamps.</p></div>
<div id="001.002"><p class="oj-normal">2.   Lamps are goods.</p></div>
</div>
<div class="eli-subdivision" id="art_1a"><p class="oj-ti-art">Article 1a</p>
<div id="001a.001"><p class="oj-normal">This applies now.</p></div></div>
<div id="anx_I"><p class="oj-doc-ti">ANNEX I</p>
<p class="oj-doc-ti">COLOURS</p>
<p class="oj-normal">White.</p></div>
</body></html>"""
        self.save(journal)
        facts = json.loads((self.sources / "source.json").read_text(encoding="utf-8"))
        facts["format"] = "oj"
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")
        self.run_tool("build")
        controls = self.controls()
        self.assertEqual(list(controls), ["lamps-recital-1", "lamps-1.1", "lamps-1.2", "lamps-1a", "lamps-annex-i"])
        statement = controls["lamps-1.1"]["parts"][0]
        self.assertEqual(statement["prose"], "A seller shall:")
        points = statement["parts"]
        self.assertEqual([(p.get("props", [{}])[0].get("value"), p["prose"]) for p in points],
                         [("(a)", "test each lamp:"), ("(b)", "keep the result."), (None, "Candles are not lamps.")])
        self.assertEqual(points[0]["parts"][0]["prose"], "by day;")

    def journal(self, law, **more):
        self.save(law)
        facts = json.loads((self.sources / "source.json").read_text(encoding="utf-8"))
        facts["format"] = "oj"
        facts.update(more)
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")
        self.run_tool("build")

    def test_an_annex_with_numbered_points_has_a_control_for_each_point(self):
        point = """<table><col/><col/><col/><tbody><tr><td/>\n<td><p class="oj-normal">{0}</p></td>\n<td>{1}</td></tr></tbody></table>"""
        letter = """<table><tbody><tr><td><p class="oj-normal">{0}</p></td>\n<td><p class="oj-normal">{1}</p></td></tr></tbody></table>"""
        annex = "\n".join([
            '<div id="anx_1"><p class="oj-doc-ti">ANNEX</p>\n<p class="oj-doc-ti">Requirements</p>',
            '<p class="oj-ti-grseq-1">1.   <span class="oj-bold">Safety</span></p>',
            '<p class="oj-ti-grseq-1">1.1.   <span class="oj-italic">Testing</span></p>',
            point.format("1.1.1.", "<span>Sellers shall:</span>" + letter.format("(a)", "test lamps;") + letter.format("(b)", "keep results.")),
            point.format("1.1.2.", '<p class="oj-normal">Tests are reviewed.</p>'),
            '<p class="oj-ti-grseq-1">1.2.   <span class="oj-italic">Register</span></p>',
            '<p class="oj-normal">Sellers shall keep:</p>', letter.format("(a)", "names;"),
            '<p class="oj-ti-grseq-1">2.   <span class="oj-bold">Review</span></p>',
            point.format("2.1.", '<p class="oj-normal">Sellers review point 1.1.1(a).</p>'),
            "</div>"])
        law = """<html xmlns="http://www.w3.org/1999/xhtml"><body>
<div class="eli-subdivision" id="art_1"><p class="oj-ti-art">Article 1</p>
<div id="001.001"><p class="oj-normal">The Annex applies.</p></div></div>
<div class="eli-subdivision" id="art_2"><p class="oj-ti-art">Article 2</p>
<div id="002.001"><p class="oj-normal">Now.</p></div></div>
""" + annex + "</body></html>"
        self.journal(law, **{"annexes-by-point": ["1"]})
        annex = self.catalog()["groups"][-1]
        self.assertEqual(annex["id"], "lamps-annex-1-group")
        self.assertEqual([group["id"] for group in annex["groups"]], ["lamps-annex-1-1-group", "lamps-annex-1-2-group"])
        testing, register = annex["groups"][0]["groups"]
        self.assertEqual((testing["title"], testing["props"][0]["value"]), ("Testing", "Annex, point 1.1"))
        first, second = testing["controls"]
        self.assertEqual((first["id"], first["title"], first["props"][0]["value"]), ("lamps-annex-1-1.1.1", "Testing", "Annex, point 1.1.1"))
        self.assertEqual(first["parts"][0]["prose"], "Sellers shall:")
        self.assertEqual([part["id"] for part in first["parts"][0]["parts"]], ["lamps-annex-1-1.1.1_smt.a", "lamps-annex-1-1.1.1_smt.b"])
        self.assertEqual(second["parts"][0]["prose"], "Tests are reviewed.")
        # Text under a heading that is not a numbered point is named after the heading.
        self.assertEqual([control["id"] for control in register["controls"]], ["lamps-annex-1-1.2"])
        self.assertEqual(register["controls"][0]["parts"][0]["parts"][0]["prose"], "names;")
        self.assertEqual([control["id"] for control in annex["groups"][1]["controls"]], ["lamps-annex-1-2.1"])
        self.assertEqual(self.run_tool("check"), ["lamps: controls 6, recitals 1, word for word"])

    def test_recitals_of_an_act_that_eur_lex_has_only_as_plain_html(self):
        page = """<html><body><p>Having regard to the proposal from the Commission(1),</p><p>Whereas:</p>
<p>(1) Lamps(2) are covered by Article 5(1) of Directive 1/1 (Lamp Directive)(3) and by this Directive.</p><p>(2) Candles are not lamps:</p><p>they burn.</p>
<p>HAVE ADOPTED THIS DIRECTIVE:</p><p>(1) OJ C 1.</p></body></html>"""
        (self.sources / "lamps-original.html").write_text(page, encoding="utf-8")
        facts = json.loads((self.sources / "source.json").read_text(encoding="utf-8"))
        facts["acts"][0] |= {"file": "lamps-original.html", "recitals": 2, "sha256": hashlib.sha256(page.encode("utf-8")).hexdigest()}
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")
        self.run_tool("build")
        controls = self.controls()
        self.assertEqual(controls["lamps-recital-1"]["parts"][0]["prose"],
                         "Lamps are covered by Article 5(1) of Directive 1/1 (Lamp Directive) and by this Directive.")
        self.assertEqual(controls["lamps-recital-2"]["parts"][0]["prose"], "Candles are not lamps: they burn.")

    def test_a_paragraph_quoted_from_another_law_stays_inside_its_article(self):
        self.run_tool("build")
        self.assertIn("‘5. Lamps are goods.’", json.dumps(self.controls()["lamps-1a"], ensure_ascii=False))

    def test_a_recital_is_marked_as_such_and_loses_its_footnote_number(self):
        self.run_tool("build")
        recital = self.controls()["lamps-recital-1"]
        self.assertEqual(recital["class"], "recital")
        self.assertEqual(recital["parts"][0]["prose"], "Dark rooms are dangerous.")

    def test_the_catalog_names_the_source_it_comes_from(self):
        self.run_tool("build")
        expected = hashlib.sha256(LAW.encode("utf-8")).hexdigest()
        self.assertEqual(self.catalog()["metadata"]["props"][0]["value"], expected)

    def test_a_built_catalog_passes_the_check(self):
        self.run_tool("build")
        self.assertEqual(self.run_tool("check"), ["lamps: controls 4, recitals 1, word for word"])

    def test_a_changed_source_changes_the_catalog(self):
        self.run_tool("build")
        self.save(LAW.replace("test each lamp", "test every lamp"))
        with self.assertRaisesRegex(tool.Failure, "lamps: the catalog is not what the source gives"):
            self.run_tool("check")
        self.run_tool("build")
        self.assertIn("test every lamp", json.dumps(self.catalog()))

    def test_a_source_changed_without_its_hash_is_refused(self):
        self.save(LAW.replace("yellow", "red"), register=False)
        with self.assertRaisesRegex(tool.Failure, "lamps: lamps.xhtml has SHA-256"):
            self.run_tool("build")

    def test_a_catalog_changed_by_hand_is_refused(self):
        self.run_tool("build")
        path = self.root / "catalogs/lamps/catalog.json"
        path.write_text(path.read_text(encoding="utf-8").replace("keep the result", "keep no result"), encoding="utf-8")
        with self.assertRaisesRegex(tool.Failure, "the catalog is not what the source gives"):
            self.run_tool("check")

    def test_a_lost_word_stops_the_build(self):
        lossy = eurlex.annex
        self.addCleanup(setattr, eurlex, "annex", lossy)

        def without_last_item(law, node, *rest):
            group = lossy(law, node, *rest)
            group["controls"][0]["parts"][0].pop("parts", None)
            group["controls"][0]["parts"][0]["prose"] = "White."
            return group

        eurlex.annex = without_last_item
        with self.assertRaisesRegex(tool.Failure, "official"):
            self.run_tool("build")

    def test_a_missing_article_stops_the_build(self):
        self.save(LAW.replace('id="art_1a"', 'id="other"'))
        with self.assertRaisesRegex(tool.Failure, "expected 2 articles, found 1"):
            self.run_tool("build")


class PublishedCatalogs(unittest.TestCase):
    def test_every_catalog_is_what_its_source_gives(self):
        self.assertEqual(len(tool.run(ROOT, "check", [])), len(tool.catalogs(ROOT)))


if __name__ == "__main__":
    unittest.main()
