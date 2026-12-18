"""Run: python3 -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import markdown as tool  # noqa: E402
from common import Failure  # noqa: E402

CHAPTER = ("0x10-C2-Gates", "# C2 Gates\n\n## Control Objective\n\nKeep gates shut.\n\n---\n\n## C2.1 Locks\n\nAbout locks.\n\n"
           "| # | Description | Level |\n| :--------: | --- | :---: |\n| **2.1.1** | **Verify that** the gate | latch closes. | 1 |\n"
           "| **2.1.2** | Requirement removed. | |\n| **2.1.3** | **Verify that** keys are kept. | 3 |\n\n"
           "| Column | Meaning |\n| --- | --- |\n| Level | How deep |\n\n## References\n\n* [Gates](https://example.org)\n")
APPENDIX = ("0x92-Appendix-C_Tools", "# Appendix C: Tools\n\n## AC.1 Hammers\n\n| # | Description | Level |\n| --- | --- | --- |\n"
            "| **AC.1.1** | **Verify that** hammers are counted. | 2 |\n")
INVENTORY = ("0x91-Appendix-B_Inventory", "# Appendix B: Inventory\n\n## AD.1 Gates\n\n| Control | IDs |\n| --- | --- |\n"
             "| Latches | C2.1.1 |\n| Keys | C2.1.3 |\n")


class Aisvs(unittest.TestCase):
    def test_a_row_is_a_requirement_named_in_canonical_form_with_its_level(self):
        group = tool.convert_page(*CHAPTER, "aisvs")
        self.assertEqual((group["id"], group["class"]), ("aisvs-c2", "chapter"))
        self.assertEqual([part["id"] for part in group["parts"]], ["aisvs-c2_control-objective", "aisvs-c2_references"])
        section = group["groups"][0]
        self.assertEqual(section["id"], "aisvs-c2.1")
        first, removed, third = section["controls"]
        self.assertEqual((first["id"], first["title"]), ("aisvs-c2.1.1", "C2.1.1"))
        self.assertEqual(first["props"][1]["value"], "1")
        self.assertEqual(first["parts"][0]["prose"], "**Verify that** the gate | latch closes.")
        self.assertEqual(removed["props"][1], {"name": "status", "value": "withdrawn"})
        # Other tables stay in the text, rule and all.
        self.assertIn("| --- | --- |", section["parts"][0]["prose"])

    def test_appendix_c_requirements_and_the_levels_that_add_to_those_below(self):
        appendix = tool.convert_page(*APPENDIX, "aisvs")
        self.assertEqual(appendix["groups"][0]["controls"][0]["id"], "aisvs-ac.1.1")
        catalog = {"catalog": {"groups": [tool.convert_page(*CHAPTER, "aisvs"), appendix]}}
        facts = {"modified": "2026-10-16", "version": "1.01", "title": "AISVS", "kind": "aisvs"}
        found = tool.profiles("owasp-aisvs", facts, catalog)

        def ids(level):
            return found[f"owasp-aisvs-level-{level}"]["profile"]["imports"][0]["include-controls"][0]["with-ids"]

        self.assertEqual(ids(1), ["aisvs-c2.1.1"])
        self.assertEqual(ids(2), ["aisvs-c2.1.1", "aisvs-ac.1.1"])
        self.assertEqual(ids(3), ["aisvs-c2.1.1", "aisvs-c2.1.3", "aisvs-ac.1.1"])

    def test_a_requirement_with_no_level_or_out_of_its_section_stops_the_conversion(self):
        with self.assertRaisesRegex(Failure, "no level"):
            tool.convert_page(CHAPTER[0], CHAPTER[1].replace("latch closes. | 1 |", "latch closes. | |"), "aisvs")
        with self.assertRaisesRegex(Failure, "not under its section"):
            tool.convert_page(CHAPTER[0], CHAPTER[1].replace("**2.1.3**", "**2.2.3**"), "aisvs")

    def test_a_lost_word_stops_the_conversion(self):
        group = tool.convert_page(*CHAPTER, "aisvs")
        with self.assertRaisesRegex(Failure, "not in the source|lost or added"):
            tool.check_words(CHAPTER[0], CHAPTER[1].replace("keys are kept", "keys are well kept"), group, "aisvs")

    def test_appendix_b_must_name_every_requirement_of_the_chapters(self):
        groups = [tool.convert_page(*CHAPTER, "aisvs"), tool.convert_page(*INVENTORY, "aisvs")]
        tool.check_aisvs_inventory(groups)
        short = (INVENTORY[0], INVENTORY[1].replace("| Keys | C2.1.3 |\n", ""))
        with self.assertRaisesRegex(Failure, "C2.1.3"):
            tool.check_aisvs_inventory([groups[0], tool.convert_page(*short, "aisvs")])


if __name__ == "__main__":
    unittest.main()
