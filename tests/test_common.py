"""Run: python3 -m unittest discover tests

What the readers share: the words a catalog is compared by, the walk through nested controls, and the one way to
download. The downloads here go to a server of this test, on this computer.
"""

import http.cookiejar
import http.server
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import common  # noqa: E402


class Words(unittest.TestCase):
    def test_words_are_letters_and_numbers_of_any_script_without_what_stands_between_them(self):
        self.assertEqual(common.words("Art. 5(1)(a): «liceità», e-mail;\xa0fine\n"), ["Art", "5", "1", "a", "liceità", "e", "mail", "fine"])

    def test_an_underscore_is_part_of_a_word(self):
        self.assertEqual(common.words("the _id of max_age"), ["the", "_id", "of", "max_age"])


class NestedControls(unittest.TestCase):
    def test_every_control_comes_before_the_controls_inside_it_in_the_order_of_the_text(self):
        controls = [{"id": "a", "controls": [{"id": "a.1", "controls": [{"id": "a.1.1"}]}, {"id": "a.2"}]}, {"id": "b"}]
        self.assertEqual([each["id"] for each in common.every(controls)], ["a", "a.1", "a.1.1", "a.2", "b"])

    def test_renumber_names_each_part_after_the_one_it_is_in_and_its_place(self):
        value = {"id": "old", "parts": [{"id": "x", "parts": [{"id": "y"}, {"id": "z"}]}, {"id": "w"}]}
        self.assertIs(common.renumber(value, "lamp-1"), value)
        self.assertEqual(value, {"id": "lamp-1", "parts": [{"id": "lamp-1.1", "parts": [{"id": "lamp-1.1.1"}, {"id": "lamp-1.1.2"}]}, {"id": "lamp-1.2"}]})


class Site(http.server.BaseHTTPRequestHandler):
    """Answers with what it was asked: the path, the agent, the Accept header and the cookie."""

    def do_GET(self):
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "/text")
            self.end_headers()
        elif self.path == "/missing":
            self.send_error(404)
        elif self.path == "/open":
            self.send_response(200)
            self.send_header("Set-Cookie", "session=lit")
            self.end_headers()
        else:
            self.send_response(200)
            self.end_headers()
            said = (self.path, self.headers.get("User-Agent"), self.headers.get("Accept"), self.headers.get("Cookie"))
            self.wfile.write("\n".join(str(each) for each in said).encode())

    def log_message(self, *arguments):
        pass


class Download(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.site = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def answered(self, *arguments, **named) -> list[str]:
        return common.download(*arguments, **named).decode().split("\n")

    def test_it_gives_the_bytes_and_says_who_asks(self):
        self.assertEqual(self.answered(f"{self.site}/text"), ["/text", common.AGENT, "None", "None"])
        self.assertIn("compliance", common.AGENT)

    def test_it_follows_a_redirect(self):
        self.assertEqual(self.answered(f"{self.site}/moved")[0], "/text")

    def test_a_page_that_is_not_there_is_a_failure_that_names_the_address(self):
        with self.assertRaisesRegex(common.Failure, f"{self.site}/missing: .*404"):
            common.download(f"{self.site}/missing")

    def test_a_server_that_is_not_there_is_a_failure_too(self):
        with self.assertRaisesRegex(common.Failure, "http://127.0.0.1:1/"):
            common.download("http://127.0.0.1:1/")

    def test_a_reader_may_ask_for_a_form_of_the_text(self):
        self.assertEqual(self.answered(f"{self.site}/text", headers={"Accept": "text/html"})[2], "text/html")

    def test_cookies_are_kept_only_between_the_downloads_that_share_them(self):
        cookies = http.cookiejar.CookieJar()
        common.download(f"{self.site}/open", cookies=cookies)
        self.assertEqual(self.answered(f"{self.site}/text", cookies=cookies)[3], "session=lit")
        self.assertEqual(self.answered(f"{self.site}/text")[3], "None")


class ARepositoryAtACommit(unittest.TestCase):
    def test_it_gives_the_files_of_that_commit_and_not_of_the_latest(self):
        with tempfile.TemporaryDirectory() as folder:
            def git(*arguments: str) -> str:
                named = ["-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false"]
                return subprocess.run(["git", "-C", folder, *named, *arguments], check=True, capture_output=True, text=True).stdout.strip()

            git("init", "--quiet")
            # As the sites we take pages from: a server that gives the files of one commit when asked.
            git("config", "uploadpack.allowFilter", "true")
            (Path(folder) / "page.md").write_text("first", encoding="utf-8")
            git("add", "page.md")
            git("commit", "--quiet", "-m", "first")
            first = git("rev-parse", "HEAD")
            (Path(folder) / "page.md").write_text("second", encoding="utf-8")
            git("commit", "--quiet", "-am", "second")
            with common.at_commit(f"file://{folder}", first) as work:
                self.assertEqual((Path(work) / "page.md").read_text(encoding="utf-8"), "first")
            self.assertFalse(Path(work).exists())


if __name__ == "__main__":
    unittest.main()
