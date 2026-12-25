"""Catalogs that their authors publish as OSCAL, but only inside an archive they serve for download, not in a repository
that Copybara could copy: the catalog is taken out of the archive and kept as it is.

source.json names the archive (`file`, with its SHA-256), the address it is downloaded from (`download`) and the path
of the catalog inside it (`member`): a list, since an archive may hold archives, each name inside the one before it.
Nothing is added to the catalog and nothing is taken away; only the indentation of the JSON is ours.
"""

from __future__ import annotations

import io
import json
import subprocess
import zipfile
from pathlib import Path

from common import Failure, sha256, verify

READS = ("oscal-archive",)


def unpack(content: bytes, member: list[str]) -> bytes:
    for name in member:
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                content = archive.read(name)
        except (zipfile.BadZipFile, KeyError) as error:
            raise Failure(f"{name}: not in the archive ({error})") from None
    return content


def build(name: str, facts: dict, folder: Path) -> dict:
    content = unpack(verify(folder / facts["file"], facts["sha256"][facts["file"]]), facts["member"])
    try:
        catalog = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Failure(f"{facts['member'][-1]}: not JSON ({error})") from None
    if set(catalog) != {"catalog"}:
        raise Failure(f"{facts['member'][-1]}: not an OSCAL catalog")
    return catalog


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Download the archive again from the address that source.json names, and record its SHA-256."""
    content = subprocess.run(["curl", "-sSfL", "--max-time", "300", "-A", "compliance-catalogs", facts["download"]],
                             check=True, capture_output=True).stdout
    (folder / facts["file"]).write_bytes(content)
    facts["sha256"][facts["file"]] = sha256(content)


def controls(items: list[dict]) -> list[dict]:
    out = []
    for item in items:
        out += item.get("controls", []) + controls(item.get("controls", [])) + controls(item.get("groups", []))
    return out


def summary(catalog: dict) -> str:
    body = catalog["catalog"]
    counts: dict[str, int] = {}
    for control in controls(body.get("groups", [])) + body.get("controls", []) + controls(body.get("controls", [])):
        counts[control.get("class", "control")] = counts.get(control.get("class", "control"), 0) + 1
    return ", ".join(f"{kind} {count}" for kind, count in counts.items()) + ", as its authors publish it"
