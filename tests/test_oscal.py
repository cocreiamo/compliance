"""Run: python3 -m unittest discover tests

tools/oscal.py, which says whether a catalog or a profile is valid OSCAL, and the two commands of tools/third_party.py
that took the place of compliance-trestle. CASES are a small catalog and a small profile, each broken in one way; they
were also given to `trestle validate` 5.2.2, the check before this one, and the pull request that removed trestle
records what it said of each.
"""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Callable, NamedTuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import oscal  # noqa: E402
import third_party  # noqa: E402

CATALOG_UUID = "0d6ee0a0-6a2c-4b5e-9a56-2d1f5f0a1c01"
PARTY_UUID = "0d6ee0a0-6a2c-4b5e-9a56-2d1f5f0a1c02"
RESOURCE_UUID = "0d6ee0a0-6a2c-4b5e-9a56-2d1f5f0a1c03"
PROFILE_UUID = "0d6ee0a0-6a2c-4b5e-9a56-2d1f5f0a1c04"
ABSENT_UUID = "0d6ee0a0-6a2c-4b5e-9a56-2d1f5f0a1c05"


def catalog() -> dict:
    """A small valid catalog that has one of each thing the cases break."""
    return {"catalog": {
        "uuid": CATALOG_UUID,
        "metadata": {
            "title": "Lamp Rules",
            "last-modified": "2026-01-02T03:04:05Z",
            "version": "1",
            "oscal-version": "1.1.2",
            "roles": [{"id": "maker", "title": "Maker"}],
            "parties": [{"uuid": PARTY_UUID, "type": "organization", "name": "Lamp Makers"}],
            "responsible-parties": [{"role-id": "maker", "party-uuids": [PARTY_UUID]}],
        },
        "params": [{"id": "lamp_prm_0", "label": "colour"}],
        "groups": [{
            "id": "light",
            "title": "Light",
            "params": [{"id": "light_prm_1", "label": "hours"}],
            "controls": [
                {
                    "id": "lamp-1",
                    "title": "Glow",
                    "params": [{"id": "lamp-1_prm_1", "label": "brightness"}],
                    "props": [{"name": "label", "value": "1"}],
                    "links": [{"href": f"#{RESOURCE_UUID}", "rel": "reference"}, {"href": "#lamp-2", "rel": "related"}],
                    "parts": [{"id": "lamp-1_smt", "name": "statement", "prose": "Lamps shall glow."}],
                },
                {
                    "id": "lamp-2",
                    "title": "Dim",
                    "params": [{"id": "lamp-2_prm_1", "label": "level"}],
                    "parts": [{"id": "lamp-2_smt", "name": "statement", "prose": "Lamps may dim."}],
                },
            ],
        }],
        "back-matter": {"resources": [{"uuid": RESOURCE_UUID, "title": "The lamp standard"}]},
    }}


def profile() -> dict:
    """A small valid profile of that catalog."""
    return {"profile": {
        "uuid": PROFILE_UUID,
        "metadata": {"title": "Bright Lamps", "last-modified": "2026-01-02T03:04:05Z", "version": "1", "oscal-version": "1.1.2"},
        "imports": [{"href": "../../catalogs/lamp/catalog.json", "include-controls": [{"with-ids": ["lamp-1"]}]}],
        "modify": {"set-parameters": [{"param-id": "lamp-1_prm_1", "values": ["high"]}]},
    }}


class Case(NamedTuple):
    name: str
    kind: str  # catalog or profile
    change: Callable[[dict], None]  # breaks the document, in place
    says: str | None  # words of the problem that tools/oscal.py reports, or None when it accepts the document


def at(*path):
    """The part of a document at a path of keys and places."""
    def reach(document):
        for step in path:
            document = document[step]
        return document
    return reach


METADATA = at("catalog", "metadata")
GROUP = at("catalog", "groups", 0)
FIRST = at("catalog", "groups", 0, "controls", 0)
SECOND = at("catalog", "groups", 0, "controls", 1)

CASES = [
    # What the schema of NIST states.
    Case("required-field-missing", "catalog", lambda d: METADATA(d).pop("title"), "$.catalog.metadata: 'title' is a required property"),
    Case("wrong-type-of-value", "catalog", lambda d: METADATA(d).update(title=7), "$.catalog.metadata.title: 7 is not of type 'string'"),
    Case("wrong-type-of-list", "catalog", lambda d: d["catalog"].update(groups={}), "$.catalog.groups: {} is not of type 'array'"),
    Case("unknown-property", "catalog", lambda d: FIRST(d).update(colour="red"), "'colour' was unexpected"),
    Case("unknown-top-level", "catalog", lambda d: d.update(catalogue=d.pop("catalog")), "neither a catalog nor a profile"),
    Case("date-time-without-timezone", "catalog", lambda d: METADATA(d).update({"last-modified": "2026-01-02T03:04:05"}), "$.catalog.metadata['last-modified']: "),
    Case("date-time-in-words", "catalog", lambda d: METADATA(d).update({"last-modified": "yesterday"}), "$.catalog.metadata['last-modified']: "),
    Case("date-time-not-in-calendar", "catalog", lambda d: METADATA(d).update({"last-modified": "2026-02-30T03:04:05Z"}), "$.catalog.metadata['last-modified']: "),
    Case("uuid-malformed", "catalog", lambda d: d["catalog"].update(uuid="not-a-uuid"), "$.catalog.uuid: 'not-a-uuid' does not match"),
    Case("id-with-a-space", "catalog", lambda d: FIRST(d).update(id="lamp 1"), r"controls[0].id: 'lamp 1' does not match '^(\p{L}|_)(\p{L}|\p{N}|[.\\-_])*$'"),
    Case("version-empty", "catalog", lambda d: METADATA(d).update(version=""), "$.catalog.metadata.version: '' does not match"),
    Case("list-empty", "catalog", lambda d: FIRST(d).update(props=[]), "controls[0].props: [] should be non-empty"),
    Case("property-without-value", "catalog", lambda d: FIRST(d)["props"][0].pop("value"), "props[0]: 'value' is a required property"),
    Case("part-without-name", "catalog", lambda d: FIRST(d)["parts"][0].pop("name"), "parts[0]: 'name' is a required property"),
    Case("not-json", "catalog", lambda d: None, "cannot be read as JSON"),  # the test writes half a file
    Case("oscal-version-missing", "catalog", lambda d: METADATA(d).pop("oscal-version"), "oscal-version is missing"),
    Case("oscal-version-unknown", "catalog", lambda d: METADATA(d).update({"oscal-version": "9.9.9"}), "declares OSCAL 9.9.9"),
    Case("profile-without-imports", "profile", lambda d: d["profile"].pop("imports"), "$.profile: 'imports' is a required property"),
    Case("profile-unknown-property", "profile", lambda d: d["profile"]["imports"][0].update(colour="red"), "'colour' was unexpected"),
    Case("profile-selects-no-id", "profile", lambda d: d["profile"]["imports"][0]["include-controls"][0].update({"with-ids": []}), "should be non-empty"),
    # What a schema cannot state, and the rules of tools/oscal.py do.
    Case("uuid-used-twice", "catalog", lambda d: d["catalog"]["back-matter"]["resources"][0].update(uuid=CATALOG_UUID), f"the uuid {CATALOG_UUID} is used more than once"),
    Case("parameter-id-in-two-controls", "catalog", lambda d: SECOND(d)["params"][0].update(id="lamp-1_prm_1"), "the parameter id lamp-1_prm_1 is used more than once"),
    Case("parameter-id-in-control-and-group", "catalog", lambda d: GROUP(d)["params"][0].update(id="lamp-1_prm_1"), "the parameter id lamp-1_prm_1 is used more than once"),
    Case("parameter-id-in-control-and-catalog", "catalog", lambda d: d["catalog"]["params"][0].update(id="lamp-1_prm_1"), "the parameter id lamp-1_prm_1 is used more than once"),
    Case("role-of-responsible-party-unknown", "catalog", lambda d: METADATA(d)["responsible-parties"][0].update({"role-id": "ghost"}), "the role-id ghost is not the id of a role"),
    Case("profile-sets-parameter-twice", "profile", lambda d: d["profile"]["modify"]["set-parameters"].append({"param-id": "lamp-1_prm_1", "values": ["low"]}), "set-parameters sets the parameter lamp-1_prm_1 more than once"),
    # What neither trestle validate nor tools/oscal.py checks: both accept these.
    Case("control-id-used-twice", "catalog", lambda d: SECOND(d).update(id="lamp-1"), None),
    Case("group-id-same-as-control-id", "catalog", lambda d: GROUP(d).update(id="lamp-1"), None),
    Case("part-id-used-twice", "catalog", lambda d: SECOND(d)["parts"][0].update(id="lamp-1_smt"), None),
    Case("link-to-missing-resource", "catalog", lambda d: FIRST(d)["links"][0].update(href=f"#{ABSENT_UUID}"), None),
    Case("link-to-missing-control", "catalog", lambda d: FIRST(d)["links"][1].update(href="#lamp-9"), None),
    Case("party-of-responsible-party-unknown", "catalog", lambda d: METADATA(d)["responsible-parties"][0].update({"party-uuids": [ABSENT_UUID]}), None),
    Case("profile-selects-missing-control", "profile", lambda d: d["profile"]["imports"][0]["include-controls"][0].update({"with-ids": ["lamp-9"]}), None),
    Case("profile-imports-missing-file", "profile", lambda d: d["profile"]["imports"][0].update(href="../../catalogs/lantern/catalog.json"), None),
    # Valid in the OSCAL 1.1.2 that the document declares. trestle refused it, since it read every document as OSCAL 1.2.
    Case("profile-combine-method-of-oscal-1.1", "profile", lambda d: d["profile"].update(merge={"combine": {"method": "merge"}, "as-is": True}), None),
]


def written(folder: Path, case: Case) -> Path:
    """The file of a case, in the folder its kind has in a repository of catalogs, beside the valid catalog."""
    path = folder / f"{case.kind}s" / case.name / f"{case.kind}.json"
    document = catalog() if case.kind == "catalog" else profile()
    case.change(document)
    text = json.dumps(document, indent=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text[: len(text) // 2] if case.name == "not-json" else text, encoding="utf-8")
    valid = folder / "catalogs" / "lamp" / "catalog.json"
    valid.parent.mkdir(parents=True, exist_ok=True)
    valid.write_text(json.dumps(catalog()), encoding="utf-8")
    return path


class ValidOscal(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_the_small_catalog_and_profile_are_valid(self):
        for kind, document in (("catalog", catalog()), ("profile", profile())):
            path = self.folder / f"{kind}.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            self.assertEqual(oscal.problems(path), [])

    def test_each_broken_document_is_refused_for_its_reason(self):
        for case in CASES:
            with self.subTest(case.name):
                found = oscal.problems(written(self.folder, case))
                if case.says is None:
                    self.assertEqual(found, [])
                else:
                    self.assertEqual(len(found), 1, found)
                    self.assertIn(case.says, found[0])

    def test_the_names_of_the_cases_differ(self):
        self.assertEqual(len({case.name for case in CASES}), len(CASES))

    def test_a_version_written_with_v_has_the_same_schema(self):
        document = catalog()
        document["catalog"]["metadata"]["oscal-version"] = "v1.1.2"
        path = self.folder / "catalog.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        self.assertEqual(oscal.problems(path), [])

    def test_a_document_is_checked_against_the_version_it_declares(self):
        """OSCAL 1.2 took `method` away from `combine`: the same profile is valid as 1.1.2 and not as 1.2.3."""
        document = profile()
        document["profile"]["merge"] = {"combine": {"method": "merge"}, "as-is": True}
        path = self.folder / "profile.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        self.assertEqual(oscal.problems(path), [])
        document["profile"]["metadata"]["oscal-version"] = "1.2.3"
        path.write_text(json.dumps(document), encoding="utf-8")
        self.assertIn("$.profile.merge", oscal.problems(path)[0])

    def test_a_letter_of_any_alphabet_may_start_an_id(self):
        r"""The schema writes the letters as \p{L}, which `re` does not know."""
        document = catalog()
        document["catalog"]["groups"][0]["id"] = "città-è"
        path = self.folder / "catalog.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        self.assertEqual(oscal.problems(path), [])
        document["catalog"]["groups"][0]["id"] = "1-città"
        path.write_text(json.dumps(document), encoding="utf-8")
        self.assertIn("groups[0].id", oscal.problems(path)[0])

    def test_many_problems_of_one_file_are_counted_not_all_printed(self):
        document = catalog()
        document["catalog"]["groups"][0]["controls"] = [{"id": f"lamp-{number}"} for number in range(9)]
        path = self.folder / "catalog.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        found = oscal.problems(path)
        self.assertEqual(len(found), oscal.SHOWN + 1)
        self.assertEqual(found[-1], "and 4 more")

    def test_every_catalog_and_profile_of_a_folder_is_found_and_named(self):
        cases = {case.name: case for case in CASES}
        written(self.folder, cases["required-field-missing"])
        written(self.folder, cases["profile-without-imports"])
        self.assertEqual([str(path.relative_to(self.folder)) for path in oscal.documents(self.folder)], [
            "catalogs/lamp/catalog.json", "catalogs/required-field-missing/catalog.json", "profiles/profile-without-imports/profile.json"])
        self.assertEqual(oscal.check(oscal.documents(self.folder), self.folder), [
            "catalogs/required-field-missing/catalog.json: $.catalog.metadata: 'title' is a required property",
            "profiles/profile-without-imports/profile.json: $.profile: 'imports' is a required property",
        ])


class ProfilesOfThirdParty(unittest.TestCase):
    """`tools/third_party.py profiles`: a profile selects only controls that the catalog it imports has."""

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.folder / "catalog.json").write_text(json.dumps(catalog()), encoding="utf-8")

    def selected(self, change: Callable[[dict], None] = lambda document: None) -> set[str]:
        document = profile()
        document["profile"]["imports"][0]["href"] = "catalog.json"
        del document["profile"]["modify"]
        change(document["profile"])
        path = self.folder / "profile.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return third_party.selected(path)

    def test_the_controls_listed_by_id(self):
        self.assertEqual(self.selected(), {"lamp-1"})
        self.assertEqual(self.selected(lambda p: p["imports"][0].update({"include-controls": [{"with-ids": ["lamp-1"]}, {"with-ids": ["lamp-2", "lamp-1"]}]})), {"lamp-1", "lamp-2"})

    def test_a_control_inside_a_control_is_found(self):
        nested = catalog()
        nested["catalog"]["groups"][0]["controls"][0]["controls"] = [{"id": "lamp-1.1", "title": "Glow more"}]
        (self.folder / "catalog.json").write_text(json.dumps(nested), encoding="utf-8")
        self.assertEqual(self.selected(lambda p: p["imports"][0]["include-controls"][0].update({"with-ids": ["lamp-1.1"]})), {"lamp-1.1"})

    def test_a_control_the_catalog_does_not_have(self):
        with self.assertRaisesRegex(third_party.Failure, "selects controls that catalog.json does not have: lamp-8, lamp-9"):
            self.selected(lambda p: p["imports"][0]["include-controls"][0].update({"with-ids": ["lamp-9", "lamp-1", "lamp-8"]}))

    def test_a_catalog_that_is_not_there(self):
        with self.assertRaisesRegex(third_party.Failure, "imports lantern.json, and there is no such file"):
            self.selected(lambda p: p["imports"][0].update(href="lantern.json"))

    def test_a_catalog_named_by_a_resource_of_the_back_matter(self):
        """As the baselines of NIST SP 800-53 name theirs."""
        def by_resource(links):
            def change(p):
                p["imports"][0]["href"] = f"#{RESOURCE_UUID}"
                p["back-matter"] = {"resources": [{"uuid": RESOURCE_UUID, "rlinks": links}]}
            return change

        json_link = {"href": "catalog.json", "media-type": "application/oscal.catalog+json"}
        self.assertEqual(self.selected(by_resource([{"href": "catalog.xml", "media-type": "application/oscal.catalog+xml"}, json_link])), {"lamp-1"})
        with self.assertRaisesRegex(third_party.Failure, "is not one resource of the back matter with one catalog in JSON"):
            self.selected(by_resource([{"href": "catalog.xml", "media-type": "application/oscal.catalog+xml"}]))
        with self.assertRaisesRegex(third_party.Failure, "is not one resource of the back matter with one catalog in JSON"):
            self.selected(lambda p: p["imports"][0].update(href=f"#{ABSENT_UUID}"))

    def test_another_way_to_select_and_a_change_of_controls_are_refused_not_guessed(self):
        for change in (
            lambda p: p["imports"][0].update({"include-all": {}}),
            lambda p: p["imports"][0].update({"exclude-controls": [{"with-ids": ["lamp-1"]}]}),
            lambda p: p["imports"][0]["include-controls"][0].update({"with-child-controls": "yes"}),
            lambda p: p["imports"][0].update({"include-controls": [{"matching": [{"pattern": "lamp-*"}]}]}),
            lambda p: p.update(modify={"set-parameters": [{"param-id": "lamp-1_prm_1", "values": ["high"]}]}),
        ):
            with self.assertRaisesRegex(third_party.Failure, "which this tool does not resolve"):
                self.selected(change)


class SchemasOfThirdParty(unittest.TestCase):
    """`tools/third_party.py check`: third_party/oscal/ holds the files that SCHEMAS pins, and no other."""

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.pinned = {"LICENSE.md": b"public", "1.1.2/oscal_catalog_schema.json": b"{}"}
        for name, content in self.pinned.items():
            (self.folder / name).parent.mkdir(parents=True, exist_ok=True)
            (self.folder / name).write_bytes(content)
        self.enterContext(unittest.mock.patch.object(third_party, "SCHEMAS", {name: hashlib.sha256(content).hexdigest() for name, content in self.pinned.items()}))

    def test_the_pinned_files(self):
        self.assertEqual(third_party.changed_schemas(self.folder), [])

    def test_a_changed_a_missing_and_an_added_file(self):
        (self.folder / "1.1.2/oscal_catalog_schema.json").write_bytes(b'{"type": "object"}')
        (self.folder / "LICENSE.md").unlink()
        (self.folder / "1.1.2/oscal_ssp_schema.json").write_bytes(b"{}")
        self.assertEqual(third_party.changed_schemas(self.folder), ["1.1.2/oscal_catalog_schema.json", "1.1.2/oscal_ssp_schema.json", "LICENSE.md"])

    def test_each_schema_has_an_address(self):
        self.assertEqual(third_party.schema_url("1.1.2/oscal_catalog_schema.json"), "https://github.com/usnistgov/OSCAL/releases/download/v1.1.2/oscal_catalog_schema.json")
        self.assertTrue(third_party.schema_url("LICENSE.md").endswith("/LICENSE.md"))


if __name__ == "__main__":
    unittest.main()
