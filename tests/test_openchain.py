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

LAMP = """## Lamp Specification

## Contents

### 1 - Scope

- 2.1 - Light

# Introduction

Lamps give light.

## 1 - Scope

This document is about lamps.

## 2 - Requirements

### 2.1 - Light

The lamp shall glow.

#### Verification material(s):

- 2.1.1 - A lit lamp.
- 2.1.2 - A switch.

#### Rationale:

To see.

#### 3.1

**lamp**

**LMP**

a thing that glows
"""


class OpenChain(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def build(self, text):
        folder = self.root / "sources" / "lamp"
        folder.mkdir(parents=True)
        (folder / "lamp.md").write_text(text, encoding="utf-8")
        facts = {"kind": "openchain", "prefix": "lamp", "uuid": "00000000-0000-4000-8000-000000000000", "title": "Lamps",
                 "version": "1", "modified": "2026-01-01", "url": "https://example.org/", "commit": "abc",
                 "licence": "https://example.org/licence", "remarks": "Lamps.",
                 "sha256": {"lamp.md": hashlib.sha256(text.encode("utf-8")).hexdigest()}}
        (folder / "source.json").write_text(json.dumps(facts), encoding="utf-8")
        tool.run(self.root, "build", [])
        return json.loads((self.root / "catalogs" / "lamp" / "catalog.json").read_text(encoding="utf-8"))["catalog"]["groups"]

    def test_a_requirement_has_its_statement_materials_and_rationale(self):
        front, scope, requirements, term = self.build(LAMP)
        self.assertEqual([part.get("title") for part in front["parts"]], ["Lamp Specification", "Introduction"])
        self.assertEqual(scope["controls"][0]["id"], "lamp-1")
        light = requirements["controls"][0]
        self.assertEqual((light["id"], light["class"], light["title"]), ("lamp-2.1", "requirement", "Light"))
        statement, materials, rationale = light["parts"]
        self.assertEqual(statement["prose"], "The lamp shall glow.")
        self.assertEqual([(p["props"][0]["value"], p["prose"]) for p in materials["parts"]], [("2.1.1", "A lit lamp."), ("2.1.2", "A switch.")])
        self.assertEqual(rationale["prose"], "To see.")
        self.assertEqual(term["controls"][0]["title"], "lamp; LMP")

    def test_a_heading_it_does_not_know_stops_the_build(self):
        with self.assertRaisesRegex(Failure, "unnumbered heading"):
            self.build(LAMP.replace("#### Rationale:", "#### Notes:"))


if __name__ == "__main__":
    unittest.main()
