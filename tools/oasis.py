"""OASIS specifications published from Word, word for word: the HTML that OASIS publishes, compared with the
authoritative .docx.

One control for each paragraph, list, block of code or table of the numbered sections, named after its section and
its place in it, counted here: `odata-13.2.1-2` is the second block of section 13.2.1. List items are parts with their
number. The front matter, the table of contents and the appendices are left out. The official profiles are the
conformance levels that the specification names in the sections listed in source.json: each is the text of its
section, with the levels it says a service MUST conform to.
"""

from __future__ import annotations

import re
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import zipfile
from io import BytesIO
from pathlib import Path

from common import NS, Failure, difference, sha256, verify
from wcag import Node, clean, inline_all, parse

READS = ("oasis-word",)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
HEADING = re.compile(r"^h([1-6])$")
LIST = re.compile(r"^MsoListParagraph")
CODE = {"Code", "SourceCode"}
MARKER = re.compile(r"^\s*((?:\d+\.)+|(?:[a-z]|[ivx]+)\.|[·•o§\uf0b7])\s+")


def anchors(node: Node) -> list[str]:
    out = []
    for child in node.elements():
        if child.tag == "a" and child.attrs.get("name"):
            out.append(child.attrs["name"])
        out += anchors(child)
    return out


def automatic(node: Node) -> tuple[str, str] | None:
    """The number or bullet that Word gives a paragraph by itself, and the rest of its text. Word writes it as text
    followed by a span of 7 points that holds only spaces."""
    before: list[str] = []
    found = [False]

    def visit(current: Node) -> None:
        for child in current.children:
            if found[0]:
                return
            if isinstance(child, str):
                before.append(child)
            elif child.tag == "span" and "font:7.0pt" in child.attrs.get("style", "").replace(" ", "") and not clean(inline_all(child)):
                found[0] = True
                return
            else:
                visit(child)

    visit(node)
    marker = clean("".join(before))
    if not found[0] or not MARKER.match(marker + " "):
        return None
    whole = text(node)
    if not whole.startswith(marker):
        raise Failure(f"the number {marker!r} is not at the start of {whole[:60]!r}")
    return marker, whole[len(marker):].strip()


def own(item: Node) -> str:
    """The text of a list item without the lists inside it, which are items of their own."""
    return clean("".join(child if isinstance(child, str) else ("" if child.tag in ("ul", "ol") else inline_all(child)) for child in item.children))


def text(node: Node) -> str:
    return clean(inline_all(node))


def blocks_of(body: list[Node]) -> list[dict]:
    """The blocks of the body in order: headings, paragraphs, lists, code, captions and tables."""
    out: list[dict] = []
    for node in body:
        classes = node.attrs.get("class", "")
        heading = HEADING.match(node.tag)
        if heading:
            out.append({"kind": "heading", "depth": int(heading[1]), "text": text(node), "anchors": anchors(node)})
        elif node.tag == "p" and classes in CODE:
            line = inline_all(node).replace("\xa0", " ").rstrip()
            if out and out[-1]["kind"] == "code" and not out[-1].get("whole"):
                out[-1]["lines"].append(line)
            else:
                out.append({"kind": "code", "lines": [line]})
        elif node.tag == "p" and automatic(node) is not None:
            marker, item = automatic(node)
            entry = {"marker": marker, "text": item}
            if out and out[-1]["kind"] == "list":
                out[-1]["items"].append(entry)
            else:
                out.append({"kind": "list", "items": [entry]})
        elif node.tag in ("ul", "ol"):
            # Word nests a list in a list without an item around it: every item, at any depth, in order.
            items = [{"marker": "·", "text": own(li)} for li in walk(node, "li")]
            out.append({"kind": "list", "items": items})
        elif node.tag == "pre":
            out.append({"kind": "code", "whole": True, "lines": inline_all(node).replace("\xa0", " ").rstrip().split("\n")})
        elif node.tag == "table":
            rows = [[text(cell) for cell in row.elements() if cell.tag in ("td", "th")] for row in walk(node, "tr")]
            out.append({"kind": "table", "rows": rows})
        elif node.tag == "p":
            value = text(node)
            if value:
                out.append({"kind": "paragraph", "text": value, "caption": classes == "MsoCaption"})
        elif node.tag == "div":
            out += blocks_of(node.elements())
        elif node.tag not in ("br", "span", "a", "b"):
            raise Failure(f"unexpected <{node.tag} class={classes!r}>")
    return out


def walk(node: Node, tag: str) -> list[Node]:
    out = []
    for child in node.elements():
        if child.tag == tag:
            out.append(child)
        out += walk(child, tag)
    return out


def flat(nodes: list[Node]) -> list[Node]:
    """Word wraps headings and code in a div for their border: the div is not part of the text."""
    out = []
    for node in nodes:
        if node.tag == "div" and not node.attrs.get("class"):
            out += flat(node.elements())
        else:
            out.append(node)
    return out


def body_of(root: Node, last: str) -> list[Node]:
    """The nodes from the first chapter to the end of the chapter named in source.json."""
    section = root.find(lambda node: node.tag == "div" and node.attrs.get("class", "").startswith("WordSection") and node.find(lambda inner: inner.tag == "h1") is not None)
    if section is None:
        raise Failure("no chapter in the HTML")
    nodes = flat(section.elements())
    start = next(index for index, node in enumerate(nodes) if node.tag == "h1")
    end = next((index for index, node in enumerate(nodes) if index > start and node.tag == "p" and "AppendixHeading1" in node.attrs.get("class", "")), len(nodes))
    chosen = nodes[start:end]
    titles = [text(node) for node in chosen if node.tag == "h1"]
    if not titles or not re.sub(r"^\d+\s*", "", titles[-1]) == last:
        raise Failure(f"the last chapter is {titles[-1] if titles else None!r}, not {last!r}")
    return chosen


def statement(block: dict, identifier: str) -> dict:
    out: dict = {"id": f"{identifier}_smt", "name": "statement"}
    if block["kind"] == "paragraph":
        out["prose"] = block["text"]
    elif block["kind"] == "code":
        out["prose"] = "```\n" + "\n".join(block["lines"]).strip("\n") + "\n```"
    elif block["kind"] == "list":
        out["parts"] = [
            {"id": f"{identifier}_smt.{index}", "name": "item", "props": [{"name": "label", "value": item["marker"]}], "prose": item["text"]}
            for index, item in enumerate(block["items"], 1)
        ]
    elif block["kind"] == "table":
        out["parts"] = [
            {"id": f"{identifier}_smt.{index}", "name": "item", "prose": " | ".join(row)}
            for index, row in enumerate(block["rows"], 1) if any(row)
        ]
    return out


def groups_of(blocks: list[dict], prefix: str, canonical: str) -> list[dict]:
    """One group for each section, in the order of the text."""
    groups: list[dict] = []
    for block in blocks:
        if block["kind"] == "heading":
            match = re.match(r"^(\d+(?:\.\d+)*)\s+(.*)$", block["text"])
            if not match:
                raise Failure(f"a heading without its number: {block['text']!r}")
            named = [name for name in block["anchors"] if name.startswith("sec_")] or block["anchors"]
            groups.append({
                "id": f"{prefix}-section-{match[1]}",
                "title": f"{match[1]} {match[2]}",
                "links": [{"href": f"{canonical}#{named[0]}", "rel": "reference"}] if named else [],
                "controls": [],
                "_number": match[1],
            })
            continue
        if not groups:
            raise Failure("text before the first chapter")
        group = groups[-1]
        number = group["_number"]
        place = len(group["controls"]) + 1
        identifier = f"{prefix}-{number}-{place}"
        group["controls"].append({
            "id": identifier,
            "title": group["title"].split(" ", 1)[1],
            "props": [{"name": "label", "value": f"Section {number}, block {place}"}],
            "links": group["links"],
            "parts": [statement(block, identifier)],
        })
    for group in groups:
        del group["_number"]
        if not group["links"]:
            del group["links"]
        if not group["controls"]:
            del group["controls"]
    return groups


def words(value: str) -> list[str]:
    return re.findall(r"\w+", value.replace("\xa0", " "))


def html_words(blocks: list[dict]) -> list[str]:
    """The words of the body as the .docx holds them: Word numbers headings and lists by itself."""
    out = []
    for block in blocks:
        if block["kind"] == "heading":
            out += words(re.sub(r"^\d+(?:\.\d+)*\s+", "", block["text"]))
        elif block["kind"] == "paragraph":
            out += words(block["text"])
        elif block["kind"] == "code":
            out += [word for line in block["lines"] for word in words(line)]
        elif block["kind"] == "list":
            out += [word for item in block["items"] for word in words(item["text"])]
        elif block["kind"] == "table":
            out += [word for row in block["rows"] for cell in row for word in words(cell)]
    return out


def docx_words(content: bytes, first: str, last_after: str) -> list[str]:
    """The words of the authoritative .docx, from the first chapter to the first appendix."""
    with zipfile.ZipFile(BytesIO(content)) as archive:
        document = ET.fromstring(archive.read("word/document.xml"))
    paragraphs = []
    for paragraph in document.iter(f"{W}p"):
        style = paragraph.find(f"{W}pPr/{W}pStyle")
        runs = []
        for node in paragraph.iter():
            if node.tag == f"{W}t":
                runs.append(node.text or "")
            elif node.tag in (f"{W}tab", f"{W}br", f"{W}cr"):
                runs.append(" ")
            elif node.tag == f"{W}noBreakHyphen":
                runs.append("-")
        paragraphs.append((style.get(f"{W}val") if style is not None else "", "".join(runs)))
    start = next(index for index, (style, value) in enumerate(paragraphs) if style == "Heading1" and value.strip() == first)
    end = next(index for index, (style, _) in enumerate(paragraphs) if index > start and style == last_after)
    return [word for _, value in paragraphs[start:end] for word in words(value)]


def profiles_of(groups: list[dict], prefix: str, levels: dict[str, str]) -> dict[str, list[str]]:
    """Each conformance level: the controls of its section, and of each level it says a service MUST conform to."""
    by_number = {group["id"].removeprefix(f"{prefix}-section-"): group for group in groups}
    named: dict[str, list[str]] = {}
    for name, number in levels.items():
        group = by_number.get(number)
        if group is None:
            raise Failure(f"no section {number} for the level {name}")
        named[number] = []
        for control in group.get("controls", []):
            for item in control["parts"][0].get("parts", []):
                level = re.match(r"MUST conform to (?:at least )?the (OData 4\.01? \w+ Conformance Level)\b", item["prose"])
                if level:
                    named[number].append(level[1])
    title_of = {group["title"].split(" ", 1)[1]: number for number, group in by_number.items()}

    def needs(number: str, seen: set[str]) -> list[str]:
        if number in seen:
            return []
        seen.add(number)
        out = [number]
        for level in named.get(number, []):
            if level not in title_of:
                raise Failure(f"section {number} names the level {level!r}, which has no section")
            out += needs(title_of[level], seen)
        return out

    out = {}
    for name, number in levels.items():
        wanted = needs(number, set())
        out[name] = [control["id"] for group in groups if group["id"].removeprefix(f"{prefix}-section-") in wanted for control in group.get("controls", [])]
    return out


def notices_of(root: Node) -> str:
    """The Notices of the front matter, which OASIS asks to be included on every copy, word for word."""
    # The heading "Notices" and the next heading of its kind, "Table of Contents", hold them between them.
    paragraphs = walk(root, "p")
    start = next((index for index, node in enumerate(paragraphs) if node.attrs.get("class") == "Notices" and text(node) == "Notices"), None)
    if start is None:
        raise Failure("the specification has no Notices")
    end = next(index for index, node in enumerate(paragraphs) if index > start and node.attrs.get("class") == "Notices")
    out = [text(node) for node in paragraphs[start + 1:end] if text(node)]
    if not out or not out[0].startswith("Copyright ©") or "copyright notice and this section are included" not in " ".join(out):
        raise Failure("the Notices are not where OASIS puts them")
    return "\n\n".join(out)


def build(name: str, facts: dict, folder: Path) -> dict:
    html = verify(folder / facts["html"]["file"], facts["html"]["sha256"]).decode(facts["html"]["encoding"])
    document = verify(folder / facts["docx"]["file"], facts["docx"]["sha256"])
    root = parse(html)
    blocks = blocks_of(body_of(root, facts["last"]))
    groups = groups_of(blocks, facts["prefix"], facts["html"]["url"])
    official, ours = docx_words(document, facts["first"], "AppendixHeading1"), html_words(blocks)
    if official != ours:
        raise Failure(difference(official, ours))
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
                "last-modified": facts["modified"],
                "version": facts["status"],
                "oscal-version": "1.1.2",
                "props": [
                    {"name": "source-sha256", "value": facts[kind]["sha256"], "ns": NS, "remarks": facts[kind]["file"]}
                    for kind in ("html", "docx")
                ],
                "links": [{"href": facts["docx"]["url"], "rel": "canonical", "text": f"{facts['title']}, {facts['status']} (authoritative)"}],
                "remarks": (
                    f"Generated word for word from {facts['html']['url']} by tools/build.py and compared with the authoritative "
                    f"{facts['docx']['url']}. Block numbers are counted here, not official. The Notices of the "
                    f"specification follow.\n\n{notices_of(root)}"
                ),
            },
            "groups": groups,
        }
    }


def profiles(name: str, facts: dict, catalog: dict) -> dict[str, dict]:
    groups = catalog["catalog"]["groups"]
    prefix = facts["prefix"]
    chosen = profiles_of(groups, prefix, facts["levels"])
    out = {}
    for level, ids in chosen.items():
        number = facts["levels"][level]
        title = next(group["title"] for group in groups if group["id"] == f"{prefix}-section-{number}")
        out[f"{name}-{level}"] = {
            "profile": {
                "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}/{level}")),
                "metadata": {
                    "title": f"{facts['title']}: {title.split(' ', 1)[1]} — OSCAL Profile",
                    "last-modified": facts["modified"],
                    "version": facts["status"],
                    "oscal-version": "1.1.2",
                    "links": [{"href": f"{facts['html']['url']}#{next(iter(g['links'][0]['href'].split('#')[1:]), '')}", "rel": "reference"}
                              for g in groups if g["id"] == f"{prefix}-section-{number}" and g.get("links")],
                    "remarks": (
                        f"Section {title} as the specification defines it: its text, and that of each level it says a service "
                        "MUST conform to. Generated by tools/build.py."
                    ),
                },
                "imports": [{"href": f"../../catalogs/{name}/catalog.json", "include-controls": [{"with-ids": ids}]}],
            }
        }
    return out


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Download the HTML and the authoritative .docx, and record their SHA-256 in facts."""
    for kind in ("html", "docx"):
        with urllib.request.urlopen(facts[kind]["url"], timeout=120) as response:
            content = response.read()
        (folder / facts[kind]["file"]).write_bytes(content)
        facts[kind]["sha256"] = sha256(content)


def summary(catalog: dict) -> str:
    return f"controls {sum(len(group.get('controls', [])) for group in catalog['catalog']['groups'])}, word for word"
