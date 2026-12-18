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

PAGES = {
    "01.index.md": "# Lamp Coding Standard\n\nRules for lamps.\n",
    "02.front-matter/1.index.md": "# Front Matter\n\n## Levels\n\nL1 first.\n",
    "02.front-matter/2.scope.md": "---\ntags: \n - front-matter\n---\n# Scope\n\nAll lamps.\n",
    "03.rules/1.index.md": "# Rules\n\n-   [Rule 01. Light (LGT)](/lgt)\n",
    "03.rules/2.light-lgt/1.index.md": "# Light (LGT)\n\n-   [LGT30-C. Switch the lamp off](/lgt30-c)\n",
    "03.rules/2.light-lgt/2.lgt30-c.md": """---
tags:
 - rule
 - cwe-404
---
# LGT30-C. Switch the lamp off

A lamp left on wastes power.

## Noncompliant Code Example

::code-block{quality="bad"}
``` c
# define ON 1
lamp(ON);
```
::

## Compliant Solution

``` c
lamp(OFF);
```

## Risk Assessment

|  |  |  |  |  |  |  |
| --- | --- | --- | --- | --- | --- | --- |
| Rule | Severity | Likelihood | Detectable | Repairable | Priority | Level |
| LGT30-C | High | Likely | Yes | Yes | <span style="color: #e74c3c;">**P27**</span> | <span style="color: #e74c3c;">**L1**</span> |

### Notes

None.
""",
    "03.rules/2.light-lgt/3.lgt31-c.md": """# LGT31-C. Dust the lamp

Dust it.

## Risk Assessment

<table><tr><th>Rule</th><th>Severity</th><th>Likelihood</th><th>Remediation Cost</th><th>Priority</th><th>Level</th></tr>
<tr><td>LGT31-C</td><td>Low</td><td>Unlikely</td><td>High</td><td>P1</td><td>L3</td></tr></table>
""",
    "03.rules/2.light-lgt/4.lgt32-c.md": "---\ntags: \n - rule\n - deprecated\n---\n# LGT32-C. Old rule\n\nDeprecated\n",
    "04.recommendations/1.index.md": "# Recommendations\n",
    "04.recommendations/2.light-lgt/1.index.md": "# Light (LGT)\n",
    "04.recommendations/2.light-lgt/2.lgt00-c.md": "# LGT00-C. Prefer warm light\n\nWarm.\n",
}


def lamp(folder: Path, pages: dict = PAGES) -> None:
    source = folder / "sources" / "lamp"
    for path, text in pages.items():
        (source / path).parent.mkdir(parents=True, exist_ok=True)
        (source / path).write_text(text, encoding="utf-8")
    facts = {
        "kind": "sei-cert", "uuid": "00000000-0000-5000-8000-000000000000", "title": "Lamp", "version": "1",
        "modified": "2026-01-01", "url": "https://example.org/lamp", "repository": "", "commit": "abc", "folder": "content",
        "leave-out": ["05.admin"], "prefix": "lamp", "licence": "https://example.org/licence", "remarks": "A lamp.",
        "sha256": {path: hashlib.sha256(text.encode()).hexdigest() for path, text in pages.items()},
    }
    (source / "source.json").write_text(json.dumps(facts), encoding="utf-8")


def walk(value: dict):
    for child in [*value.get("controls", []), *value.get("groups", [])]:
        yield child
        yield from walk(child)


class SeiCert(unittest.TestCase):
    def build(self, pages: dict = PAGES) -> tuple[dict, Path]:
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        lamp(work, pages)
        tool.run(work, "build", [])
        return json.loads((work / "catalogs" / "lamp" / "catalog.json").read_text(encoding="utf-8")), work

    def test_rules_are_controls_with_their_risk_assessment(self):
        catalog, _ = self.build()
        found = {item["id"]: item for item in walk(catalog["catalog"])}
        rule = found["lgt30-c"]
        self.assertEqual(rule["class"], "rule")
        self.assertEqual(rule["title"], "Switch the lamp off")
        props = {prop["name"]: prop["value"] for prop in rule["props"]}
        self.assertEqual(props["label"], "LGT30-C")
        self.assertEqual((props["severity"], props["priority"], props["level"]), ("High", "P27", "L1"))
        self.assertEqual([prop["value"] for prop in rule["props"] if prop["name"] == "tag"], ["rule", "cwe-404"])
        names = [part["name"] for part in rule["parts"]]
        self.assertEqual(names, ["statement", "noncompliant-code-example", "compliant-solution", "risk-assessment"])
        self.assertIn("# define ON 1", rule["parts"][1]["prose"])
        self.assertEqual(rule["parts"][3]["parts"][0]["title"], "Notes")
        html = {prop["name"]: prop["value"] for prop in found["lgt31-c"]["props"]}
        self.assertEqual((html["remediation-cost"], html["level"]), ("High", "L3"))
        self.assertEqual(found["lgt00-c"]["class"], "recommendation")
        self.assertEqual(found["lamp-front-matter-scope"]["class"], "page")
        self.assertEqual(found["lamp-rules-light-lgt"]["class"], "rules")

    def test_profiles_are_the_conformance_levels(self):
        _, work = self.build()
        ids = {}
        for level in ("l1-conforming", "l2-conforming", "fully-conforming"):
            profile = json.loads((work / "profiles" / f"lamp-{level}" / "profile.json").read_text(encoding="utf-8"))
            ids[level] = profile["profile"]["imports"][0]["include-controls"][0]["with-ids"]
        self.assertEqual(ids, {"l1-conforming": ["lgt30-c"], "l2-conforming": ["lgt30-c"], "fully-conforming": ["lgt30-c", "lgt31-c"]})

    def test_a_changed_page_fails(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        lamp(work)
        (work / "sources" / "lamp" / "03.rules" / "2.light-lgt" / "3.lgt31-c.md").write_text("# LGT31-C. Dust\n", encoding="utf-8")
        with self.assertRaisesRegex(Failure, "SHA-256"):
            tool.run(work, "build", [])

    def test_twice_the_same_rule_fails(self):
        pages = {**PAGES, "04.recommendations/2.light-lgt/3.again.md": "# LGT30-C. Switch the lamp off\n"}
        with self.assertRaisesRegex(Failure, "used twice"):
            self.build(pages)


if __name__ == "__main__":
    unittest.main()
