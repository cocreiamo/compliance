"""Run: python3 -m unittest discover tests

REUSE.toml and the table of the catalogs are written from what each source.json says. These tests play a small
repository: two catalogs, one with a profile, and one copy of somebody else's catalog.
"""

import json
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import derived  # noqa: E402
from common import Failure  # noqa: E402

LAMPS = {
    "kind": "eur-lex",
    "readme": {"text": "[Lamps Act](https://example.org/lamps)", "source": "consolidated text of 2026"},
    "rights": {
        "reason": "Laws on lamps: the text is the Union's; a catalog quotes it in an arrangement of ours.",
        "sources": {"copyright": ["European Union"], "licence": "LicenseRef-EUR-Lex"},
        "catalog": {"copyright": ["European Union", "2026 Us (arrangement as OSCAL)"], "licence": "LicenseRef-EUR-Lex AND LicenseRef-Cocreiamo"},
    },
}
BULBS = {
    "kind": "asvs",
    "readme": {"text": "[Bulbs 1.0](https://example.org/bulbs), with the official profile Level 1", "source": "Markdown at a fixed commit"},
    "rights": {
        "reason": 'Bulbs: under CC BY-SA 4.0, "and so" is its OSCAL version.',
        "sources": {"copyright": ["The Bulbs Project", "2026 Us (conversion to OSCAL)"], "licence": "CC-BY-SA-4.0"},
        "catalog": {"copyright": ["The Bulbs Project", "2026 Us (conversion to OSCAL)"], "licence": "CC-BY-SA-4.0"},
    },
}
COPIES = {"nist-lamps": {"reason": "A copy of what NIST publishes, kept as it is.", "copyright": ["NIST"], "licence": "CC0-1.0"}}


class ASmallRepository(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.put("sources/lamps/source.json", LAMPS)
        self.put("sources/bulbs/source.json", BULBS)
        self.put("profiles/bulbs-level-1/profile.json", {"profile": {"imports": [{"href": "../../catalogs/bulbs/catalog.json"}]}})
        self.put("third_party/rights.json", COPIES)
        (self.root / "third_party" / "nist-lamps").mkdir()

    def put(self, path: str, value: dict) -> None:
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(json.dumps(value), encoding="utf-8")

    def annotations(self) -> list[dict]:
        return tomllib.loads(derived.reuse(self.root))["annotations"]


class TheLicences(ASmallRepository):
    def test_what_is_not_named_is_ours_and_a_licence_written_in_a_file_adds_to_it(self):
        first = self.annotations()[0]
        self.assertEqual((first["path"], first["precedence"], first["SPDX-License-Identifier"]), ("**", "aggregate", "LicenseRef-Cocreiamo"))

    def test_each_catalog_gets_the_licence_and_the_copyright_that_its_source_json_names(self):
        by_path = {path: each for each in self.annotations()[1:] for path in each["path"]}
        self.assertEqual(by_path["sources/lamps/**"]["SPDX-License-Identifier"], "LicenseRef-EUR-Lex")
        self.assertEqual(by_path["sources/lamps/**"]["SPDX-FileCopyrightText"], ["European Union"])
        self.assertEqual(by_path["catalogs/lamps/**"]["SPDX-License-Identifier"], "LicenseRef-EUR-Lex AND LicenseRef-Cocreiamo")
        self.assertEqual(by_path["catalogs/lamps/**"]["SPDX-FileCopyrightText"], ["European Union", "2026 Us (arrangement as OSCAL)"])
        self.assertEqual(by_path["sources/bulbs/**"]["SPDX-License-Identifier"], "CC-BY-SA-4.0")

    def test_a_profile_has_the_licence_of_the_catalog_it_imports(self):
        by_path = {path: each for each in self.annotations()[1:] for path in each["path"]}
        self.assertIs(by_path["profiles/bulbs-level-1/**"], by_path["catalogs/bulbs/**"])

    def test_a_copy_of_others_gets_what_third_party_names(self):
        by_path = {path: each for each in self.annotations()[1:] for path in each["path"]}
        self.assertEqual(by_path["third_party/nist-lamps/**"]["SPDX-License-Identifier"], "CC0-1.0")
        self.assertEqual(by_path["third_party/nist-lamps/**"]["SPDX-FileCopyrightText"], ["NIST"])

    def test_every_named_path_is_one_whole_folder_and_wins_over_what_a_file_says(self):
        for each in self.annotations()[1:]:
            self.assertEqual(each["precedence"], "override")
            for path in each["path"]:
                self.assertRegex(path, r"^(sources|catalogs|profiles|third_party)/[a-z0-9.-]+/\*\*$")

    def test_no_folder_is_named_twice(self):
        paths = [path for each in self.annotations()[1:] for path in each["path"]]
        self.assertEqual(len(paths), len(set(paths)))
        self.assertEqual(len(paths), 6)

    def test_the_reason_stands_above_what_it_explains_even_with_quotes_in_it(self):
        text = derived.reuse(self.root)
        self.assertIn("# Laws on lamps: the text is the Union's; a catalog quotes it in an arrangement of ours.\n[[annotations]]\npath = [\n  \"sources/lamps/**\",\n]", text)
        self.assertIn('# Bulbs: under CC BY-SA 4.0, "and so" is its OSCAL version.\n', text)

    def test_the_same_sources_give_the_same_file(self):
        self.assertEqual(derived.reuse(self.root), derived.reuse(self.root))
        self.assertLess(derived.reuse(self.root).index("sources/bulbs/"), derived.reuse(self.root).index("sources/lamps/"))


class WhatIsMissing(ASmallRepository):
    def refused(self, pattern: str) -> None:
        with self.assertRaisesRegex(Failure, pattern):
            derived.reuse(self.root)

    def test_a_catalog_that_names_no_rights_is_refused_and_never_becomes_ours(self):
        self.put("sources/lamps/source.json", {key: value for key, value in LAMPS.items() if key != "rights"})
        self.refused(r"sources/lamps/source\.json: no \"rights\"")

    def test_rights_with_no_reason_no_licence_or_no_copyright_are_refused(self):
        for broken in (
            {**LAMPS["rights"], "reason": " "},
            {**LAMPS["rights"], "sources": {"copyright": ["European Union"]}},
            {**LAMPS["rights"], "catalog": {"copyright": [], "licence": "CC0-1.0"}},
            {**LAMPS["rights"], "catalog": {"copyright": "European Union", "licence": "CC0-1.0"}},
            {key: value for key, value in LAMPS["rights"].items() if key != "catalog"},
        ):
            with self.subTest(broken=broken):
                self.put("sources/lamps/source.json", {**LAMPS, "rights": broken})
                self.refused(r"sources/lamps/source\.json: ")

    def test_a_profile_of_a_catalog_that_is_not_here_is_refused(self):
        self.put("profiles/stray/profile.json", {"profile": {"imports": [{"href": "../../third_party/nist-lamps/catalog.json"}]}})
        self.refused(r"profiles/stray/profile\.json: ")

    def test_a_copy_that_third_party_does_not_name_is_refused(self):
        (self.root / "third_party" / "unnamed").mkdir()
        self.refused(r"third_party/rights\.json: no entry for unnamed")

    def test_an_entry_for_a_copy_that_is_not_there_is_refused(self):
        self.put("third_party/rights.json", {**COPIES, "gone": COPIES["nist-lamps"]})
        self.refused(r"third_party/rights\.json: gone is not a folder")


class TheTable(ASmallRepository):
    def test_a_row_for_each_catalog_in_the_order_of_their_names(self):
        rows = [line for line in derived.table(self.root).splitlines() if line.startswith("| `")]
        self.assertEqual(rows, [
            "| `bulbs` | [Bulbs 1.0](https://example.org/bulbs), with the official profile Level 1 | Markdown at a fixed commit |",
            "| `lamps` | [Lamps Act](https://example.org/lamps) | consolidated text of 2026 |",
        ])

    def test_a_catalog_with_no_row_or_a_row_that_would_break_the_table_is_refused(self):
        for broken in (None, {"text": "Lamps"}, {"text": "Lamps | Bulbs", "source": "x"}, {"text": "Lamps\nBulbs", "source": "x"}, {"text": "", "source": "x"}):
            with self.subTest(broken=broken):
                self.put("sources/lamps/source.json", {**LAMPS, "readme": broken})
                with self.assertRaisesRegex(Failure, r"sources/lamps/source\.json: "):
                    derived.table(self.root)


class WriteAndCheck(ASmallRepository):
    def test_check_fails_until_write_has_run_and_names_the_command(self):
        with self.assertRaisesRegex(Failure, r"REUSE\.toml.*catalogs/README\.md.*mise run write-derived"):
            derived.check(self.root)
        derived.write(self.root)
        derived.check(self.root)
        self.assertEqual((self.root / "REUSE.toml").read_text(encoding="utf-8"), derived.reuse(self.root))
        self.assertEqual((self.root / "catalogs" / "README.md").read_text(encoding="utf-8"), derived.table(self.root))

    def test_check_fails_when_a_source_json_changed_alone(self):
        derived.write(self.root)
        self.put("sources/lamps/source.json", {**LAMPS, "rights": {**LAMPS["rights"], "sources": {"copyright": ["European Union"], "licence": "CC0-1.0"}}})
        with self.assertRaisesRegex(Failure, r"REUSE\.toml is not what"):
            derived.check(self.root)

    def test_check_fails_when_a_written_file_was_edited_by_hand(self):
        derived.write(self.root)
        with (self.root / "catalogs" / "README.md").open("a", encoding="utf-8") as file:
            file.write("| `mine` | Mine | mine |\n")
        with self.assertRaisesRegex(Failure, r"catalogs/README\.md is not what"):
            derived.check(self.root)


if __name__ == "__main__":
    unittest.main()
