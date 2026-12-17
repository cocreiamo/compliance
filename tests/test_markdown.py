"""Run: python3 -m unittest discover tests"""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import markdown as tool  # noqa: E402
from common import Failure  # noqa: E402

ASVS = ("0x10-V1-Locks", "# V1 Locks\n\nWhy locks matter.\n\n## V1.1 Doors\n\nAbout doors.\n\n| # | Description | Level |\n"
        "| :---: | :--- | :---: |\n| **1.1.1** | Verify that the door | gate closes. | 2 |\n\nNote: windows too.\n")

SLSA = ("build-rules", """---
title: "Build: Rules"
description: What to do.
---
Before everything.

## Overview

<table>
<tr><th>Requirement<th>L1<th>L2
<tr><td><a href="#choose-a-tool">Choose a tool</a>
  <td> <td>✓
</table>

### Choose a tool

You MUST choose.

### Platform

<table>
<tr><th>Requirement<th>Description<th>L1<th>L2

<tr id="exists"><td>Exists <a href="#exists">🔗</a><td>

It MUST exist.

#### Process

It SHOULD be written down.

<td>✓<td>✓
<tr id="hosted">
<td>Hosted
<td>

It runs elsewhere.

<td> <td>✓
</table>

After the table.
""")


class Pages(unittest.TestCase):
    def test_an_asvs_row_becomes_a_requirement_with_its_level_and_the_text_around_the_table_stays_with_the_section(self):
        section = tool.convert_page(*ASVS, "asvs")["groups"][0]
        self.assertEqual(" ".join(section["parts"][0]["prose"].split()), "About doors. Note: windows too.")
        control = section["controls"][0]
        self.assertEqual(control["id"], "v1.1.1")
        self.assertEqual(control["parts"][0]["prose"], "Verify that the door | gate closes.")
        self.assertEqual(next(p["value"] for p in control["props"] if p["name"] == "level"), "2")

    def test_a_slsa_row_becomes_a_requirement_with_its_levels_keywords_and_inner_headings(self):
        controls = tool.convert_page(*SLSA, "slsa")["controls"]

        def values(identifier, name):
            control = next(c for c in controls if c["id"] == f"build-rules.{identifier}")
            return [p["value"] for p in control.get("props", []) if p["name"] == name]

        self.assertEqual([c["title"] for c in controls if c["class"] == "requirement"], ["Choose a tool", "Exists", "Hosted"])
        self.assertEqual(values("choose-a-tool", "level"), ["build-l2"])
        self.assertEqual(values("exists", "level"), ["build-l1", "build-l2"])
        self.assertEqual(values("exists", "keyword"), ["MUST", "SHOULD"])
        self.assertEqual(values("hosted", "level"), ["build-l2"])
        platform = next(c for c in controls if c["title"] == "Platform")
        self.assertEqual(platform["parts"][-1]["prose"], "After the table.")

    def test_a_word_that_is_lost_added_or_changed_stops_the_conversion(self):
        group = tool.convert_page(*ASVS, "asvs")
        for text in (ASVS[1].replace("windows", "windows and gates"), ASVS[1].replace("windows", "chimneys")):
            with self.assertRaises(Failure):
                tool.check_words(ASVS[0], text, group, "asvs")

    def test_words_in_another_order_stop_the_conversion(self):
        group = tool.convert_page(*ASVS, "asvs")
        with self.assertRaisesRegex(Failure, "not in the source"):
            tool.check_words(ASVS[0], ASVS[1].replace("locks matter", "matter locks"), group, "asvs")

    def test_a_row_without_its_levels_stops_the_conversion(self):
        text = SLSA[1].replace("<td> <td>✓\n</table>\n\nAfter", "</table>\n\nAfter")
        with self.assertRaises(Failure):
            tool.convert_page(SLSA[0], text, "slsa")

    def test_a_level_that_differs_from_the_published_data_stops_the_conversion(self):
        groups = [tool.convert_page(*ASVS, "asvs")]

        def data(level):
            item = {"Shortcode": "V1.1.1", "Description": "Verify that the door | gate closes.", "L": level}
            return json.dumps({"Requirements": [{"Shortcode": "V1", "Items": [{"Shortcode": "V1.1", "Items": [item]}]}]})

        tool.check_against_data(groups, data("2"))
        with self.assertRaises(Failure):
            tool.check_against_data(groups, data("3"))


class Sources(unittest.TestCase):
    def test_a_source_that_was_changed_by_hand_stops_the_conversion(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "slsa"
            shutil.copytree(ROOT / "sources/slsa", folder)
            facts = json.loads((folder / "source.json").read_text(encoding="utf-8"))
            tool.build("slsa", facts, folder)
            page = folder / "tracks.md"
            page.write_text(page.read_text(encoding="utf-8") + " ", encoding="utf-8")
            with self.assertRaisesRegex(Failure, r"tracks\.md"):
                tool.build("slsa", facts, folder)


if __name__ == "__main__":
    unittest.main()
