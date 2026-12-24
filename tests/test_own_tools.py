"""Run: python3 -m unittest discover tests

A repository that keeps its catalogs elsewhere includes mise-tasks/ of this one and names none of its tools. These
tests play that repository: a folder with sources/ and catalogs/, and no Python, uv or pdftotext of its own.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import own_tools  # noqa: E402

# A mise that has nothing installed until it is asked to install: it writes down each call and what it was told.
FAKE_MISE = """#!/bin/sh
here=$(dirname "$0")
echo "$* | locked=${MISE_LOCKED:-} trusted=${MISE_TRUSTED_CONFIG_PATHS:-}" >> "$here/calls"
case "$3" in
  install) [ -e "$here/refuse" ] && { echo "checksum mismatch" >&2; exit 1; }; touch "$here/installed-$4";;
  which) for each in "$here"/installed-*; do [ -e "$each" ] && { echo "/tools/$4"; exit 0; }; done; echo "not installed" >&2; exit 1;;
esac
"""


class BringsItsTools(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bin = Path(folder.name)
        (self.bin / "mise").write_text(FAKE_MISE)
        (self.bin / "mise").chmod(stat.S_IRWXU)
        before = os.environ["PATH"]
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{before}"
        self.addCleanup(os.environ.__setitem__, "PATH", before)

    def calls(self) -> list[str]:
        return (self.bin / "calls").read_text().splitlines()

    def test_a_tool_that_is_missing_is_installed_from_the_lock_of_this_repository_only(self):
        self.assertEqual(own_tools.tool("pdftotext", "conda:poppler"), "/tools/pdftotext")
        which, install, again = self.calls()
        self.assertTrue(which.startswith(f"--cd {ROOT} which pdftotext | locked= "), which)
        self.assertTrue(install.startswith(f"--cd {ROOT} install conda:poppler | locked=1 "), install)
        self.assertTrue(again.startswith(f"--cd {ROOT} which pdftotext | locked= "), again)

    def test_mise_reads_this_repository_without_asking_a_person_to_trust_it(self):
        own_tools.tool("uv")
        self.assertTrue(all(call.endswith(str(ROOT)) for call in self.calls()), self.calls())

    def test_a_tool_that_is_there_is_not_installed_again(self):
        own_tools.tool("uv")
        own_tools.tool("uv")
        self.assertEqual([call.split(" | ")[0].split(" ", 2)[2] for call in self.calls()], ["which uv", "install uv", "which uv", "which uv"])

    def test_a_download_that_the_lock_refuses_ends_the_command_with_the_reason(self):
        (self.bin / "refuse").touch()
        with self.assertRaisesRegex(own_tools.Failure, "mise could not install uv, a tool of cocreiamo/compliance in .*\nchecksum mismatch"):
            own_tools.tool("uv")


class NeedsPdftotext(unittest.TestCase):
    def test_only_a_project_with_a_catalog_made_from_pdf_gets_pdftotext(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "sources" / "lamps" / "source.json"
            source.parent.mkdir(parents=True)
            source.write_text(json.dumps({"kind": "clig"}))
            self.assertFalse(own_tools.needs_pdftotext(Path(folder)))
            source.write_text(json.dumps({"kind": "pdf-clauses", "pdftotext": "24.02.0"}))
            self.assertTrue(own_tools.needs_pdftotext(Path(folder)))


@unittest.skipUnless(shutil.which("mise"), "mise is not here")
class AnotherRepository(unittest.TestCase):
    """The real commands, for a folder that holds one small catalog of this repository and no tool."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name)
        for part in ("sources", "catalogs"):
            shutil.copytree(ROOT / part / "clig", self.project / part / "clig")

    def task(self, name: str, *arguments: str) -> subprocess.CompletedProcess:
        # Only mise and the programs of the system: no Python, uv or package that a mise.toml brought.
        path = os.pathsep.join([str(Path(shutil.which("mise")).parent), "/usr/bin", "/bin"])
        kept = {name: value for name, value in os.environ.items() if name in ("HOME", "MISE_DATA_DIR", "MISE_CACHE_DIR", "MISE_CONFIG_DIR", "XDG_DATA_HOME", "XDG_CACHE_HOME", "UV_CACHE_DIR")}
        environment = {**kept, "PATH": path, "MISE_PROJECT_ROOT": str(self.project)}
        return subprocess.run([sys.executable, str(ROOT / "mise-tasks" / name), *arguments], cwd=self.project, env=environment, capture_output=True, text=True)

    def test_its_catalogs_are_checked_with_the_tools_of_this_repository(self):
        done = self.task("check/catalogs.py")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("clig: ", done.stdout)
        self.assertIn("1 catalogs and profiles are valid OSCAL", done.stdout)

    def test_a_catalog_changed_alone_fails_the_check(self):
        catalog = self.project / "catalogs" / "clig" / "catalog.json"
        catalog.write_text(catalog.read_text(encoding="utf-8").replace("the", "teh", 1), encoding="utf-8")
        done = self.task("check/catalogs.py")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("clig: the catalog is not what the source gives, run build", done.stderr)
        self.assertIn("check:catalogs: tools/build.py check failed, see above", done.stderr)

    def test_a_catalog_that_is_not_valid_oscal_fails_the_check(self):
        source = self.project / "sources" / "clig" / "source.json"
        shutil.rmtree(source.parent)
        catalog = self.project / "catalogs" / "clig" / "catalog.json"
        document = json.loads(catalog.read_text(encoding="utf-8"))
        del document["catalog"]["uuid"]
        catalog.write_text(json.dumps(document), encoding="utf-8")
        done = self.task("check/catalogs.py")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("catalogs/clig/catalog.json: $.catalog: 'uuid' is a required property", done.stderr)
        self.assertIn("check:catalogs: tools/oscal.py failed, see above", done.stderr)

    def test_a_repository_with_no_catalog_yet_passes_and_says_so(self):
        shutil.rmtree(self.project / "sources")
        shutil.rmtree(self.project / "catalogs")
        done = self.task("check/catalogs.py")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("yet: nothing to check", done.stdout)

    def test_catalogs_that_lost_their_sources_are_still_checked(self):
        shutil.rmtree(self.project / "sources")
        done = self.task("check/catalogs.py")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("1 catalogs and profiles are valid OSCAL", done.stdout)

    def test_its_catalogs_are_built_with_the_same_tools(self):
        catalog = self.project / "catalogs" / "clig" / "catalog.json"
        before = catalog.read_text(encoding="utf-8")
        catalog.unlink()
        done = self.task("catalog.py", "build", "clig")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(catalog.read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
