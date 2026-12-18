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

MASVS = """metadata:
  title: Lamp Standard
  version: v1.0.0
groups:
- id: LAMP-LIGHT
  index: 1
  title: Light
  description: 'Lamps give light.

    Bright ones too.'
  controls:
  - id: LAMP-LIGHT-1
    statement: The lamp glows.
    description: No
"""

SAMM = {
    "maturity_levels/1.yml": "id: m1\nnumber: 1\ndescription: Ad hoc.\ntype: MaturityLevel\n",
    "business_functions/Design.yml": "model: X\nid: f1\nname: Design\ndescription: How lamps are designed.\ncolor: '#000'\nlogo: x\norder: 1\ntype: Function\n",
    "security_practices/D-Light.yml": "function: f1\nid: p1\nname: Light\nshortName: LI\nshortDescription: Light it.\nlongDescription: Light it well.\norder: 1\nassignee: x\nprogress: 1\ntype: Practice\n",
    "streams/D-LI-A.yml": "practice: p1\nid: s1\nname: Glow\nletter: A\ndescription: About glow.\norder: 1\ntype: Stream\n",
    "practice_levels/D-LI-1.yml": "practice: p1\nmaturityLevel: m1\nid: l1\nobjective: Some glow.\ntype: PracticeLevel\n",
    "activities/D-LI-1-A.yml": ("stream: s1\nlevel: l1\nid: a1\ntitle: Switch on\nbenefit: Light\nshortDescription: Teams switch on.\n"
                                "longDescription: Turn the knob.\nresults:\n- result1\nmetrics:\ncosts:\npersonnel:\nnotes: None\nrelatedActivities:\ntype: Activity\n"),
    "questions/D-LI-1-A.yml": "activity: a1\nanswerSet: x1\nid: q1\ntext: Do you switch on?\norder: 1\nquality:\n- The knob turns\ntype: Question\n",
    "answer_sets/A.yml": "id: x1\nvalues:\n- text: No\n  value: 0\n  weight: 1\n  order: 0\n- text: Yes\n  value: 1\n  weight: 1\n  order: 1\ntype: AnswerSet\n",
}

SCORECARD = """checks:
  Lamp-Lit:
    risk: High
    tags: light
    repos: GitHub, local
    short: Determines if the lamp is lit.
    description: |
      Risk: `High` (darkness)

      This check looks at the lamp.
    remediation:
      - >-
        Switch it
        on.
      - Keep it on.
"""

ATLAS = """format-version: 6.2.0
collection:
  name: LAMP
  version: '1.0'
matrix:
  id: LAMP-matrix
tactics:
  AML.TA0001:
    name: Darken
    description: The adversary darkens.
    references: []
    id: AML.TA0001
    object-type: tactic
  AML.TA0002:
    name: Break
    description: The adversary breaks.
    references: []
    attack-reference:
      id: TA0040
      url: https://example.org/TA0040/
    id: AML.TA0002
    object-type: tactic
techniques:
  AML.T0000:
    name: Cut the Wire
    description: Adversaries may cut the wire.[[pliers]]
    references:
    - id: pliers
      title: On pliers
      url: https://example.org/pliers
    platforms:
    - Cyber
    id: AML.T0000
    maturity: Feasible
    object-type: technique
  AML.T0000.000:
    name: 'Cut the Wire: Twice'
    description: No
    references: []
    platforms: []
    id: AML.T0000.000
    maturity: Realized
    object-type: technique
mitigations:
  AML.M0000:
    name: Hide the Wire
    description: Keep the wire out of reach.
    references: []
    lifecycle-phases:
    - Deployment
    categories:
    - Policy
    id: AML.M0000
    object-type: mitigation
case-studies: {}
entities: {}
software: {}
relationships:
  LAMP-matrix:
    sequences:
    - {source: LAMP-matrix, target: AML.TA0002, relationship-type: sequences, position: 1}
    - {source: LAMP-matrix, target: AML.TA0001, relationship-type: sequences, position: 2}
  AML.T0000:
    achieves:
    - {source: AML.T0000, target: AML.TA0001, relationship-type: achieves}
    - {source: AML.T0000, target: AML.TA0002, relationship-type: achieves}
  AML.T0000.000:
    achieves:
    - {source: AML.T0000.000, target: AML.TA0001, relationship-type: achieves}
    - {source: AML.T0000.000, target: AML.TA0002, relationship-type: achieves}
    specializes:
    - {source: AML.T0000.000, target: AML.T0000, relationship-type: specializes}
  AML.M0000:
    mitigates:
    - {source: AML.M0000, target: AML.T0000, relationship-type: mitigates, description: Bury it.}
"""


class Repository(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def save(self, name, kind, files, **facts):
        folder = self.root / "sources" / name
        for file, content in files.items():
            (folder / file).parent.mkdir(parents=True, exist_ok=True)
            (folder / file).write_text(content, encoding="utf-8")
        facts = {"kind": kind, "title": "Lamps", "version": "v1.0.0", "modified": "2026-01-01", "url": "https://example.org/",
                 "commit": "abc", "licence": "https://example.org/licence", "remarks": "Lamps.",
                 "sha256": {file: hashlib.sha256(content.encode("utf-8")).hexdigest() for file, content in files.items()}, **facts}
        (folder / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def groups(self, name):
        tool.run(self.root, "build", [])
        return json.loads((self.root / "catalogs" / name / "catalog.json").read_text(encoding="utf-8"))["catalog"]["groups"]

    def test_a_masvs_control_keeps_its_words_and_no_stays_a_word(self):
        self.save("lamp-masvs", "masvs", {"OWASP_MASVS.yaml": MASVS}, file="OWASP_MASVS.yaml")
        group = self.groups("lamp-masvs")[0]
        self.assertEqual((group["id"], group["title"]), ("lamp-light", "LAMP-LIGHT: Light"))
        self.assertEqual(group["parts"][0]["prose"], "Lamps give light.\nBright ones too.")
        control = group["controls"][0]
        self.assertEqual([p["prose"] for p in control["parts"]], ["The lamp glows.", "No"])

    def test_a_samm_activity_has_its_level_and_its_assessment(self):
        self.save("lamp-samm", "samm", SAMM)
        levels, design = self.groups("lamp-samm")
        self.assertEqual(levels["parts"][0]["prose"], "Ad hoc.")
        activity = design["groups"][0]["groups"][0]["controls"][0]
        self.assertEqual(activity["id"], "samm-d-li-1-a")
        self.assertIn({"name": "maturity-level", "ns": "https://github.com/cocreiamo/compliance/ns", "value": "1"}, activity["props"])
        assessment = activity["parts"][-1]
        self.assertEqual(assessment["prose"], "Do you switch on?")
        self.assertEqual([p["prose"] for p in assessment["parts"]], ["The knob turns", "No", "Yes"])

    def test_a_scorecard_check_has_its_risk_and_its_remediation(self):
        self.save("lamp-scorecard", "scorecard", {"checks.yaml": SCORECARD}, file="checks.yaml")
        check = self.groups("lamp-scorecard")[0]["controls"][0]
        self.assertEqual((check["id"], check["title"]), ("scorecard-lamp-lit", "Lamp-Lit"))
        self.assertIn({"name": "risk", "ns": "https://github.com/cocreiamo/compliance/ns", "value": "High"}, check["props"])
        statement, guidance, remediation = check["parts"]
        self.assertEqual(statement["prose"], "Determines if the lamp is lit.")
        self.assertEqual(guidance["prose"], "Risk: `High` (darkness)\n\nThis check looks at the lamp.")
        self.assertEqual([p["prose"] for p in remediation["parts"]], ["Switch it on.", "Keep it on."])

    def test_an_atlas_technique_sits_under_its_first_tactic_with_its_sub_techniques(self):
        self.save("lamp-atlas", "atlas", {"ATLAS.yaml": ATLAS}, file="ATLAS.yaml", version="1.0", **{"format-version": "6.2.0"})
        tool.run(self.root, "build", [])
        catalog = json.loads((self.root / "catalogs" / "lamp-atlas" / "catalog.json").read_text(encoding="utf-8"))["catalog"]
        brk, darken, mitigations = catalog["groups"]
        self.assertEqual((brk["id"], brk["title"], brk["parts"][0]["prose"]), ("aml.ta0002", "Break", "The adversary breaks."))
        self.assertEqual(darken["controls"], [])
        technique = brk["controls"][0]
        self.assertEqual((technique["id"], technique["parts"][0]["prose"]), ("aml.t0000", "Adversaries may cut the wire.[[pliers]]"))
        self.assertEqual([p["value"] for p in technique["props"] if p["name"] == "tactic"], ["AML.TA0002", "AML.TA0001"])
        self.assertEqual(technique["controls"][0]["parts"][0]["prose"], "No")
        resource = catalog["back-matter"]["resources"][0]
        self.assertEqual(resource["title"], "On pliers")
        self.assertIn({"href": f"#{resource['uuid']}", "rel": "reference", "text": "pliers"}, technique["links"])
        mitigation = mitigations["controls"][0]
        self.assertEqual([p["prose"] for p in mitigation["parts"]], ["Keep the wire out of reach.", "Bury it."])
        self.assertEqual(mitigation["parts"][1]["links"], [{"href": "#aml.t0000", "rel": "mitigates"}])

    def test_an_atlas_relationship_the_reader_does_not_know_stops_the_build(self):
        self.save("lamp-atlas", "atlas", {"ATLAS.yaml": ATLAS + "  AML.M0001:\n    blocks: []\n"}, file="ATLAS.yaml", version="1.0",
                  **{"format-version": "6.2.0"})
        with self.assertRaisesRegex(Failure, "relationships the reader does not know"):
            tool.run(self.root, "build", [])

    def test_a_field_the_reader_does_not_know_stops_the_build(self):
        files = dict(SAMM)
        files["streams/D-LI-A.yml"] += "colour: red\n"
        self.save("lamp-samm", "samm", files)
        with self.assertRaisesRegex(Failure, "fields the reader does not know"):
            tool.run(self.root, "build", [])


if __name__ == "__main__":
    unittest.main()
