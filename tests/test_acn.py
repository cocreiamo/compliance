"""Run: python3 -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import acn  # noqa: E402
from common import Failure  # noqa: E402

PAGE = """                                 ALLEGATO 9
                 Misure per le lampade

1.        GOVERNO (GOVERN)

1.1.      Contesto (GV.OC): Il contesto e' compreso1.
1.1.1. GV.OC-04: Le lampade sono note.
       1. E' mantenuto un elenco delle lampade:
          a) accese;
          b) spente.
       2. L'elenco e' aggiornato.
1.1.2. GV.OC-05. Le lampade sono pulite.
       1. Si puliscono.

1
    Una nota a pie' di pagina.

                                                    1 di 2
\f                                 Allegato 9 – Misure per le lampade
Appendice

Tabella 1: Lampade.

     Lampada      Stato
     A            accesa
                                                    2 di 2
"""


class Acn(unittest.TestCase):
    def test_measures_requirements_points_and_footnotes(self):
        lines, notes = acn.pages(PAGE, "Allegato 9 – Misure per le lampade")
        self.assertEqual(notes, [("1", "Una nota a pie' di pagina.")])
        lines = acn.unmark("\n".join(lines), ["1"]).split("\n")
        groups = acn.finish("lamp", *acn.build_groups("lamp", lines), notes)
        category = groups[0]["groups"][0]
        self.assertEqual((category["id"], category["title"]), ("lamp-gv.oc", "Contesto (GV.OC)"))
        self.assertEqual(category["parts"][0]["prose"], "Il contesto e' compreso.")
        first, second = category["controls"]
        self.assertEqual((first["id"], first["props"][0]["value"]), ("lamp-gv.oc-04", "1.1.1"))
        items = first["parts"][0]["parts"]
        self.assertEqual([p["id"] for p in items], ["lamp-gv.oc-04_smt.1", "lamp-gv.oc-04_smt.2"])
        self.assertEqual([p["prose"] for p in items[0]["parts"]], ["accese;", "spente."])
        self.assertEqual(second["id"], "lamp-gv.oc-05")
        self.assertEqual(groups[1]["parts"][0]["title"], "Tabella 1: Lampade.")
        self.assertIn("A            accesa", groups[1]["parts"][0]["prose"])
        self.assertEqual(groups[2]["parts"][0]["prose"], "Una nota a pie' di pagina.")

    def test_a_footnote_without_its_mark_stops_the_build(self):
        with self.assertRaisesRegex(Failure, "footnote 2"):
            acn.unmark("compreso1.", ["1", "2"])


if __name__ == "__main__":
    unittest.main()
