"""Run: python3 -m unittest discover tests

The counts that may only fall: what each counts, with the near misses that it must not count, and what it says when
a count is not its ceiling.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ceilings  # noqa: E402
from common import Failure  # noqa: E402


class OutsideTouches(unittest.TestCase):
    def test_a_program_started_or_the_network_reached_is_a_place(self):
        text = "\n".join([
            "import subprocess",
            "import urllib.request",
            "from http import client",
            "from socket import create_connection",
            "import requests",
            "from common import Failure, download, sha256",
            "import os",
            "os.system('ls')",
            "os.execvp('git', ['git'])",
        ])
        self.assertEqual(ceilings.outside_touches("tools/reader.py", text), [f"tools/reader.py:{line}" for line in (1, 2, 3, 4, 5, 6, 8, 9)])

    def test_the_near_misses_are_not(self):
        text = "\n".join([
            "import http.cookiejar",
            "import urllib.parse",
            "import shutil",
            "from common import Failure, sha256, verify, words",
            "import os",
            "os.path.join('a', 'b')",
            "os.environ.get('PATH')",
            "# import subprocess",
            "TEXT = 'import socket'",
            "from .subprocess import run",
        ])
        self.assertEqual(ceilings.outside_touches("tools/reader.py", text), [])

    def test_tests_and_adapters_are_not_counted(self):
        files = {"tools/a.py": "import subprocess\n", "tests/test_a.py": "import subprocess\n", "adapters/git/real.py": "import subprocess\n", "tools/notes.md": "import subprocess\n"}
        self.assertEqual(ceilings.counted(files)["outside-touches"], ["tools/a.py:1"])


class BareNumbers(unittest.TestCase):
    def test_a_timeout_or_a_constant_named_for_the_environment_is_a_number(self):
        text = "\n".join([
            "TIME_LIMIT = 300",
            "WAIT_SECONDS: int = 5 * 60",
            "def fetch(url):",
            "    return open(url, timeout=30)",
        ])
        self.assertEqual(ceilings.bare_numbers("tools/a.py", text), ["tools/a.py:1: TIME_LIMIT", "tools/a.py:2: WAIT_SECONDS", "tools/a.py:4: timeout=30"])

    def test_the_near_misses_are_not(self):
        text = "\n".join([
            "ALIGNED = 3.0",
            "SHOWN = 5",
            "TIME_LIMIT = 'five minutes'",
            "COPYBARA_TIMEOUT = TIME_LIMIT",
            "def f():",
            "    INNER_SECONDS = 5",
            "    return open('x', timeout=TIME_LIMIT)",
            "ENABLED_LIMIT = True",
        ])
        self.assertEqual(ceilings.bare_numbers("tools/a.py", text), [])


class Ceilings(unittest.TestCase):
    def test_every_count_has_a_whole_number_and_no_other_name(self):
        self.assertEqual(ceilings.read_ceilings("outside-touches: 3\nbare-numbers: 2\n"), {"outside-touches": 3, "bare-numbers": 2})
        for text, said in (
            ("outside-touches: 3\n", 'has no ceiling for "bare-numbers"'),
            ("outside-touches: 3\nbare-numbers: 2\nsleeps: 1\n", 'names "sleeps", which nothing counts'),
            ("outside-touches: about 40\nbare-numbers: 2\n", 'gives "outside-touches" a ceiling that is not a whole number'),
            ("outside-touches: 2.5\nbare-numbers: 2\n", "not a whole number"),
            ("outside-touches: true\nbare-numbers: 2\n", "not a whole number"),
            ("", "is not a map"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(Failure, said):
                ceilings.read_ceilings(text)

    def test_at_the_ceiling_nothing_is_said_above_it_what_to_do_below_it_the_line_to_write(self):
        found = {"outside-touches": ["tools/a.py:1", "tools/b.py:2"], "bare-numbers": ["tools/a.py:3: TIME_LIMIT"]}
        self.assertEqual(ceilings.against_ceilings(found, {"outside-touches": 2, "bare-numbers": 1}), [])
        above = ceilings.against_ceilings(found, {"outside-touches": 1, "bare-numbers": 1})
        self.assertRegex(above[0], r"^outside-touches: 2 places .*, and the ceiling of ceilings\.yaml is 1: it does not rise\. Instead, use an adapter of adapters/<system>/.*The places:$")
        self.assertEqual(above[1:], ["  tools/a.py:1", "  tools/b.py:2"])
        self.assertEqual(ceilings.against_ceilings(found, {"outside-touches": 2, "bare-numbers": 4}), [
            "bare-numbers: 1, below the ceiling of 4: write `bare-numbers: 1` in ceilings.yaml, in this change, so that it cannot rise again",
        ])


if __name__ == "__main__":
    unittest.main()
