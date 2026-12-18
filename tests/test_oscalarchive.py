"""Run: python3 -m unittest discover tests"""

import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build as tool  # noqa: E402
from common import Failure  # noqa: E402

CATALOG = {"catalog": {"uuid": "6b1f2b4e-0000-4000-8000-000000000000", "metadata": {"title": "Lamps"}, "groups": [
    {"id": "L", "title": "Light", "controls": [{"id": "L-01", "class": "control", "title": "Glow", "parts": [
        {"id": "L-01_stm", "name": "statement", "prose": "The lamp glows.\n"}],
        "controls": [{"id": "L-01.1", "class": "question", "title": "Q1"}]}]}]}}


def archive(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zipped:
        for name, content in files.items():
            zipped.writestr(name, content)
    return out.getvalue()


class Archive(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def save(self, content: bytes, member: list[str]):
        folder = self.root / "sources" / "lamps"
        folder.mkdir(parents=True)
        (folder / "lamps.zip").write_bytes(content)
        facts = {"kind": "oscal-archive", "file": "lamps.zip", "member": member, "download": "https://example.org/lamps.zip",
                 "sha256": {"lamps.zip": hashlib.sha256(content).hexdigest()}}
        (folder / "source.json").write_text(json.dumps(facts), encoding="utf-8")

    def test_the_catalog_in_an_archive_inside_an_archive_is_kept_as_it_is(self):
        inner = archive({"lamps-catalog.json": json.dumps(CATALOG).encode()})
        self.save(archive({"bundle/inner.zip": inner, "other.txt": b"x"}), ["bundle/inner.zip", "lamps-catalog.json"])
        report = tool.run(self.root, "build", [])
        self.assertEqual(report, ["lamps: control 1, question 1, as its authors publish it"])
        written = json.loads((self.root / "catalogs" / "lamps" / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(written, CATALOG)
        self.assertEqual(tool.run(self.root, "check", []), report)

    def test_a_member_that_is_not_there_stops_the_build(self):
        self.save(archive({"a.json": json.dumps(CATALOG).encode()}), ["b.json"])
        with self.assertRaisesRegex(Failure, "b.json: not in the archive"):
            tool.run(self.root, "build", [])

    def test_a_changed_archive_stops_the_build(self):
        self.save(archive({"a.json": json.dumps(CATALOG).encode()}), ["a.json"])
        (self.root / "sources" / "lamps" / "lamps.zip").write_bytes(archive({"a.json": b"{}"}))
        with self.assertRaisesRegex(Failure, "SHA-256"):
            tool.run(self.root, "build", [])


if __name__ == "__main__":
    unittest.main()
