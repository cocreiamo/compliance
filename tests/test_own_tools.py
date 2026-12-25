"""Run: python3 -m unittest discover tests

A repository that keeps its catalogs elsewhere includes mise-tasks/ of this one and names none of its tools. These
tests play that repository: a folder with sources/ and catalogs/, the commands of the platform, and no Python, uv or
pdftotext of its own.
"""

import json
import os
import re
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

# A mise that writes down each call and the folder it was made in, and answers as the command `tool` of the platform:
# the path of the program on the output, or the reason on the errors.
FAKE_MISE = """#!/bin/sh
here=$(dirname "$0")
echo "$* | in $PWD" >> "$here/calls"
[ -e "$here/refuse" ] && { echo "mise could not install $4: checksum mismatch" >&2; exit 1; }
echo "/tools/$4"
"""


class AsksThePlatform(unittest.TestCase):
    """How a tool is found, installed and checked is the work of the platform, tested there. Here: that it is asked,
    for this repository, from the project, and that its answer is kept."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.bin = Path(folder.name).resolve() / "bin"
        self.project = Path(folder.name).resolve() / "project"
        self.bin.mkdir()
        self.project.mkdir()
        (self.bin / "mise").write_text(FAKE_MISE)
        (self.bin / "mise").chmod(stat.S_IRWXU)
        before = {name: os.environ.get(name) for name in ("PATH", "MISE_PROJECT_ROOT")}
        os.environ["PATH"] = f"{self.bin}{os.pathsep}{before['PATH']}"
        os.environ["MISE_PROJECT_ROOT"] = str(self.project)
        self.addCleanup(lambda: [os.environ.pop(name) if value is None else os.environ.__setitem__(name, value) for name, value in before.items()])

    def calls(self) -> list[str]:
        return (self.bin / "calls").read_text().splitlines()

    def test_a_program_is_asked_of_the_platform_with_the_folder_of_this_repository(self):
        self.assertEqual(own_tools.tool("uv"), "/tools/uv")
        self.assertEqual(self.calls(), [f"run tool {ROOT} uv | in {self.project}"])

    def test_the_tool_that_brings_a_program_is_named_when_the_two_differ(self):
        self.assertEqual(own_tools.tool("pdftotext", "conda:poppler"), "/tools/pdftotext")
        self.assertEqual(self.calls(), [f"run tool {ROOT} pdftotext conda:poppler | in {self.project}"])

    def test_a_tool_that_the_platform_cannot_give_ends_the_command(self):
        (self.bin / "refuse").touch()
        with self.assertRaisesRegex(own_tools.Failure, f"uv, a tool of cocreiamo/compliance in {ROOT}, is not here: the reason is above"):
            own_tools.tool("uv")

    def test_a_computer_without_mise_is_told_where_to_get_it(self):
        os.environ["PATH"] = str(self.project)
        with self.assertRaisesRegex(own_tools.Failure, "mise is not here: https://mise.jdx.dev/installing-mise.html"):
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
        self.project = Path(folder.name).resolve()
        for part in ("sources", "catalogs"):
            shutil.copytree(ROOT / part / "clig", self.project / part / "clig")
        # What such a repository writes (README, "Catalogs kept elsewhere"): the commands of the platform, at the
        # release that this repository follows, and Node, which runs them. The tools come through its command `tool`.
        ours = (ROOT / "mise.toml").read_text(encoding="utf-8")
        platform = re.search(r'^ *"git::https://github\.com/cocreiamo/platform\.git//inherited/tasks\?ref=v\d+\.\d+\.\d+",.*$', ours, re.M).group(0)
        node = re.search(r'^node = ".*"$', ours, re.M).group(0)
        (self.project / "mise.toml").write_text(f"[settings]\nexperimental = true\n\n[task_config]\nincludes = [\n{platform}\n]\n\n[tools]\n{node}\n", encoding="utf-8")

    def task(self, name: str, *arguments: str) -> subprocess.CompletedProcess:
        # Only mise and the programs of the system: no Python, uv or package that a mise.toml brought.
        path = os.pathsep.join([str(Path(shutil.which("mise")).parent), "/usr/bin", "/bin"])
        kept = {name: value for name, value in os.environ.items() if name in ("HOME", "MISE_DATA_DIR", "MISE_CACHE_DIR", "MISE_CONFIG_DIR", "XDG_DATA_HOME", "XDG_CACHE_HOME", "UV_CACHE_DIR", "GITHUB_TOKEN")}
        environment = {**kept, "PATH": path, "MISE_PROJECT_ROOT": str(self.project), "MISE_TRUSTED_CONFIG_PATHS": str(self.project)}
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
