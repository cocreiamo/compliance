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

# REUSE-IgnoreStart: test pages that carry an SPDX licence line, as the SPDX model does.
LAMP = "SPDX-License-Identifier: Community-Spec-1.0\n\n# Lamp\n\n## Summary\n\nThe lamp profile.\n\n## Description\n\nAbout lamps.\n\n## Metadata\n\n- id: https://example.org/Lamp\n- name: Lamp\n"
BULB = ("SPDX-License-Identifier: Community-Spec-1.0\n\n# Bulb\n\n## Summary\n\nA bulb.\n\n## Description\n\nIt glows.\n\n"
        "## Metadata\n\n- name: Bulb\n- SubclassOf:  Glass\n\n## Properties\n\n- watts\n  - type: xsd:integer\n")
# REUSE-IgnoreEnd
SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#", "title": "Lamp", "$comment": "Under a licence.", "type": "object",
    "required": ["bulb"], "properties": {"bulb": {"$ref": "#/definitions/bulb"}, "on": {"type": "boolean", "title": "On", "description": "Lit or not."}},
    "definitions": {"bulb": {"type": "string", "title": "Bulb", "description": "The kind of bulb.", "enum": ["led", "halogen"],
                             "meta:enum": {"led": "A diode."}}},
}


class Repository(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def save(self, name, files, **facts):
        folder = self.root / "sources" / name
        for file, content in files.items():
            (folder / file).parent.mkdir(parents=True, exist_ok=True)
            (folder / file).write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
        digest = {f: hashlib.sha256(c.encode("utf-8") if isinstance(c, str) else c).hexdigest() for f, c in files.items()}
        facts = {"title": "Lamps", "version": "1", "modified": "2026-01-01", "url": "https://example.org/", "commit": "abc",
                 "licence": "https://example.org/licence", "remarks": "Lamps.", "sha256": digest, **facts}
        (folder / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def catalog(self, name):
        tool.run(self.root, "build", [])
        return json.loads((self.root / "catalogs" / name / "catalog.json").read_text(encoding="utf-8"))["catalog"]

    def test_an_spdx_element_has_its_summary_metadata_and_sections(self):
        self.save("lamp-model", {"Lamp/Lamp.md": LAMP, "Lamp/Classes/Bulb.md": BULB}, kind="spdx-model")
        profile = self.catalog("lamp-model")["groups"][0]
        self.assertEqual((profile["id"], profile["title"]), ("spdx-lamp", "Lamp"))
        bulb = profile["groups"][0]["controls"][0]
        self.assertEqual(bulb["id"], "spdx-lamp-class-bulb")
        self.assertIn({"name": "SubclassOf", "ns": "https://github.com/cocreiamo/compliance/ns", "value": "Glass"}, bulb["props"])
        self.assertEqual([p["name"] for p in bulb["parts"]], ["statement", "guidance", "properties"])
        self.assertEqual(bulb["parts"][2]["prose"], "- watts\n  - type: xsd:integer")

    def test_an_spdx_page_that_loses_words_stops_the_build(self):
        self.save("lamp-model", {"Lamp/Lamp.md": LAMP + "\nloose words\n"}, kind="spdx-model")
        with self.assertRaisesRegex(Failure, "Metadata that is not"):
            tool.run(self.root, "build", [])

    def test_a_schema_field_keeps_its_words_and_links_to_its_definition(self):
        self.save("lamp-schema", {"lamp.schema.json": json.dumps(SCHEMA)}, kind="json-schema", file="lamp.schema.json", prefix="lamp", root="lamp")
        document, definitions = self.catalog("lamp-schema")["groups"]
        root = document["controls"][0]
        bulb_field = next(p for p in root["parts"] if p.get("title") == "bulb")
        self.assertEqual(bulb_field["links"], [{"href": "#lamp-bulb", "rel": "reference"}])
        self.assertIn({"name": "required", "ns": "https://github.com/cocreiamo/compliance/ns", "value": "true"}, bulb_field["props"])
        bulb = definitions["controls"][0]
        self.assertEqual(bulb["parts"][0]["prose"], "The kind of bulb.")
        self.assertEqual([(p["title"], p["prose"]) for p in bulb["parts"][1:]], [("led", "A diode.")])
        self.assertIn({"name": "allowed-value", "ns": "https://github.com/cocreiamo/compliance/ns", "value": "halogen"}, bulb["props"])

    def test_a_schema_keyword_the_reader_does_not_know_stops_the_build(self):
        odd = {**SCHEMA, "properties": {"on": {"type": "boolean", "patternProperties": {}}}}
        self.save("lamp-schema", {"lamp.schema.json": json.dumps(odd)}, kind="json-schema", file="lamp.schema.json", prefix="lamp", root="lamp")
        with self.assertRaisesRegex(Failure, "does not know"):
            tool.run(self.root, "build", [])

    def test_a_byte_order_mark_is_not_part_of_a_markdown_page(self):
        page = "﻿# Lamp\n\n## Light\n\nThe lamp MUST glow.\n"
        self.save("lamp-spec", {"lamp.md": page.encode("utf-8")}, kind="spec-markdown", pages=["lamp"], uuid="00000000-0000-5000-8000-000000000000")
        self.assertEqual(self.catalog("lamp-spec")["groups"][0]["title"], "Lamp")


if __name__ == "__main__":
    unittest.main()
