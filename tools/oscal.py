#!/usr/bin/env python3
"""Check that catalogs and profiles are valid OSCAL, against the JSON Schemas that NIST publishes.

    python3 tools/oscal.py                    # every catalogs/*/catalog.json and profiles/*/profile.json here
    python3 tools/oscal.py --root ../other    # those of another folder
    python3 tools/oscal.py one.json two.json  # these files

A file is checked against the schema of the OSCAL version it declares in `oscal-version`; the schemas are kept in
third_party/oscal/, one folder for each version. A JSON Schema cannot say that two values must differ or that one must
name another, so four rules of OSCAL that need it are checked here:

- no two `uuid` are the same;
- in a catalog, no two parameters have the same `id`;
- in a profile, no two `set-parameters` set the same `param-id`;
- each `role-id` of `responsible-parties` is the `id` of a role in `roles`.

Not checked: that a link or an import reaches something. For the profiles of third_party/ that is
`tools/third_party.py profiles`.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "third_party" / "oscal"
# How many problems of one file are printed: a mistake in a reader repeats in every control.
SHOWN = 5


def characters(category: str) -> str:
    r"""The characters of a Unicode category, as a class for `re`, which does not know `\p{L}`."""
    ranges, first = [], None
    for code in range(sys.maxunicode + 2):
        inside = code <= sys.maxunicode and unicodedata.category(chr(code)).startswith(category)
        if inside and first is None:
            first = code
        elif not inside and first is not None:
            ranges.append(re.escape(chr(first)) + ("-" + re.escape(chr(code - 1)) if code - 1 > first else ""))
            first = None
    return "[" + "".join(ranges) + "]"


def readable(schema: object, classes: dict[str, str]) -> object:
    r"""The schema with each `\p{L}` and `\p{N}` of its patterns written as the characters they mean. Nothing else changes."""
    if isinstance(schema, dict):
        return {
            key: functools.reduce(lambda text, name: text.replace(name, classes[name]), classes, value)
            if key == "pattern" and isinstance(value, str) else readable(value, classes)
            for key, value in schema.items()
        }
    if isinstance(schema, list):
        return [readable(value, classes) for value in schema]
    return schema


@functools.cache
def classes() -> dict[str, str]:
    return {r"\p{L}": characters("L"), r"\p{N}": characters("N")}


def as_published(message: str) -> str:
    """A message that quotes a pattern, with the pattern as the schema of NIST writes it."""
    return functools.reduce(lambda text, name: text.replace(classes()[name], name), classes(), message)


@functools.cache
def validator(version: str, kind: str) -> jsonschema.Draft7Validator | None:
    """The validator for a kind of document at a version of OSCAL, or None when third_party/oscal/ has no such schema."""
    path = SCHEMAS / version / f"oscal_{kind}_schema.json"
    if not path.is_file():
        return None
    schema = readable(json.loads(path.read_text(encoding="utf-8")), classes())
    jsonschema.Draft7Validator.check_schema(schema)
    return jsonschema.Draft7Validator(schema)


def values(node: object, name: str) -> list:
    """Every value that a key has, anywhere in a document."""
    if isinstance(node, dict):
        return [value for key, child in node.items() for value in ([child] if key == name else values(child, name))]
    if isinstance(node, list):
        return [value for child in node for value in values(child, name)]
    return []


def repeated(found: list) -> list[str]:
    return sorted(str(value) for value, times in Counter(map(str, found)).items() if times > 1)


def rules(kind: str, document: dict) -> list[str]:
    """What the rules that no JSON Schema can state find wrong in a document the schema accepts."""
    problems = [f"the uuid {value} is used more than once" for value in repeated(values(document, "uuid"))]
    if kind == "catalog":
        ids = [parameter.get("id") for parameters in values(document, "params") for parameter in parameters]
        problems += [f"the parameter id {value} is used more than once" for value in repeated(ids)]
    else:
        ids = [setting.get("param-id") for settings in values(document, "set-parameters") for setting in settings]
        problems += [f"set-parameters sets the parameter {value} more than once" for value in repeated(ids)]
    metadata = document["metadata"]
    roles = {role["id"] for role in metadata.get("roles", [])}
    problems += [
        f"$.{kind}.metadata.responsible-parties[{place}]: the role-id {party['role-id']} is not the id of a role in metadata.roles"
        for place, party in enumerate(metadata.get("responsible-parties", [])) if party["role-id"] not in roles
    ]
    return problems


def problems(path: Path) -> list[str]:
    """What is wrong in one file, one line for each problem; nothing when it is valid OSCAL."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return [f"cannot be read as JSON: {error}"]
    kinds = [kind for kind in ("catalog", "profile") if isinstance(document, dict) and isinstance(document.get(kind), dict)]
    if len(kinds) != 1:
        return ['is neither a catalog nor a profile: it must have one of "catalog" and "profile" at the top']
    kind = kinds[0]
    metadata = document[kind].get("metadata")
    declared = metadata.get("oscal-version") if isinstance(metadata, dict) else None
    if not isinstance(declared, str):
        return [f"$.{kind}.metadata.oscal-version is missing: it says which schema the file follows"]
    # NIST itself writes the version both as 1.2.3 and as v1.2.3.
    checker = validator(declared.removeprefix("v"), kind)
    if checker is None:
        have = ", ".join(sorted(folder.name for folder in SCHEMAS.iterdir() if folder.is_dir()))
        return [f"declares OSCAL {declared}, and third_party/oscal/ has the schemas of {have} only: "
                "add that version to SCHEMAS in tools/third_party.py and run its update"]
    errors = sorted(checker.iter_errors(document), key=lambda error: [str(step) for step in error.absolute_path])
    if errors:
        # Of the errors under an anyOf, the one that went deepest says what to correct.
        lines = [(best := jsonschema.exceptions.best_match([error])).json_path + ": " + as_published(best.message)[:300] for error in errors[:SHOWN]]
        return lines + ([f"and {len(errors) - SHOWN} more"] if len(errors) > SHOWN else [])
    return rules(kind, document[kind])


def documents(root: Path) -> list[Path]:
    return sorted([*root.glob("catalogs/*/catalog.json"), *root.glob("profiles/*/profile.json")])


def check(paths: list[Path], relative_to: Path) -> list[str]:
    """One line for each problem of each file, named by its path."""
    def name(path: Path) -> str:
        return str(path.relative_to(relative_to)) if path.is_relative_to(relative_to) else str(path)

    return [f"{name(path)}: {problem}" for path in paths for problem in problems(path)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", nargs="*", type=Path, help="files to check; every catalog and profile of the root if none is given")
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="the folder that holds catalogs/ and profiles/: by default this repository")
    arguments = parser.parse_args()
    root = arguments.root.resolve()
    paths = [path.resolve() for path in arguments.file] or documents(root)
    if not paths:
        raise SystemExit(f"FAIL: no catalogs/*/catalog.json in {root}: nothing was checked")
    if found := check(paths, root):
        raise SystemExit("\n".join(f"FAIL: {line}" for line in found))
    print(f"{len(paths)} catalogs and profiles are valid OSCAL")


if __name__ == "__main__":
    main()
