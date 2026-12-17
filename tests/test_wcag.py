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


def principle(number: int, name: str, inner: str) -> str:
    return (
        f'<section class="principle" id="p{number}"><div class="header-wrapper"><h2><bdi class="secno">{number}. </bdi>{name}</h2></div>'
        f"<p>Principle {number}.</p>{inner}</section>"
    )


def guideline(number: str, name: str, inner: str) -> str:
    return (
        f'<section class="guideline" id="g{number}"><div class="header-wrapper"><h3><bdi class="secno">Guideline {number} </bdi>{name}</h3></div>'
        f'<div class="doclinks"><a href="#">Understanding</a></div><p>Guideline {number}.</p>{inner}</section>'
    )


def criterion(number: str, slug: str, name: str, level: str, body: str, new: bool = False) -> str:
    return (
        f'<section id="{slug}" class="guideline"><div class="header-wrapper"><h4><bdi class="secno">Success Criterion {number} </bdi>{name}</h4></div>'
        f'<div class="doclinks"><a href="#">Understanding</a></div><p class="conformance-level">(Level {level})</p>'
        + ('<p class="change">New</p>' if new else "")
        + body + "</section>"
    )


BODIES = {
    "1.1.1": ('lamps', 'Lamps', 'A', '<p>Every <a href="#dfn-lamp">lamp</a> has a label.<dl><dt>Colour</dt><dd><p>White.</p></dd></dl>'
              '<div class="note" role="note"><div class="note-title marker"><span>Note</span></div><p>Not red.</p></div>'),
    "1.1.2": ('bright', 'Bright', 'AA', '<p>Lamps are bright.</p>'),
    "2.1.1": ('dim', 'Dim', 'AAA', '<p>Lamps can be dimmed.</p>'),
    "3.1.1": ('off', 'Off', 'A', '<p>Lamps turn off.</p>'),
    "4.1.1": ('on', 'On', 'AA', '<p>Lamps turn on.</p>'),
}

CONFORMANCE = (
    '<section id="conformance"><div class="header-wrapper"><h2><bdi class="secno">5. </bdi>Conformance</h2></div><p>This section.</p>'
    '<section id="conformance-reqs"><div class="header-wrapper"><h3><bdi class="secno">5.2 </bdi>Conformance Requirements</h3></div><p>All of these.</p>'
    + "".join(f'<section id="cc{n}"><div class="header-wrapper"><h4><bdi class="secno">5.2.{n} </bdi>Requirement {n}</h4></div><p>Requirement {n}.</p></section>' for n in range(1, 6))
    + "</section></section>"
)

GLOSSARY = (
    '<section id="glossary"><div class="header-wrapper"><h2><bdi class="secno">6. </bdi>Glossary</h2></div>'
    '<dl id="terms"><dt><dfn id="dfn-lamp">lamp</dfn></dt><dd><p>a thing that gives light</p>'
    '<aside class="example"><div class="marker">Example 1</div><p>A torch.</p></aside></dd></dl></section>'
)


def html(bodies=BODIES) -> str:
    def crit(number):
        return criterion(number, *bodies[number], new=number == "1.1.2")
    return (
        "<!DOCTYPE html><html><body>"
        + principle(1, "Seeing", guideline("1.1", "Lamps", crit("1.1.1") + crit("1.1.2")))
        + principle(2, "Using", guideline("2.1", "Dimmers", crit("2.1.1")))
        + principle(3, "Knowing", guideline("3.1", "Switches", crit("3.1.1")))
        + principle(4, "Lasting", guideline("4.1", "Bulbs", crit("4.1.1")))
        + CONFORMANCE + GLOSSARY + "</body></html>"
    )


def data(bodies=BODIES) -> str:
    principles = {}
    for number, (slug, name, level, body) in bodies.items():
        principles.setdefault(number[0], {}).setdefault(number[:3], []).append(
            {"id": slug, "num": number, "handle": name, "level": level, "content": body}
        )
    return json.dumps({
        "principles": [{"guidelines": [{"successcriteria": items} for items in guidelines.values()]} for guidelines in principles.values()],
        "terms": [{"id": "dfn-lamp", "name": "lamp", "definition": '<p>a thing that gives light</p><aside class="example"><div class="marker">Example 1</div><p>A torch.</p></aside>'}],
    })


class Repository(unittest.TestCase):
    """The tool on a small Recommendation in a temporary folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sources = self.root / "sources/wcag22"
        self.sources.mkdir(parents=True)
        self.save(html(), data())

    def save(self, page, json_text):
        (self.sources / "wcag22.html").write_text(page, encoding="utf-8")
        (self.sources / "wcag.json").write_text(json_text, encoding="utf-8")
        facts = {
            "kind": "wcag", "version": "2.2", "status": "Recommendation", "modified": "2024-12-12T00:00:00Z",
            "canonical": "https://example.org/wcag", "copyright": "Copyright W3C.", "normative": ["conformance", "glossary"],
            "html": {"file": "wcag22.html", "url": "https://example.org/wcag", "sha256": hashlib.sha256(page.encode()).hexdigest()},
            "json": {"file": "wcag.json", "url": "", "sha256": hashlib.sha256(json_text.encode()).hexdigest()},
        }
        (self.sources / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def catalog(self):
        return json.loads((self.root / "catalogs/wcag22/catalog.json").read_text(encoding="utf-8"))["catalog"]

    def controls(self):
        out = {}

        def walk(groups):
            for group in groups:
                out.update({control["id"]: control for control in group.get("controls", [])})
                walk(group.get("groups", []))

        walk(self.catalog()["groups"])
        return out

    def test_each_success_criterion_is_a_control_with_its_level(self):
        tool.run(self.root, "build", [])
        controls = self.controls()
        first = controls["wcag-1.1.1"]
        self.assertEqual(first["title"], "Lamps")
        self.assertEqual(first["props"], [{"name": "label", "value": "1.1.1"}, {"name": "level", "value": "A"}])
        statement = first["parts"][0]
        self.assertEqual(statement["prose"], "Every lamp has a label.")
        self.assertEqual([part["name"] for part in statement["parts"]], ["item", "note"])
        self.assertEqual(statement["parts"][0]["props"], [{"name": "label", "value": "Colour"}])
        self.assertIn({"name": "change", "value": "New"}, controls["wcag-1.1.2"]["props"])
        self.assertEqual(self.catalog()["groups"][0]["groups"][0]["title"], "Guideline 1.1 Lamps")
        self.assertEqual(controls["wcag-term-lamp"]["parts"][0]["parts"][0]["name"], "example")
        self.assertIn("wcag-5.2.3", controls)

    def test_the_profiles_are_the_conformance_levels(self):
        tool.run(self.root, "build", [])

        def ids(level):
            profile = json.loads((self.root / f"profiles/wcag22-level-{level}/profile.json").read_text(encoding="utf-8"))
            return profile["profile"]["imports"][0]["include-controls"][0]["with-ids"]

        requirements = ["wcag-5.2"] + [f"wcag-5.2.{n}" for n in range(1, 6)]
        self.assertEqual(ids("a"), requirements + ["wcag-1.1.1", "wcag-3.1.1"])
        self.assertEqual(ids("aa"), requirements + ["wcag-1.1.1", "wcag-1.1.2", "wcag-3.1.1", "wcag-4.1.1"])
        self.assertEqual(len(ids("aaa")), len(requirements) + 5)

    def test_a_word_not_in_wcag_json_stops_the_build(self):
        changed = dict(BODIES, **{"1.1.2": ("bright", "Bright", "AA", "<p>Lamps are very bright.</p>")})
        self.save(html(changed), data())
        with self.assertRaisesRegex(Failure, "1.1.2"):
            tool.run(self.root, "build", [])

    def test_a_level_not_in_wcag_json_stops_the_build(self):
        changed = dict(BODIES, **{"2.1.1": ("dim", "Dim", "AA", "<p>Lamps can be dimmed.</p>")})
        self.save(html(changed), data())
        with self.assertRaisesRegex(Failure, "level"):
            tool.run(self.root, "build", [])

    def test_check_fails_when_a_profile_was_edited(self):
        tool.run(self.root, "build", [])
        target = self.root / "profiles/wcag22-level-a/profile.json"
        target.write_text(target.read_text(encoding="utf-8").replace("wcag-3.1.1", "wcag-2.1.1"), encoding="utf-8")
        with self.assertRaisesRegex(Failure, "run build"):
            tool.run(self.root, "check", [])


if __name__ == "__main__":
    unittest.main()
