#!/usr/bin/env python3
"""Turn official texts into OSCAL catalogs, word for word.

    python3 tools/build.py fetch gdpr     # download the official texts of a catalog into its sources/
    python3 tools/build.py build          # generate every catalog from its sources/
    python3 tools/build.py check          # fail if a source or a catalog was changed alone
    python3 tools/build.py --root ../other build   # the same for the sources/ and catalogs/ of another folder

Each catalog has a folder in sources/ whose source.json says what kind of text it is, which official files
it uses and their SHA-256. The kind chooses the reader: the file of tools/ that names that kind in its READS, on a
line that starts with `READS = `. A reader has fetch(), which downloads, build(), which reads only the files in the
folder, and summary(); its first lines say which texts it reads. So a new reader is a new file, and this one does
not change.
A reader that has profiles() also gives the official profiles, written to profiles/<id>/profile.json.
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from pathlib import Path
from types import ModuleType

from common import Failure, write

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent


def readers(folder: Path = TOOLS) -> dict[str, ModuleType]:
    """The reader of each kind: every file of the folder that declares READS. Only those files are loaded."""
    found: dict[str, ModuleType] = {}
    sys.path.insert(0, str(folder))
    try:
        for path in sorted(folder.glob("*.py")):
            if not re.search(r"^READS = ", path.read_text(encoding="utf-8"), re.MULTILINE):
                continue
            reader = importlib.import_module(path.stem)
            if missing := [name for name in ("fetch", "build", "summary") if not callable(getattr(reader, name, None))]:
                raise Failure(f"{path.name}: a reader needs fetch, build and summary, and has no {', '.join(missing)}")
            for kind in reader.READS:
                if kind in found:
                    raise Failure(f"the kind {kind!r} has two readers: {Path(found[kind].__file__).name} and {path.name}")
                found[kind] = reader
    finally:
        sys.path.remove(str(folder))
    return found


def catalogs(root: Path) -> dict[str, Path]:
    return {path.parent.name: path for path in sorted((root / "sources").glob("*/source.json"))}


def run(root: Path, command: str, wanted: list[str]) -> list[str]:
    """Do one command for the wanted catalogs, or for all of them. Returns one line for each catalog."""
    known = catalogs(root)
    if unknown := set(wanted) - set(known):
        raise Failure(f"no such catalog: {', '.join(sorted(unknown))}")
    by_kind = readers()
    report = []
    for name in wanted or known:
        register = known[name]
        facts = json.loads(register.read_text(encoding="utf-8"))
        if facts.get("kind") not in by_kind:
            raise Failure(f"{name}: unknown kind {facts.get('kind')!r} in source.json")
        reader = by_kind[facts["kind"]]
        target = root / "catalogs" / name / "catalog.json"
        if command == "fetch":
            reader.fetch(name, facts, register.parent)
            register.write_text(write(facts), encoding="utf-8")
            report.append(f"{name}: saved, now run build")
            continue
        try:
            catalog = reader.build(name, facts, register.parent)
        except Failure as failure:
            raise Failure(f"{name}: {failure}") from None
        outputs = {target: catalog}
        if hasattr(reader, "profiles"):
            for profile, content in reader.profiles(name, facts, catalog).items():
                outputs[root / "profiles" / profile / "profile.json"] = content
        for path, content in outputs.items():
            if command == "build":
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(write(content), encoding="utf-8")
            elif not path.exists() or path.read_text(encoding="utf-8") != write(content):
                what = "the catalog" if path == target else f"the profile {path.parent.name}"
                raise Failure(f"{name}: {what} is not what the source gives, run build")
        report.append(f"{name}: {reader.summary(catalog)}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["fetch", "build", "check"])
    parser.add_argument("catalog", nargs="*", help="folders of sources/; all of them if none is given")
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="the folder that holds sources/ and catalogs/: by default this repository; another one may use these tools too")
    arguments = parser.parse_args()
    try:
        print("\n".join(run(arguments.root.resolve(), arguments.command, arguments.catalog)))
    except Failure as failure:
        raise SystemExit(f"FAIL: {failure}") from None


if __name__ == "__main__":
    main()
