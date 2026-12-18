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

ACT = """<?xml version="1.0" encoding="UTF-8"?><akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act>
<meta><identification><FRBRExpression><FRBRdate date="2026-01-01"/></FRBRExpression></identification></meta>
<body><chapter eId="chp_I"><num>Capo I</num><heading>Lampade</heading>
<article eId="art_1"><num>Art. 1.</num><heading> (Oggetto) </heading>
<paragraph eId="art_1__para_1"><num>1.</num><content><p>La lampada si accende.</p></content></paragraph>
<paragraph><content><p>((1-bis. La lampada si spegne.))</p></content></paragraph>
<paragraph eId="art_1__para_2"><num>2.</num><list><intro><p>Ai fini della legge:</p></intro>
<point><num>a)</num><content><p>luce: cio' che splende;</p></content></point></list></paragraph>
<paragraph><content><p>-------------
AGGIORNAMENTO (1)
Il comma 1-bis si applica dal 2026.</p></content></paragraph>
<section><content><p><authorialNote><p>N O T E Una nota.</p></authorialNote></p></content></section>
</article>
<article eId="art_2"><num>Art. 2.</num><heading/>
<paragraph><content><p>
Titolo nel testo
 1. Primo comma.
 2. Secondo comma:
 a) lettera;
</p></content></paragraph></article>
</chapter></body></act></akomaNtoso>
"""


class Normattiva(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def build(self, xml, articles=2):
        folder = self.root / "sources" / "lamp"
        folder.mkdir(parents=True)
        (folder / "lamp.xml").write_text(xml, encoding="utf-8")
        facts = {"kind": "normattiva", "urn": "urn:nir:stato:legge:2026-01-01;1", "title": "Lampade", "dataGU": "20260101",
                 "codiceRedaz": "26G00001", "vigenza": "20260101", "version": "2026-01-01", "articles": articles, "file": "lamp.xml",
                 "sha256": hashlib.sha256(xml.encode("utf-8")).hexdigest()}
        (folder / "source.json").write_text(json.dumps(facts), encoding="utf-8")
        tool.run(self.root, "build", [])
        return json.loads((self.root / "catalogs" / "lamp" / "catalog.json").read_text(encoding="utf-8"))["catalog"]

    def test_an_article_has_its_commas_letters_and_notes(self):
        chapter = self.build(ACT)["groups"][0]
        self.assertEqual(chapter["title"], "Capo I Lampade")
        first, second = chapter["controls"]
        self.assertEqual((first["id"], first["title"]), ("lamp-art-1", "(Oggetto)"))
        statement, update = first["parts"]
        self.assertEqual([p["id"] for p in statement["parts"]], ["lamp-art-1_smt.1", "lamp-art-1_smt.1-bis", "lamp-art-1_smt.2"])
        self.assertEqual(statement["parts"][1]["prose"], "La lampada si spegne.")
        self.assertEqual(statement["parts"][2]["parts"][0]["id"], "lamp-art-1_smt.2.a")
        self.assertEqual(update["name"], "aggiornamento")
        self.assertNotIn("N O T E", json.dumps(first))
        self.assertEqual(second["title"], "Titolo nel testo")
        self.assertEqual([p["props"][0]["value"] for p in second["parts"][0]["parts"]], ["1.", "2."])
        self.assertEqual(second["parts"][0]["parts"][1]["parts"][0]["prose"], "lettera;")

    def test_a_wrong_count_of_articles_stops_the_build(self):
        with self.assertRaisesRegex(Failure, "expected 3 articles"):
            self.build(ACT, articles=3)


if __name__ == "__main__":
    unittest.main()
