"""What every reader of an official text shares: the namespace, failures, hashes, the words a catalog is compared by,
the walk through nested controls, the one way to download and to take a repository at a commit, and the JSON we write."""

from __future__ import annotations

import contextlib
import hashlib
import http.cookiejar
import json
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

NS = "https://github.com/cocreiamo/compliance/ns"
# Who asks, for every download: a name that a publisher can look up, in the form that sites which refuse unknown
# programs accept.
AGENT = "Mozilla/5.0 (compatible; compliance-catalogs; +https://github.com/cocreiamo/compliance)"
# Seconds a download may take: the largest archives need minutes.
TIME_LIMIT = 300


class Failure(Exception):
    """Something the reader must fix, not a bug."""


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def verify(path: Path, expected: str) -> bytes:
    """The bytes of a source, if they are the ones source.json names."""
    content = path.read_bytes()
    if (digest := sha256(content)) != expected:
        raise Failure(f"{path.name} has SHA-256 {digest}, but source.json says {expected}")
    return content


def download(url: str, headers: dict[str, str] | None = None, cookies: http.cookiejar.CookieJar | None = None) -> bytes:
    """The bytes at an address, following redirects. Only fetch() of a reader calls it: build() reads files.

    Downloads that share `cookies` are one session, for a site that gives a text only after a first page was opened.
    """
    opener = urllib.request.build_opener(*([urllib.request.HTTPCookieProcessor(cookies)] if cookies is not None else []))
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, **(headers or {})})
    try:
        with opener.open(request, timeout=TIME_LIMIT) as response:
            return response.read()
    except (urllib.error.URLError, TimeoutError) as error:
        raise Failure(f"{url}: {error}") from None


@contextlib.contextmanager
def at_commit(repository: str, commit: str) -> Iterator[str]:
    """A folder with the files of a repository as they are at a commit, gone when the reader has taken what it needs.
    Only fetch() of a reader calls it. It asks git for the files of that commit alone, not for the whole history."""
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", repository, work], check=True)
        subprocess.run(["git", "-C", work, "checkout", "--quiet", commit], check=True)
        yield work


def words(value: str) -> list[str]:
    """The words of a text, in order: letters, numbers and underscores of any script. A catalog is word for word when
    it has the words of its source, no more, no fewer, none moved."""
    return re.findall(r"\w+", value)


def every(controls: list[dict]) -> list[dict]:
    """Each control and, after it, the controls inside it, in the order of the text."""
    out = []
    for each in controls:
        out.append(each)
        out += every(each.get("controls", []))
    return out


def renumber(value: dict, identifier: str) -> dict:
    """Give a control or a part this id, and each part inside it the id of what holds it and its place: `x.2.1`."""
    value["id"] = identifier
    for index, each in enumerate(value.get("parts", []), 1):
        renumber(each, f"{identifier}.{index}")
    return value


def difference(official: list[str], ours: list[str]) -> str:
    at = next((i for i, (a, b) in enumerate(zip(official, ours)) if a != b), min(len(official), len(ours)))
    return f"official {official[max(at - 4, 0):at + 8]} catalog {ours[max(at - 4, 0):at + 8]}"


def write(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"
