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

READS = ("rfc",)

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
        if node.get("format") == "none":
            return own
        if node.get("target") not in references:
            # Inside the document: its own words, and where they point when they do not say it, as the RFC Editor renders it.
            derived = node.get("derivedContent", "")
            if own and derived and own != derived and node.get("format") != "none":
                return f"{own} ({derived})"
            return own or derived
        cite = f"[{node.get('derivedContent') or node.get('target')}]"
        if section := node.get("section"):
            form = node.get("sectionFormat", "of")
            where = f"{'Appendix' if section[0].isalpha() else 'Section'} {section}"
            if form == "of":
                cite = f"{where} of {cite}"
            elif form == "comma":
                cite = f"{cite}, {where}"
            elif form == "parens":
                cite = f"{cite} ({where})"
            elif form == "bare":
                if own:
                    # Words of its own with a bare section: the number, then the words.
                    return f"{section} ({own})"
                cite = section
            else:
                raise Failure(f"unknown sectionFormat {form!r}")
        return f"{own} {cite}" if own else cite
    if node.tag == "eref":
        own = inline(node, references).strip()
        target = node.get("target", "")
        if own and own != target and node.get("brackets") == "none":
            # A link with words of its own: the plain text gives its address after them.
            return f"{own} ({target})"
        if own:
            return own
        return f"<{target}>" if node.get("brackets") == "angle" else target
    if node.tag in BLOCKS:
        raise Failure(f"block <{node.tag}> inside text at {node.get('pn')}")
    if node.tag == "sup":
        # The plain text writes a power as 2^31.
        return "^" + inline(node, references)
    return inline(node, references)


def text(node: ET.Element, references: set[str]) -> str:
    """A list item or quotation: its paragraphs joined, or its own text. Lists inside keep their numbers and terms."""
    blocks = [child for child in node if child.tag in BLOCKS]
    if not blocks:
        return clean(inline(node, references))
    out = []
    for child in blocks:
        if child.tag in ("ul", "ol"):
            for index, li in enumerate(child.findall("li"), 1):
                out.append(f"{marker(child, li, index)} {text(li, references)}" if child.tag == "ol" else text(li, references))
        elif child.tag == "dl":
            for term, definition in zip(child.findall("dt"), child.findall("dd")):
                out.append(f"{clean(inline(term, references))} {text(definition, references)}")
        elif child.tag in ("sourcecode", "artwork"):
            out.append(clean(child.text or ""))
        else:
            out.append(text(child, references) if child.tag in ("blockquote", "aside") else clean(inline(child, references)))
    return " ".join(out)


def marker(node: ET.Element, li: ET.Element, index: int) -> str:
    """The number or letter of an item of an ordered list, as the official text shows it."""
    if counter := li.get("derivedCounter"):
        return counter
    number = int(node.get("start", "1")) + index - 1
    kind = node.get("type", "1")
    if kind == "1":
        return f"{number}."
    if kind in ("a", "A") and number <= 26:
        letter = chr(ord("a") + number - 1)
        return f"{letter.upper() if kind == 'A' else letter}."
    raise Failure(f"{node.get('pn')}: ordered list of type {kind!r}")


def items(node: ET.Element, prefix: str, references: set[str]) -> list[dict]:
    parts = []
    if node.tag == "ul":
        for index, li in enumerate(node.findall("li"), 1):
            parts.append({"id": f"{prefix}.{index}", "name": "item", "prose": text(li, references)})
    elif node.tag == "ol":
        for index, li in enumerate(node.findall("li"), 1):
            parts.append({
                "id": f"{prefix}.{index}", "name": "item",
                "props": [{"name": "label", "value": marker(node, li, index)}],
                "prose": text(li, references),
            })
    elif node.tag == "dl":
        for index, (term, definition) in enumerate(zip(node.findall("dt"), node.findall("dd")), 1):
            parts.append({
                "id": f"{prefix}.{index}", "name": "item",
                "props": [{"name": "label", "value": clean(inline(term, references))}],
                "prose": text(definition, references),
            })
    elif node.tag in ("blockquote", "aside"):
        for child in (child for child in node if child.tag in BLOCKS):
            identifier = f"{prefix}.{len(parts) + 1}"
            if child.tag in ("ul", "ol", "dl"):
                # A list in a quotation: one part for the list, its items inside.
                parts.append({"id": identifier, "name": "item", "parts": items(child, identifier, references)})
            else:
                parts.append({"id": identifier, "name": "item", "prose": clean(inline(child, references))})
        if not parts and clean(inline(node, references)):
            # A quotation of words alone, with no paragraph around them.
            parts.append({"id": f"{prefix}.1", "name": "item", "prose": clean(inline(node, references))})
    elif node.tag == "table":
        for index, row in enumerate(node.iter("tr"), 1):
            cells = [clean(inline(cell, references)) for cell in row if cell.tag in ("th", "td")]
            parts.append({"id": f"{prefix}.{index}", "name": "item", "prose": " | ".join(cells)})
    return parts


def control(node: ET.Element, title: str, references: set[str], tables: list[str], rfc: int) -> dict:
    anchor = node.get("pn") or ""
    if node.tag == "figure":
        match = re.fullmatch(r"figure-(\d+)", anchor)
        if not match:
            raise Failure(f"<figure> without an official anchor: {anchor!r}")
        label = f"Figure {match[1]}"
        if (name := node.find("name")) is not None:
            label += f": {clean(inline(name, references))}"
        # An artset gives the same drawing more than once: the plain text shows its ASCII art.
        arts = [child for child in node if child.tag in ("artwork", "sourcecode")] + [
            art for artset in node.findall("artset") for art in artset.findall("artwork") if art.get("type") == "ascii-art"
        ]
        if not arts:
            raise Failure(f"{anchor}: a figure with no artwork")
        prose = "\n\n".join("```\n" + (art.text or "").strip("\n") + "\n```" for art in arts)
        return {
            "id": f"rfc{rfc}-figure-{match[1]}",
            "title": title,
            "props": [{"name": "label", "value": label}],
            "links": [{"href": f"https://www.rfc-editor.org/rfc/rfc{rfc}#{anchor}", "rel": "reference"}],
            "parts": [{"id": f"rfc{rfc}-figure-{match[1]}_smt", "name": "statement", "prose": prose}],
        }
    if node.tag == "table":
        tables.append(anchor)
        number = len(tables)
        identifier, label = f"rfc{rfc}-table-{number}", f"Table {number}"
        if (name := node.find("name")) is not None:
            label += f": {clean(inline(name, references))}"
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
        elif child.tag not in ("name", "iref"):
            raise Failure(f"section {number}: unexpected <{child.tag}>")
    if not result["controls"]:
        if not below:
            raise Failure(f"section {number} has no text")
        # A section that is only a heading for its subsections: OSCAL wants no empty list.
        del result["controls"]
    return [result, *below]


def words(value: str) -> list[str]:
    # The plain text marks emphasis as _words_: underscores at the edges of a word are not part of it.
    return re.findall(r"[^\W_]+(?:_+[^\W_]+)*", value)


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
            if re.fullmatch(r"rfc\d+-figure-\d+", item["id"]):
                # The caption follows the artwork.
                said += words(item["props"][0]["value"])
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
    caption = False
    for line in lines[starts[-1]:ends[-1]]:
        if table is None and re.match(r"^\s*\+=+\+", line):
            table = []
        if table is None:
            out += words(line)
            continue
        if caption and not line.strip():
            # The caption ends at the first blank line; it may wrap.
            out += ["<table>", *sorted(table)]
            table, caption = None, False
            continue
        table += words(line)
        if re.match(r"^\s*Table \d+(?::.*)?$", line):
            caption = True
    if table is not None:
        raise Failure("a table in the plain text has no caption")
    return out


def join(official: list[str], broken: list[str]) -> list[str]:
    """Words the official plain text breaks across two lines, as source.json names them ("Aut|hors"), made whole again.

    Each must be found exactly once, so that a list made for one text says nothing about another."""
    for each in broken:
        head, tail = each.split("|")
        found = [i for i in range(len(official) - 1) if official[i] == head and official[i + 1] == tail]
        if len(found) != 1:
            raise Failure(f"the broken word {each!r} is found {len(found)} times in the plain text")
        official = official[:found[0]] + [head + tail] + official[found[0] + 2:]
    return official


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
    official, ours = join(body(plain, first, facts["sections"]), facts.get("broken", [])), catalog_words(groups)
    if official != ours:
        raise Failure(difference(official, ours))
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/rfc{facts['rfc']}")),
            "metadata": {
                "title": f"RFC {facts['rfc']}{f" ({facts['series']})" if 'series' in facts else ''} — {facts['title']} — OSCAL Catalog",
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
    return f"controls {sum(len(group.get('controls', [])) for group in catalog['catalog']['groups'])}, word for word"
