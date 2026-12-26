"""Run: python3 -m unittest discover tests

A reader says which kinds of text it reads, and build.py finds it: no list of readers is kept by hand.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build  # noqa: E402
from common import Failure  # noqa: E402

READER = 'READS = ({kinds},)\n\n\ndef fetch(name, facts, folder): ...\n\n\ndef build(name, facts, folder): ...\n\n\ndef summary(catalog): ...\n'


class AFolderOfReaders(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        # The names are of this test alone: a module is loaded once, under its name.
        self.addCleanup(lambda: [sys.modules.pop(name, None) for name in ("lamps_reader", "bulbs_reader", "lamps_helper", "half_reader")])

    def put(self, name: str, content: str) -> None:
        (self.folder / f"{name}.py").write_text(content, encoding="utf-8")

    def test_a_reader_is_found_by_the_kinds_it_declares(self):
        self.put("lamps_reader", READER.format(kinds='"lamps", "lanterns"'))
        self.put("bulbs_reader", READER.format(kinds='"bulbs"'))
        self.put("lamps_helper", "def words(value): ...\n")
        found = build.readers(self.folder)
        self.assertEqual({kind: reader.__name__ for kind, reader in found.items()},
                         {"lamps": "lamps_reader", "lanterns": "lamps_reader", "bulbs": "bulbs_reader"})

    def test_two_readers_of_one_kind_are_refused(self):
        self.put("lamps_reader", READER.format(kinds='"lamps"'))
        self.put("bulbs_reader", READER.format(kinds='"bulbs", "lamps"'))
        with self.assertRaisesRegex(Failure, "lamps.*bulbs_reader.*lamps_reader"):
            build.readers(self.folder)

    def test_a_reader_that_cannot_fetch_build_and_summarise_is_refused(self):
        self.put("half_reader", 'READS = ("half",)\n\n\ndef build(name, facts, folder): ...\n')
        with self.assertRaisesRegex(Failure, "half_reader.*fetch"):
            build.readers(self.folder)


class TheReadersOfThisRepository(unittest.TestCase):
    def test_every_kind_that_a_catalog_names_has_a_reader(self):
        found = build.readers()
        for register in sorted((ROOT / "sources").glob("*/source.json")):
            kind = json.loads(register.read_text(encoding="utf-8"))["kind"]
            self.assertIn(kind, found, f"{register.parent.name}: no reader of {kind}")

    def test_a_reader_is_a_file_of_tools_that_declares_what_it_reads(self):
        for kind, reader in build.readers().items():
            self.assertEqual(Path(reader.__file__).parent, ROOT / "tools", kind)
            self.assertIn(kind, reader.READS)

    def test_an_unknown_kind_is_refused_with_the_name_of_the_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            register = Path(folder) / "sources" / "lamps" / "source.json"
            register.parent.mkdir(parents=True)
            register.write_text(json.dumps({"kind": "candles"}), encoding="utf-8")
            with self.assertRaisesRegex(Failure, "lamps: unknown kind 'candles'"):
                build.run(Path(folder), "check", [])


if __name__ == "__main__":
    unittest.main()
