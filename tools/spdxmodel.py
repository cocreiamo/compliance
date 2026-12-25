# REUSE-IgnoreStart: this reader names the licence line of the SPDX pages, which is no licence of its own.
"""The SPDX 3 model: one Markdown page for each profile and for each class, property, vocabulary, datatype and individual.

A group for each profile, with its summary, description and the rest of its page; in it, a group for each kind of
element and a control for each element: its summary is the statement, its description the guidance, each line of its
Metadata a property, and each other section (Properties, Entries, Format ...) a part, as it is written.
The line `SPDX-License-Identifier: ...` that opens each page names its licence; it is in the remarks, not in a part.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import uuid
from collections import Counter
from pathlib import Path

from common import NS, Failure, sha256, verify
from markdown import sections_of, slug, token, unique_names, words_of

READS = ("spdx-model",)

LICENCE_LINE = re.compile(r"\ASPDX-License-Identifier: [^\n]*\n")
# REUSE-IgnoreEnd
METADATA = re.compile(r"^- ([A-Za-z]+):[ \t]*(.+?)[ \t]*$")
KINDS = {"Classes": "class", "Properties": "property", "Vocabularies": "vocabulary", "Datatypes": "datatype", "Individuals": "individual"}


def page(file: str, text: str) -> tuple[str, dict, list[dict], dict[str, str]]:
    """The name of the element, its metadata, its other sections, and its summary and description."""
    if not LICENCE_LINE.match(text):
        raise Failure(f"{file}: the page does not start with its licence")
    body = LICENCE_LINE.sub("", text, count=1)
    found = sections_of(body)
    if "\n".join(found[0]["lines"]).strip() or len(found) < 2 or found[1]["depth"] != 1:
        raise Failure(f"{file}: the page does not start with its title")
    name = found[1]["title"]
    if "\n".join(found[1]["lines"]).strip():
        raise Failure(f"{file}: text between the title and the first section")
    metadata: list[tuple[str, str]] = []
    main: dict[str, str] = {}
    others = []
    for section in found[2:]:
        if section["depth"] != 2:
            raise Failure(f"{file}: a heading that is not a section: {section['title']}")
        prose = "\n".join(section["lines"]).strip()
        if section["title"] == "Metadata":
            for line in filter(None, (line.rstrip() for line in section["lines"])):
                match = METADATA.match(line)
                if not match:
                    raise Failure(f"{file}: a line of Metadata that is not '- key: value': {line}")
                metadata.append((match[1], match[2]))
        elif section["title"] in ("Summary", "Description"):
            main[section["title"]] = prose
        else:
            others.append({"title": section["title"], "prose": prose})
    if not main.get("Summary"):
        raise Failure(f"{file}: no summary")
    check(file, body, name, metadata, main, others)
    return name, metadata, others, main


def check(file: str, body: str, name: str, metadata, main, others) -> None:
    """The words of the page, and those the catalog keeps of it, are the same."""
    kept = [name, "Summary", main["Summary"], *(["Description", main["Description"]] if "Description" in main else []),
            "Metadata", *(f"{key}: {value}" for key, value in metadata), *(f"{o['title']}\n{o['prose']}" for o in others)]
    source, ours = Counter(words_of(body)), Counter(words_of("\n".join(kept)))
    if source != ours:
        raise Failure(f"{file}: lost or added: {dict((source - ours) + (ours - source))}")


def props(metadata) -> list[dict]:
    return [{"name": token(key), "ns": NS, "value": value} for key, value in metadata]


def parts(identifier: str, others: list[dict], unique) -> list[dict]:
    out = []
    for other in others:
        part = {"id": f"{identifier}_{unique(token(slug(other['title'])))}", "name": token(slug(other["title"])), "title": other["title"]}
        if other["prose"]:
            part["prose"] = other["prose"]
        out.append(part)
    return out


def element(namespace: str, kind: str, file: str, text: str) -> dict:
    name, metadata, others, main = page(file, text)
    if dict(metadata).get("name") != name:
        raise Failure(f"{file}: the title and the name in Metadata differ")
    identifier = f"spdx-{namespace.lower()}-{kind}-{token(slug(name))}"
    unique = unique_names()
    control_parts = [{"id": f"{identifier}_smt", "name": "statement", "prose": main["Summary"]}]
    if main.get("Description"):
        control_parts.append({"id": f"{identifier}_gdn", "name": "guidance", "prose": main["Description"]})
    return {
        "id": identifier, "class": kind, "title": name,
        "props": [{"name": "label", "value": f"{namespace}/{name}"}, *props([m for m in metadata if m[0] != "name"])],
        "parts": control_parts + parts(identifier, others, unique),
    }


def profile_group(namespace: str, files: dict[str, str]) -> dict:
    own = f"{namespace}/{namespace}.md"
    if own not in files:
        raise Failure(f"{namespace}: no page for the profile")
    name, metadata, others, main = page(own, files[own])
    identifier = f"spdx-{namespace.lower()}"
    unique = unique_names()
    group_parts = [{"id": f"{identifier}_smt", "name": "overview", "title": "Summary", "prose": main["Summary"]}]
    if main.get("Description"):
        group_parts.append({"id": f"{identifier}_dsc", "name": "description", "title": "Description", "prose": main["Description"]})
    group: dict = {"id": identifier, "class": "profile", "title": name, "props": props(metadata),
                   "parts": group_parts + parts(identifier, others, unique)}
    inner = []
    for folder, kind in KINDS.items():
        pages = sorted(file for file in files if file.startswith(f"{namespace}/{folder}/"))
        if pages:
            inner.append({"id": f"{identifier}-{folder.lower()}", "class": "kind", "title": folder,
                          "controls": [element(namespace, kind, file, files[file]) for file in pages]})
    stray = [file for file in files if file.startswith(f"{namespace}/") and file != own
             and not any(file.startswith(f"{namespace}/{folder}/") for folder in KINDS)]
    if stray:
        raise Failure(f"{namespace}: pages in no known folder: {stray}")
    if inner:
        group["groups"] = inner
    return group


def build(name: str, facts: dict, folder: Path) -> dict:
    files = {file: verify(folder / file, digest).decode("utf-8") for file, digest in facts["sha256"].items()}
    namespaces = sorted({file.split("/", 1)[0] for file in files}, key=lambda n: (n != "Core", n))
    groups = [profile_group(namespace, files) for namespace in namespaces]
    ids = [c["id"] for g in groups for k in g.get("groups", []) for c in k["controls"]]
    if len(ids) != len(set(ids)):
        raise Failure("two elements have the same identifier")
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [
                    {"name": "source-commit", "ns": NS, "value": facts["commit"]},
                    *({"name": "source-sha256", "ns": NS, "value": value, "remarks": file} for file, value in facts["sha256"].items()),
                ],
                "links": [{"href": facts["url"], "rel": "canonical"}, {"href": facts["licence"], "rel": "license"}],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Take every page of the model again from the commit that source.json names, and record their SHA-256."""
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", facts["repository"], work], check=True)
        subprocess.run(["git", "-C", work, "checkout", "--quiet", facts["commit"]], check=True)
        root = Path(work) / facts["folder"]
        # A file whose name starts with _ is a template for a new page, not part of the model.
        found = sorted(str(path.relative_to(root)) for path in root.rglob("*.md") if not path.name.startswith("_"))
        for file in sorted(set(facts["sha256"]) - set(found)):
            (folder / file).unlink(missing_ok=True)
        facts["sha256"] = {}
        for file in found:
            content = (root / file).read_bytes()
            (folder / file).parent.mkdir(parents=True, exist_ok=True)
            (folder / file).write_bytes(content)
            facts["sha256"][file] = sha256(content)


def summary(catalog: dict) -> str:
    groups = catalog["catalog"]["groups"]
    count = sum(len(k["controls"]) for g in groups for k in g.get("groups", []))
    return f"profiles {len(groups)}, elements {count}, word for word"
