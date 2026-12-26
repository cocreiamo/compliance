"""The OpenChain specifications, word for word from the Markdown the OpenChain Project publishes.

A group for each numbered clause that has numbered clauses inside it, and a control for each one that has not: a
requirement, such as `openchain-5230-3.1.1`, or a term, such as `openchain-5230-2.1`. In a requirement the text before
its "Verification material(s)" is the statement, each verification material is an item with its number as label, and
the rationale is guidance. The unnumbered sections before the first clause and the bibliography are parts. The
Contents, a list of the headings, is left out. The numbers, not the depth of the Markdown headings, give the
structure: the published files are not consistent in the depth.
"""

from __future__ import annotations

import re
from pathlib import Path

from common import NS, Failure, verify
from markdown import fetch, sections_of, words_of  # noqa: F401  (fetch is the same: files at a commit of a repository)

READS = ("openchain",)

NUMBERED = re.compile(r"(\d+(?:\.\d+)*)\s*(?:[-:]\s+|\s+|$)(.*)")
MATERIAL = re.compile(r"[-—]\s+(\d+(?:\.\d+)+)\s*[-:]\s+")
PARTS = {"verification material(s):": "verification", "rationale:": "rationale"}


def strip(text: str) -> str:
    """A title as plain text: without the bold marks of a term."""
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text).strip()


def body(lines: list[str]) -> str:
    return "\n".join(lines).strip()


def materials(identifier: str, text: str) -> dict:
    """The verification materials: an item for each numbered one, and the text that introduces them."""
    part: dict = {"id": f"{identifier}_vrf", "name": "verification-materials", "title": "Verification material(s):"}
    pieces = re.split(r"\n\s*(?=[-—]\s+\d+(?:\.\d+)+\s*[-:]\s)", "\n" + text)
    if opening := pieces[0].strip():
        part["prose"] = opening
    items = []
    for piece in pieces[1:]:
        match = MATERIAL.match(piece.strip())
        items.append({"id": f"{identifier}_vrf.{match[1]}", "name": "item", "props": [{"name": "label", "value": match[1]}],
                      "prose": piece.strip()[match.end():].strip()})
    if items:
        part["parts"] = items
    return part


def clause(prefix: str, number: str, title: str, sections: list[dict]) -> dict:
    """A clause with no numbered clause inside it: its text, and the unnumbered sections under it."""
    identifier = f"{prefix}-{number}"
    lines = sections[0]["lines"]
    if not title:
        # A term of ISO style: the number alone in the heading, the term in bold on the next lines.
        terms = []
        while lines and (not lines[0].strip() or re.fullmatch(r"\*\*.+\*\*", lines[0].strip())):
            if lines[0].strip():
                terms.append(strip(lines[0]))
            lines = lines[1:]
        title = "; ".join(terms)
    control: dict = {"id": identifier, "class": "clause", "title": title, "props": [{"name": "label", "value": number}], "parts": []}
    if text := body(lines):
        control["parts"].append({"id": f"{identifier}_smt", "name": "statement", "prose": text})
    for section in sections[1:]:
        kind = PARTS.get(section["title"].strip().lower())
        if kind == "verification":
            control["parts"].append(materials(identifier, body(section["lines"])))
            control["class"] = "requirement"
        elif kind == "rationale":
            control["parts"].append({"id": f"{identifier}_gdn", "name": "guidance", "title": section["title"].strip(), "prose": body(section["lines"])})
        else:
            raise Failure(f"{identifier}: a section the reader does not know: {section['title']}")
    if not control["parts"]:
        del control["parts"]
    return control


def tree(prefix: str, clauses: list[tuple[str, str, list[dict]]]) -> list[dict]:
    """Groups and controls from the numbered clauses, in order, nested by their numbers."""
    out = []
    index = 0
    while index < len(clauses):
        number, title, sections = clauses[index]
        inner = []
        index += 1
        while index < len(clauses) and clauses[index][0].startswith(number + "."):
            inner.append(clauses[index])
            index += 1
        if not inner:
            out.append(clause(prefix, number, title, sections))
            continue
        group: dict = {"id": f"{prefix}-{number}", "class": "clause", "title": title, "props": [{"name": "label", "value": number}]}
        parts = []
        for at, section in enumerate(sections):
            if text := body(section["lines"]) or at:
                parts.append({"id": f"{prefix}-{number}_ovw{at or ''}", "name": "overview", **({"title": section["title"].strip()} if at else {}), "prose": text})
        if parts:
            group["parts"] = parts
        children = tree(prefix, inner)
        if any("controls" in each or "groups" in each for each in children):
            group["groups"] = grouped(children)
        else:
            group["controls"] = children
        out.append(group)
    return out


def grouped(children: list[dict]) -> list[dict]:
    """Groups only: each clause with no clause inside it, among groups, becomes a group of one."""
    return [each if "controls" in each or "groups" in each else
            {"id": f"{each['id']}-group", "class": "single", "title": each["title"], "props": each["props"], "controls": [each]}
            for each in children]


def page(name: str, prefix: str, text: str) -> tuple[list[dict], str]:
    """The groups of a page, and the text they come from: the page without its Contents and its heading marks."""
    found = []
    contents = 0
    for section in sections_of(text):
        # The Contents and the headings it lists, which are headings too, down to the next heading as high as it.
        if section["title"].strip().lower() == "contents":
            contents = section["depth"]
        elif contents and section["depth"] <= contents:
            contents = 0
        if not contents:
            found.append(section)
    front: list[dict] = []
    clauses: list[tuple[str, str, list[dict]]] = []
    back: list[dict] = []
    for section in found:
        title = section["title"].strip()
        match = NUMBERED.fullmatch(title) if title else None
        if match:
            clauses.append((match[1], strip(match[2]), [section]))
        elif title.lower() in PARTS and clauses:
            clauses[-1][2].append(section)
        elif clauses and title.lower() == "bibliography":
            back.append(section)
        elif back:
            back.append(section)
        elif clauses and title:
            raise Failure(f"an unnumbered heading among the clauses: {title}")
        else:
            front.append(section)
    source = "\n".join(line for section in found for line in [section["title"], *section["lines"]])
    groups = []
    parts = [{"id": f"{prefix}-front_{index}", "name": "overview", **({"title": section["title"].strip()} if section["title"] else {}),
              **({"prose": body(section["lines"])} if body(section["lines"]) else {})}
             for index, section in enumerate(front) if section["title"] or body(section["lines"])]
    if parts:
        groups.append({"id": f"{prefix}-front", "class": "front-matter", "title": parts[0].get("title", name), "parts": parts})
    groups += grouped(tree(prefix, clauses))
    if back:
        groups.append({"id": f"{prefix}-bibliography", "class": "back-matter", "title": back[0]["title"].strip(),
                       "parts": [{"id": f"{prefix}-bibliography_{index}", "name": "item", "prose": line.strip()}
                                 for index, line in enumerate((line for section in back for line in section["lines"] if line.strip()), 1)]})
    return groups, source


def spoken(value) -> list[str]:
    """Every word of the catalog, labels included, in the order the catalog has them."""
    if isinstance(value, list):
        return [word for each in value for word in spoken(each)]
    out = []
    for prop in value.get("props", []) if value.get("class") != "single" else []:
        if prop["name"] == "label":
            out += words_of(prop["value"])
    # The title of the front matter is its first heading, which its first part says; a group of one repeats its control.
    if value.get("class") not in ("front-matter", "single"):
        out += words_of(value.get("title", ""))
    out += words_of(value.get("prose", ""))
    for key in ("parts", "groups", "controls"):
        out += spoken(value.get(key, []))
    return out


def check(name: str, source: str, groups: list[dict]) -> None:
    def spaced(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip()

    whole = spaced(source)

    def visit(value) -> None:
        if isinstance(value, list):
            for each in value:
                visit(each)
        elif isinstance(value, dict):
            for paragraph in re.split(r"\n\s*\n", value.get("prose", "")):
                if spaced(paragraph) not in whole:
                    raise Failure(f"this paragraph is not in the source: {paragraph}")
            for each in value.values():
                visit(each)

    visit(groups)
    official, ours = words_of(re.sub(r"(?m)^#+\s", "", source)), spoken(groups)
    if official != ours:
        at = next((i for i, (a, b) in enumerate(zip(official, ours)) if a != b), min(len(official), len(ours)))
        raise Failure(f"the words differ: official {official[max(at - 5, 0):at + 8]} catalog {ours[max(at - 5, 0):at + 8]}")


def build(name: str, facts: dict, folder: Path) -> dict:
    [(file, digest)] = facts["sha256"].items()
    text = verify(folder / file, digest).decode("utf-8-sig")
    groups, source = page(name, facts["prefix"], text)
    check(name, source, groups)
    return {
        "catalog": {
            "uuid": facts["uuid"],
            "metadata": {
                "title": facts["title"],
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [{"name": "source-commit", "ns": NS, "value": facts["commit"]},
                          {"name": "source-sha256", "ns": NS, "value": digest, "remarks": file}],
                "links": [{"href": facts["url"], "rel": "canonical"}, {"href": facts["licence"], "rel": "license"}],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def summary(catalog: dict) -> str:
    def controls(value) -> list[dict]:
        if isinstance(value, list):
            return [each for inner in value for each in controls(inner)]
        return value.get("controls", []) + controls(value.get("groups", [])) + [inner for each in value.get("controls", []) for inner in controls(each)]

    found = controls(catalog["catalog"]["groups"])
    return f"requirements {sum(each['class'] == 'requirement' for each in found)}, clauses {len(found)}, word for word"
