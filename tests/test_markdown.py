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

AIP = ("0131", """---
id: 131
state: approved
created: 2019-01-22
placement:
  category: operations
  order: 10
---

# Standard methods: Get

Before the guidance, when a < b and c > d.

## Guidance

APIs **must** provide a get method, and **should not** fail.

### Errors

See [errors][].

[errors]: ./0193.md
""")

CLOUDEVENTS = ("spec", """# Lamps - Version 1.0

## Abstract

What lamps are.

### id

- Constraints:
  - REQUIRED
  - MUST be a non-empty string

# Size Limits

Lamps SHOULD be small.
""")

CLIG = ("clig", """# Lamp Guidelines

A guide to lamps.

## Philosophy {#philosophy}

### Light first {#light-first}

Light&nbsp;matters.

## Guidelines {#guidelines}

Things to do.

### The Basics {#the-basics}

A few rules.

**Switch it off.**
Save power.

* at night

**Keep it clean.** Dust dims.

### Bulbs

**Use LEDs.**
""")

OPENFEATURE = ("01-lamps", """---
title: Lamps
description: How lamps work.
---

# 1. Lamps

## Overview

About lamps.

### 1.1. Switching

#### Requirement 1.1.1

> The `lamp` **MUST** switch on.

It clicks.

#### Condition 1.1.2

[![hardening](https://img.shields.io/static/v1?label=Status&message=hardening&color=yellow)](https://example.org/#hardening)

> The lamp has a [dimmer](./glossary.md#dimmer).

##### Conditional Requirement 1.1.2.1

> The dimmer **SHOULD** turn
> smoothly.
""")

OPENFEATURE_JSON = {"rules": [
    {"id": "Requirement 1.1.1", "content": "The `lamp` MUST switch on.", "RFC 2119 keyword": "MUST", "children": []},
    {"id": "Condition 1.1.2", "content": "The lamp has a dimmer.", "RFC 2119 keyword": None, "children": [
        {"id": "Conditional Requirement 1.1.2.1", "content": "The dimmer SHOULD turn smoothly.", "RFC 2119 keyword": "SHOULD", "children": []}]},
]}


class Pages(unittest.TestCase):
    def test_an_openfeature_requirement_is_a_control_and_a_condition_holds_its_conditional_requirements(self):
        group = tool.convert_page(*OPENFEATURE, "openfeature", "https://example.org/lamps.md")
        self.assertEqual((group["id"], group["title"]), ("lamps", "1. Lamps"))
        self.assertEqual(group["parts"][0]["prose"], "How lamps work.")
        overview, switching = group["groups"]
        self.assertEqual((overview["id"], switching["id"]), ("lamps.overview", "section-1.1"))
        requirement, condition = switching["controls"]
        self.assertEqual(requirement["id"], "requirement-1.1.1")
        self.assertEqual([p["value"] for p in requirement["props"]], ["Requirement 1.1.1", "MUST"])
        self.assertEqual([(p["name"], p["prose"]) for p in requirement["parts"]],
                         [("statement", "The `lamp` **MUST** switch on."), ("guidance", "It clicks.")])
        self.assertEqual(requirement["links"][0]["href"], "https://example.org/lamps.md#requirement-111")
        self.assertEqual([p["value"] for p in condition["props"]], ["Condition 1.1.2", "hardening"])
        self.assertEqual([p["name"] for p in condition["parts"]], ["status", "statement"])
        inner = condition["controls"][0]
        self.assertEqual((inner["id"], inner["parts"][0]["prose"]), ("conditional-requirement-1.1.2.1", "The dimmer **SHOULD** turn\nsmoothly."))
        tool.check_openfeature_data([group], json.dumps(OPENFEATURE_JSON))

    def test_an_openfeature_rule_that_differs_from_specification_json_stops_the_build(self):
        group = tool.convert_page(*OPENFEATURE, "openfeature")
        changed = json.loads(json.dumps(OPENFEATURE_JSON))
        changed["rules"][1]["children"][0]["RFC 2119 keyword"] = "MUST"
        with self.assertRaisesRegex(Failure, "specification.json"):
            tool.check_openfeature_data([group], json.dumps(changed))

    def test_a_conditional_requirement_under_another_condition_stops_the_conversion(self):
        with self.assertRaisesRegex(Failure, "no condition"):
            tool.convert_page(OPENFEATURE[0], OPENFEATURE[1].replace("Conditional Requirement 1.1.2.1", "Conditional Requirement 1.1.3.1"), "openfeature")

    def test_a_clig_guideline_is_the_paragraph_that_opens_in_bold_up_to_the_next(self):
        group = tool.convert_page(*CLIG, "clig", "https://example.org/")
        self.assertEqual([g["id"] for g in group["groups"]], ["clig-philosophy", "clig-guidelines"])
        principle = group["groups"][0]["controls"][0]
        self.assertEqual((principle["id"], principle["parts"][0]["prose"]), ("clig-light-first", "Light\xa0matters."))
        basics, bulbs = group["groups"][1]["groups"]
        self.assertEqual(basics["parts"][0]["prose"], "A few rules.")
        self.assertEqual([c["title"] for c in basics["controls"]], ["Switch it off.", "Keep it clean."])
        self.assertEqual(basics["controls"][0]["parts"][0]["prose"], "Save power.\n\n* at night")
        self.assertEqual(basics["controls"][1]["id"], "clig-the-basics.keep-it-clean")
        self.assertEqual(bulbs["links"][0]["href"], "https://example.org/#bulbs")
        self.assertNotIn("parts", bulbs["controls"][0])

    def test_a_cloudevents_document_has_a_control_for_each_section_with_its_bcp14_keywords(self):
        group = tool.convert_page(*CLOUDEVENTS, "cloudevents", "https://example.org/spec.md")
        self.assertEqual(group["title"], "Lamps - Version 1.0")
        self.assertEqual([c["id"] for c in group["controls"]], ["spec.abstract", "spec.id", "spec.size-limits"])
        self.assertEqual([p["value"] for p in group["controls"][1]["props"]], ["REQUIRED", "MUST"])
        self.assertEqual(group["controls"][1]["links"][0]["href"], "https://example.org/spec.md#id")

    def test_a_specification_names_its_anchors_itself_when_it_has_them(self):
        page = ("asyncapi", '# Lamps\n\nIntro.\n\n## <a name="definitionsLamp"></a>Lamp\n\nA lamp MUST glow.\n\n## Lamp\n\nAgain.\n')
        group = tool.convert_page(*page, "spec-markdown", "https://example.org/spec")
        self.assertEqual([c["id"] for c in group["controls"]], ["asyncapi.definitionsLamp", "asyncapi.lamp"])
        self.assertEqual(group["controls"][0]["title"], "Lamp")
        self.assertEqual(group["controls"][0]["links"][0]["href"], "https://example.org/spec#definitionsLamp")

    def test_an_mdx_page_takes_its_title_from_its_front_matter_and_keeps_its_tags(self):
        page = ("transports-lamp", '---\ntitle: Lamp\n---\n\n<div id="numbers" />\n\nA lamp.\n\n## Light\n\n<Note>\n  It **MUST** glow.\n</Note>\n')
        group = tool.convert_page(*page, "spec-markdown", "https://example.org/lamp")
        self.assertEqual((group["id"], group["title"]), ("transports-lamp", "Lamp"))
        self.assertEqual(group["parts"][0]["prose"], '<div id="numbers" />\n\nA lamp.')
        light = group["controls"][0]
        self.assertEqual((light["id"], light["props"][0]["value"]), ("transports-lamp.light", "MUST"))
        self.assertEqual(light["parts"][0]["prose"], "<Note>\n  It **MUST** glow.\n</Note>")

    def test_an_mdx_page_with_a_second_title_stops_the_conversion(self):
        with self.assertRaisesRegex(Failure, "title"):
            tool.convert_page("lamp", "---\ntitle: Lamp\n---\n# Lamp\n", "spec-markdown")

    def test_an_scvs_row_is_a_requirement_with_each_level_it_is_marked_for(self):
        page = ("0x10-V1-Inventory", "# V1: Inventory Requirements\n\n## Control Objective\n\nKnow your parts.\n\n"
                "## Verification Requirements\n\n| # | Description | L1 | L2 | L3 |\n| :---: | :--- | :---: | :---: | :---: |\n"
                "| **1.1** | Components are known | ✓ | ✓ | ✓ |\n| **1.5** | SBOMs are required | | ✓ | ✓ |\n")
        group = tool.convert_page(*page, "scvs")
        self.assertEqual(group["id"], "scvs-v1")
        self.assertEqual([c["id"] for c in group["controls"]], ["scvs-1.1", "scvs-1.5"])
        self.assertEqual([p["value"] for p in group["controls"][1]["props"] if p["name"] == "level"], ["2", "3"])
        with self.assertRaisesRegex(Failure, "no level"):
            tool.convert_page(page[0], page[1].replace("| | ✓ | ✓ |", "| | | |"), "scvs")

    def test_an_aip_is_a_group_with_a_control_for_each_section_and_its_bold_keywords(self):
        group = tool.convert_page(*AIP, "aip")
        self.assertEqual((group["id"], group["title"]), ("aip-131", "Standard methods: Get"))
        props = {p["name"]: p["value"] for p in group["props"]}
        self.assertEqual(props, {"label": "AIP-131", "state": "approved", "created": "2019-01-22", "category": "operations"})
        self.assertEqual(group["parts"][0]["prose"], "Before the guidance, when a < b and c > d.")
        self.assertEqual([c["id"] for c in group["controls"]], ["aip-131.guidance", "aip-131.errors"])
        self.assertEqual([p["value"] for p in group["controls"][0]["props"]], ["must", "should not"])
        self.assertNotIn("props", group["controls"][1])

    def test_an_aip_that_names_another_number_stops_the_conversion(self):
        with self.assertRaisesRegex(Failure, "says it is 131"):
            tool.convert_page("0132", AIP[1], "aip")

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

    def test_asvs_levels_hold_the_levels_below_and_slsa_levels_what_they_mark(self):
        def catalog(page, kind):
            return {"catalog": {"groups": [tool.convert_page(*page, kind)]}}

        facts = {"modified": "2025-05-30", "version": "5.0.0", "title": "ASVS", "kind": "asvs"}
        asvs = tool.profiles("owasp-asvs", facts, catalog(ASVS, "asvs"))
        self.assertEqual(sorted(asvs), ["owasp-asvs-level-1", "owasp-asvs-level-2", "owasp-asvs-level-3"])

        def ids(found, name):
            return found[name]["profile"]["imports"][0]["include-controls"][0]["with-ids"]

        self.assertEqual(ids(asvs, "owasp-asvs-level-1"), [])
        self.assertEqual(ids(asvs, "owasp-asvs-level-2"), ["v1.1.1"])
        slsa = tool.profiles("slsa", dict(facts, kind="slsa", title="SLSA"), catalog(SLSA, "slsa"))
        self.assertEqual(ids(slsa, "slsa-build-l1"), ["build-rules.exists"])
        self.assertEqual(ids(slsa, "slsa-build-l2"), ["build-rules.choose-a-tool", "build-rules.exists", "build-rules.hosted"])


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
