"""RFCs, word for word from the official XML of the RFC Editor, compared with the official plain text.

One control for each paragraph, list, definition list, quotation, example or table of the body, named after its
official anchor; list items are parts of it. Nothing is rewritten, so nothing here says who a requirement applies to.
"""

from __future__ import annotations

import re
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from common import NS, Failure, difference, sha256, verify

BLOCKS = {"t", "ul", "ol", "dl", "blockquote", "sourcecode", "artwork", "figure", "table", "aside"}


def clean(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("\xa0", " ")).strip()


def inline(node: ET.Element, references: set[str]) -> str:
    """The text of a node as the RFC Editor renders it in the plain text."""
    out = [node.text or ""]
    for child in node:
        out.append(element(child, references))
        out.append(child.tail or "")
    return "".join(out)


def element(node: ET.Element, references: set[str]) -> str:
    if node.tag == "xref":
        own = inline(node, references).strip()
        if node.get("target") not in references:
            return own or node.get("derivedContent", "")
        cite = f"[{node.get('derivedContent') or node.get('target')}]"
        if section := node.get("section"):
            form = node.get("sectionFormat", "of")
            if form == "of":
                cite = f"Section {section} of {cite}"
            elif form == "comma":
                cite = f"{cite}, Section {section}"
            elif form == "parens":
                cite = f"{cite} (Section {section})"
            elif form == "bare":
                cite = section
            else:
                raise Failure(f"unknown sectionFormat {form!r}")
        return f"{own} {cite}" if own else cite
    if node.tag == "eref":
        own = inline(node, references).strip()
        target = node.get("target", "")
        if own:
            return own
        return f"<{target}>" if node.get("brackets") == "angle" else target
    if node.tag in BLOCKS:
        raise Failure(f"block <{node.tag}> inside text at {node.get('pn')}")
    return inline(node, references)


def text(node: ET.Element, references: set[str]) -> str:
    """A list item or quotation: its paragraphs joined, or its own text."""
    blocks = [child for child in node if child.tag in BLOCKS]
    if not blocks:
        return clean(inline(node, references))
    return " ".join(clean(inline(child, references)) for child in blocks)


def items(node: ET.Element, prefix: str, references: set[str]) -> list[dict]:
    parts = []
    if node.tag in ("ul", "ol"):
        for index, li in enumerate(node.findall("li"), 1):
            parts.append({"id": f"{prefix}.{index}", "name": "item", "prose": text(li, references)})
    elif node.tag == "dl":
        for index, (term, definition) in enumerate(zip(node.findall("dt"), node.findall("dd")), 1):
            parts.append({
                "id": f"{prefix}.{index}", "name": "item",
                "props": [{"name": "label", "value": clean(inline(term, references))}],
                "prose": text(definition, references),
            })
    elif node.tag == "blockquote":
        for index, child in enumerate(child for child in node if child.tag in BLOCKS):
            parts.append({"id": f"{prefix}.{index + 1}", "name": "item", "prose": clean(inline(child, references))})
    elif node.tag == "table":
        for index, row in enumerate(node.iter("tr"), 1):
            cells = [clean(inline(cell, references)) for cell in row if cell.tag in ("th", "td")]
            parts.append({"id": f"{prefix}.{index}", "name": "item", "prose": " | ".join(cells)})
    return parts


def control(node: ET.Element, title: str, references: set[str], tables: list[str], rfc: int) -> dict:
    anchor = node.get("pn") or ""
    if node.tag == "table":
        tables.append(anchor)
        number = len(tables)
        identifier, label = f"rfc{rfc}-table-{number}", f"Table {number}"
    else:
        match = re.fullmatch(r"section-([\d.]+)-(\d+)", anchor)
        if not match:
            raise Failure(f"<{node.tag}> without an official paragraph anchor: {anchor!r}")
        identifier, label = f"rfc{rfc}-{match[1]}-{match[2]}", f"Section {match[1]}, paragraph {match[2]}"
    statement: dict = {"id": f"{identifier}_smt", "name": "statement"}
    if node.tag == "t":
        statement["prose"] = clean(inline(node, references))
    elif node.tag in ("sourcecode", "artwork"):
        statement["prose"] = "```\n" + (node.text or "").strip("\n") + "\n```"
    else:
        statement["parts"] = items(node, statement["id"], references)
        if not statement["parts"]:
            raise Failure(f"{anchor}: <{node.tag}> gave no text")
    return {
        "id": identifier,
        "title": title,
        "props": [{"name": "label", "value": label}],
        "links": [{"href": f"https://www.rfc-editor.org/rfc/rfc{rfc}#{anchor}", "rel": "reference"}],
        "parts": [statement],
    }


def groups_of(section: ET.Element, references: set[str], tables: list[str], rfc: int) -> list[dict]:
    """One group for the section and one for each of its subsections, in the order of the text."""
    number = (section.get("pn") or "").removeprefix("section-")
    name = clean(inline(section.find("name"), references))
    result: dict = {"id": f"rfc{rfc}-section-{number}", "title": f"{number}. {name}", "controls": []}
    below: list[dict] = []
    for child in section:
        if child.tag == "section":
            below += groups_of(child, references, tables, rfc)
        elif child.tag in BLOCKS:
            if below:
                raise Failure(f"section {number}: text after a subsection")
            result["controls"].append(control(child, name, references, tables, rfc))
        elif child.tag != "name":
            raise Failure(f"section {number}: unexpected <{child.tag}>")
    if not result["controls"]:
        raise Failure(f"section {number} has no text")
    return [result, *below]


def words(value: str) -> list[str]:
    return re.findall(r"\w+", value)


def spoken(value: dict) -> list[str]:
    """Every word a catalog part holds, labels of list items included, in order."""
    out = []
    if value.get("name") == "item":
        out += [word for prop in value.get("props", []) for word in words(prop["value"])]
    out += words(value.get("prose", ""))
    for part in value.get("parts", []):
        out += spoken(part)
    return out


def catalog_words(groups: list[dict]) -> list[str]:
    out = []
    for each in groups:
        out += words(each["title"])
        for item in each.get("controls", []):
            said = [word for part in item["parts"] for word in spoken(part)]
            if re.fullmatch(r"rfc\d+-table-\d+", item["id"]):
                # The plain text wraps cells across lines, so a table is compared as a bag of words.
                said = ["<table>", *sorted(said + words(item["props"][0]["value"]))]
            out += said
    return out


def body(plain: str, first: str, sections: int) -> list[str]:
    """The words of the body of the plain text: from section 1 to the section after the last one."""
    lines = [
        line for line in plain.replace("\f", "\n").splitlines()
        if not re.match(r"^(\S.*\s{2,}\[Page \d+\]|RFC \d+\s{2,}\S.*\s{2,}\w+ \d{4})$", line)
    ]
    starts = [i for i, line in enumerate(lines) if line == f"1.  {first}"]
    ends = [i for i, line in enumerate(lines) if re.match(rf"^{sections + 1}\.  ", line)]
    if not starts or not ends:
        raise Failure("cannot find the body in the plain text")
    out: list[str] = []
    table: list[str] | None = None
    for line in lines[starts[-1]:ends[-1]]:
        if table is None and re.match(r"^\s*\+=+\+", line):
            table = []
        if table is None:
            out += words(line)
            continue
        table += words(line)
        if re.match(r"^\s*Table \d+$", line):
            out += ["<table>", *sorted(table)]
            table = None
    if table is not None:
        raise Failure("a table in the plain text has no caption")
    return out


def build(name: str, facts: dict, folder: Path) -> dict:
    root = ET.fromstring(verify(folder / facts["xml"]["file"], facts["xml"]["sha256"]))
    plain = verify(folder / facts["txt"]["file"], facts["txt"]["sha256"]).decode("utf-8")
    if root.get("number") != str(facts["rfc"]):
        raise Failure(f"the XML is RFC {root.get('number')}, not RFC {facts['rfc']}")
    references = {reference.get("anchor") for reference in root.iter("reference")}
    tables: list[str] = []
    sections = root.find("middle").findall("section")
    if len(sections) != facts["sections"]:
        raise Failure(f"expected {facts['sections']} sections, found {len(sections)}")
    groups = [each for section in sections for each in groups_of(section, references, tables, facts["rfc"])]
    # Word for word: nothing lost, added or moved between the official plain text and the catalog.
    first = clean(inline(sections[0].find("name"), references))
    official, ours = body(plain, first, facts["sections"]), catalog_words(groups)
    if official != ours:
        raise Failure(difference(official, ours))
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/rfc{facts['rfc']}")),
            "metadata": {
                "title": f"RFC {facts['rfc']} ({facts['series']}) — {facts['title']} — OSCAL Catalog",
                "last-modified": facts["modified"],
                "version": f"RFC {facts['rfc']}",
                "oscal-version": "1.1.2",
                "props": [
                    {"name": "source-sha256", "value": facts[kind]["sha256"], "ns": NS, "remarks": facts[kind]["file"]}
                    for kind in ("xml", "txt")
                ],
                "links": [{"href": facts["canonical"], "rel": "canonical", "text": f"RFC {facts['rfc']} at the RFC Editor"}],
                "remarks": (
                    "Generated word for word from the official XML of the RFC Editor by tools/build.py and "
                    "compared with the official plain text. The text is © IETF Trust and the persons identified as the "
                    "document authors."
                ),
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Download the official XML and plain text, and record their SHA-256 in facts."""
    for kind in ("xml", "txt"):
        with urllib.request.urlopen(facts[kind]["url"], timeout=120) as response:
            content = response.read()
        (folder / facts[kind]["file"]).write_bytes(content)
        facts[kind]["sha256"] = sha256(content)


def summary(catalog: dict) -> str:
    return f"controls {sum(len(group['controls']) for group in catalog['catalog']['groups'])}, word for word"
