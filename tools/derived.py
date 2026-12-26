#!/usr/bin/env python3
"""Write the two lists of the catalogs from what each catalog says of itself, or fail if they were changed alone.

    python3 tools/derived.py write    # write REUSE.toml and catalogs/README.md
    python3 tools/derived.py check    # fail if one of them is not what the sources give

Each sources/<id>/source.json says, beside what its reader needs:

    "readme": {"text": ..., "source": ...}    its row in the table of catalogs/README.md, as Markdown
    "rights": {
      "reason": ...,                          why these licences: one sentence, written above its entries of REUSE.toml
      "sources": {"copyright": [...], "licence": ...},    the official files in sources/<id>/
      "catalog": {"copyright": [...], "licence": ...}     catalogs/<id>/ and the profiles that import that catalog
    }

A licence is an SPDX expression whose texts are in LICENSES/. third_party/rights.json says the same, with no
"sources" and "catalog", for each folder of third_party/. A file that no entry names is ours.

So a new catalog adds a folder and changes no list by hand, and a catalog whose licence nobody wrote down is refused:
it never becomes ours by silence. `reuse lint`, which `mise run check:licences` runs, still checks the result.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import Failure

ROOT = Path(__file__).resolve().parents[1]
# What no entry names: our tools, tests and texts.
OURS = {"copyright": ["2026 Cocreiamo di Bilotta Francesco"], "licence": "LicenseRef-Cocreiamo"}
COMMAND = "mise run write-derived"


def registers(root: Path) -> dict[str, tuple[str, dict]]:
    """Each catalog: where its source.json is, as a failure names it, and what it says."""
    return {path.parent.name: (f"sources/{path.parent.name}/source.json", json.loads(path.read_text(encoding="utf-8")))
            for path in sorted((root / "sources").glob("*/source.json"))}


def holder(where: str, value: object, what: str) -> dict:
    """A copyright and a licence, or a failure that says what is missing."""
    if not isinstance(value, dict):
        raise Failure(f"{where}: no {what}")
    copyright, licence = value.get("copyright"), value.get("licence")
    if not isinstance(copyright, list) or not copyright or not all(isinstance(each, str) and each.strip() for each in copyright):
        raise Failure(f"{where}: {what} needs \"copyright\", a list of at least one holder")
    if not isinstance(licence, str) or not licence.strip():
        raise Failure(f"{where}: {what} needs \"licence\", an SPDX expression")
    return {"copyright": copyright, "licence": licence}


def reason(where: str, value: dict, what: str) -> str:
    if not isinstance(value.get("reason"), str) or not value["reason"].strip() or "\n" in value["reason"]:
        raise Failure(f"{where}: {what} needs \"reason\", one line that says why these licences")
    return value["reason"]


def profiles(root: Path, known: set[str]) -> dict[str, list[str]]:
    """The profiles of each catalog: those that import it."""
    found: dict[str, list[str]] = {}
    for path in sorted((root / "profiles").glob("*/profile.json")):
        where = f"profiles/{path.parent.name}/profile.json"
        imports = [each.get("href", "") for each in json.loads(path.read_text(encoding="utf-8"))["profile"].get("imports", [])]
        names = {href.removeprefix("../../catalogs/").removesuffix("/catalog.json") for href in imports}
        if len(names) != 1 or not names <= known or any(not href.startswith("../../catalogs/") for href in imports):
            raise Failure(f"{where}: it must import one catalog of catalogs/, whose licence it takes, and imports {imports}")
        found.setdefault(names.pop(), []).append(path.parent.name)
    return found


def entries(root: Path) -> list[tuple[str, list[str], dict]]:
    """Every entry of REUSE.toml after ours: the reason above it, the folders it names, their copyright and licence."""
    out = []
    known = registers(root)
    of_catalog = profiles(root, set(known))
    for name, (where, facts) in known.items():
        rights = facts.get("rights")
        if not isinstance(rights, dict):
            raise Failure(f"{where}: no \"rights\", which say the licence of its sources and of its catalog")
        why = reason(where, rights, "\"rights\"")
        out.append((why, [f"sources/{name}"], holder(where, rights.get("sources"), "\"sources\" in \"rights\"")))
        out.append((why, [f"catalogs/{name}", *(f"profiles/{each}" for each in of_catalog.get(name, []))],
                    holder(where, rights.get("catalog"), "\"catalog\" in \"rights\"")))
    where = "third_party/rights.json"
    copies = json.loads((root / where).read_text(encoding="utf-8")) if (root / where).exists() else {}
    folders = sorted(path.name for path in (root / "third_party").iterdir() if path.is_dir()) if (root / "third_party").is_dir() else []
    for name in folders:
        if name not in copies:
            raise Failure(f"{where}: no entry for {name}, a folder of third_party/")
    for name, rights in sorted(copies.items()):
        if name not in folders:
            raise Failure(f"{where}: {name} is not a folder of third_party/")
        out.append((reason(where, rights, name), [f"third_party/{name}"], holder(where, rights, name)))
    return out


def quoted(value: str) -> str:
    """A string as TOML writes it: the escapes of JSON are those of a basic string of TOML."""
    return json.dumps(value, ensure_ascii=False)


def annotation(paths: list[str] | None, precedence: str, rights: dict) -> list[str]:
    path = ['path = "**"'] if paths is None else ["path = [", *(f"  {quoted(each + '/**')}," for each in paths), "]"]
    return [
        "[[annotations]]",
        *path,
        f"precedence = {quoted(precedence)}",
        f"SPDX-FileCopyrightText = [{', '.join(quoted(each) for each in rights['copyright'])}]",
        f"SPDX-License-Identifier = {quoted(rights['licence'])}",
        "",
    ]


def reuse(root: Path) -> str:
    """REUSE.toml: ours first, then an entry for each folder of others, which wins over what a file in it says."""
    lines = [
        "# Which licence each file has, in the form of the REUSE specification. The texts are in LICENSES/.",
        f"# Written by `{COMMAND}` from the \"rights\" of each sources/<id>/source.json and from third_party/rights.json:",
        "# change them there. tools/derived.py says how.",
        "version = 1",
        "",
        *annotation(None, "aggregate", OURS),
    ]
    for why, paths, rights in entries(root):
        lines += [f"# {why}", *annotation(paths, "override", rights)]
    return "\n".join(lines)


def table(root: Path) -> str:
    """catalogs/README.md: a row for each catalog, in the order of their names."""
    rows = []
    for name, (where, facts) in registers(root).items():
        row = facts.get("readme")
        if not isinstance(row, dict):
            raise Failure(f"{where}: no \"readme\", its row in the table of the catalogs")
        for key in ("text", "source"):
            cell = row.get(key)
            if not isinstance(cell, str) or not cell.strip() or "\n" in cell or " | " in cell:
                raise Failure(f"{where}: \"readme\" needs \"{key}\", one line of Markdown with no column of its own")
        rows.append(f"| `{name}` | {row['text']} | {row['source']} |")
    return "\n".join([
        "# Catalogs",
        "",
        "Each folder holds `catalog.json`, generated word for word from the official text in the folder of the same name in",
        "[`sources/`](../sources). The [README of the repository](../README.md) says how, and what a catalog leaves out.",
        "",
        f"This table is written by `{COMMAND}` from the `readme` of each `sources/<id>/source.json`: change a row there.",
        "",
        "| Catalog | Text | Official source |",
        "|---|---|---|",
        *rows,
        "",
    ])


def outputs(root: Path) -> dict[str, str]:
    return {"REUSE.toml": reuse(root), "catalogs/README.md": table(root)}


def write(root: Path) -> list[str]:
    for path, content in outputs(root).items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(content, encoding="utf-8")
    return [f"{path}: written" for path in outputs(root)]


def check(root: Path) -> list[str]:
    wrong = [path for path, content in outputs(root).items()
             if not (root / path).exists() or (root / path).read_text(encoding="utf-8") != content]
    if wrong:
        raise Failure(f"{' and '.join(f'{path} is not what the source.json files give' for path in wrong)}: run {COMMAND}")
    return [f"{path}: what the source.json files give" for path in outputs(root)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["write", "check"])
    arguments = parser.parse_args()
    try:
        print("\n".join({"write": write, "check": check}[arguments.command](ROOT)))
    except Failure as failure:
        raise SystemExit(f"FAIL: {failure}") from None


if __name__ == "__main__":
    main()
