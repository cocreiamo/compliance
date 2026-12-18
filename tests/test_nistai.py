"""Run: python3 -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import nistai  # noqa: E402
from common import Failure  # noqa: E402


def word(text, x, y, height=14.7):
    return f'<word xMin="{x}" yMin="{y}" xMax="{x + 6 * len(text)}" yMax="{y + height}">{text}</word>'


def block(*lines):
    """Each line: a list of (text, x, y) or (text, x, y, height)."""
    return '<block xMin="0">' + "".join('<line xMin="0">' + "".join(word(*w) for w in line) + "</line>" for line in lines) + "</block>"


def page(*blocks):
    return '<page width="612" height="792"><flow>' + "".join(blocks) + "</flow></page>"


# A subcategory, the header of its table, two rows (the action of the first one beside its ID but higher, its risks
# on two lines), the AI Actor Tasks, a mark of a footnote and the footnote, and the page number.
TABLE = page(
    block([("GOVERN", 40, 77), ("1.1:", 90, 77), ("Lamps", 120, 77), ("are", 160, 77), ("lit.", 180, 77)]),
    block([("Action", 40, 110), ("ID", 70, 110)]), block([("Suggested", 98, 110), ("Action", 150, 110)]),
    block([("GAI", 438, 110), ("Risks", 460, 110)]),
    block([("GV-1.1-001", 41, 150)]),
    block([("Switch", 97, 137), ("on", 140, 137), ("2", 160, 137, 9.4)], [("the", 97, 151), ("lamp.", 120, 151)]),
    block([("Light;", 434, 140)], [("Darkness", 434, 154)]),
    block([("GV-1.1-002", 41, 200), ("Keep", 97, 200), ("it", 130, 200), ("on.", 145, 200), ("Light", 434, 200)]),
    block([("AI", 38, 250), ("Actor", 55, 250), ("Tasks:", 90, 250), ("Governance", 130, 250)]),
    block([("2", 72, 650, 8.8), ("A", 80, 650, 13.4), ("footnote.", 90, 650, 13.4)]),
    block([("13", 301, 734, 13.4)]),
)


class Tables(unittest.TestCase):
    def actions(self, layout):
        words = [w for p in nistai.pages_of(layout) for b in p for line in b for w in line]
        return nistai.suggested_actions("gai", words)

    def test_cells_go_to_the_nearest_action_id_and_marks_and_footnotes_are_left_out(self):
        functions, headers = self.actions(TABLE)
        self.assertEqual(headers, ["Action", "ID", "Suggested", "Action", "GAI", "Risks"])
        [subcategory] = functions[0]["controls"]
        self.assertEqual((subcategory["id"], subcategory["parts"][0]["prose"]), ("gai-gv-1.1", "Lamps are lit."))
        self.assertEqual(subcategory["parts"][1]["prose"], "Governance")
        first, second = subcategory["controls"]
        self.assertEqual((first["id"], first["parts"][0]["prose"], first["props"][1]["value"]),
                         ("gai-gv-1.1-001", "Switch on the lamp.", "Light; Darkness"))
        self.assertEqual((second["parts"][0]["prose"], second["props"][1]["value"]), ("Keep it on.", "Light"))

    def test_an_action_id_as_printed_gives_its_identifier(self):
        functions, _ = self.actions(TABLE.replace("GV-1.1-002", "GV1.1--002"))
        second = functions[0]["controls"][0]["controls"][1]
        self.assertEqual((second["id"], second["title"]), ("gai-gv-1.1-002", "GV1.1--002"))

    def test_a_word_out_of_place_in_the_column_of_the_ids_stops_the_build(self):
        with self.assertRaisesRegex(Failure, "column of the Action IDs"):
            self.actions(TABLE.replace("GV-1.1-002", "Lamp"))


if __name__ == "__main__":
    unittest.main()
