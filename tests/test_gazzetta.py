"""Run: python3 -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import gazzetta  # noqa: E402
from common import Failure  # noqa: E402

# A made-up act as the Gazzetta Ufficiale serves it: a preamble, numbered paragraphs of the premises with a title over
# two lines and a number quoted at the start of a line, the decision with its signature, and a footnote.
PAGE = """<html><body><span class="dettaglio_atto_testo"><pre>
           IL GARANTE DELLE LAMPADE

  Vista la legge sulle lampade;

                              Premesso

  1. Considerazioni
  Le lampade sono accese (1).
  2. Le lampade e le loro
regole
  La legge dice:
    2. Le lampade sono spente di notte.
    2.1 La notte
  Di notte si spengono, e'  noto.
  Tutto cio' premesso, il Garante:
    delibera di adottare le presenti linee guida.
    Roma, 10 giugno 2021
                            Il presidente
                              Rossi

(1) Una nota
    su due righe.
</pre></span></body></html>"""
FACTS = {"premises": "Premesso", "decision": "Tutto cio' premesso, il Garante:"}


class GazzettaTest(unittest.TestCase):
    def read(self):
        return gazzetta.read("lamp", gazzetta.text_of(PAGE), FACTS)

    def test_preamble_premises_decision_and_footnotes(self):
        groups, _ = self.read()
        self.assertEqual([g["id"] for g in groups], ["lamp-preambolo", "lamp-premesso", "lamp-decisione", "lamp-note"])
        self.assertEqual(groups[0]["parts"][0]["prose"], "Vista la legge sulle lampade;")
        self.assertEqual([p["prose"] for p in groups[2]["parts"]],
                         ["delibera di adottare le presenti linee guida.", "Roma, 10 giugno 2021", "Il presidente", "Rossi"])
        self.assertEqual(groups[3]["parts"][0]["prose"], "Una nota su due righe.")

    def test_numbered_paragraphs_in_the_order_of_their_numbers(self):
        groups, _ = self.read()
        first, second = groups[1]["controls"]
        self.assertEqual(second["title"], "2. Le lampade e le loro regole")
        self.assertEqual([p["prose"] for p in second["parts"][0]["parts"]], ["La legge dice:", "2. Le lampade sono spente di notte."])
        self.assertEqual([c["id"] for c in second["controls"]], ["lamp-2.1"])

    def test_every_word_in_order(self):
        groups, official = self.read()
        self.assertEqual(gazzetta.spoken(groups), official)

    def test_markup_in_the_text_is_refused(self):
        with self.assertRaises(Failure):
            gazzetta.text_of("<pre>a <b>b</b></pre>")


if __name__ == "__main__":
    unittest.main()
