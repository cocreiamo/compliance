"""NIST publications that NIST also puts on pages.nist.gov as HTML, such as SP 800-63-4, word for word from the page
that holds a whole volume, at a pinned commit of the GitHub repository that serves it.

The text is what lies in the page's `<div class="container">`: the navigation, the switch between one page and many,
and the footer are the frame of the site, and so is the date the page was built, a paragraph before the first heading.
Each top heading (<h1>) is a group, each heading below it a control, nested as the headings nest. The headings carry
no numbers: NIST puts the number of a chapter, or the letter of an appendix, in their `data-section`, and the reader
counts the sections below it, as the PDF numbers them (3.1.1, A.2); the number is the `label` and names the control,
`sp800-63b-3.1.1`. A chapter with no number, such as the Abstract or the References, is named after its anchor.
Lists, tables, definitions and quotations are parts, as the Bikeshed reader makes them. Each control has a `keyword`
for each term that its own text sets in bold capitals, as its Notations define them: SHALL, SHOULD NOT, MAY, NEED NOT.
"""

from __future__ import annotations

import re
import urllib.request
import uuid
from pathlib import Path

from bikeshed import every, finish, flat, prune, said
from common import NS, Failure, difference, sha256, verify
from wcag import Node, clean, parse, spaced, words

READS = ("nist-pages",)

HEADING = re.compile(r"h([1-6])")
KEYWORDS = ("SHALL NOT", "SHALL", "SHOULD NOT", "SHOULD", "MAY", "NEED NOT", "CAN", "CANNOT")
BUILT = re.compile(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun), \d{1,2} \w{3} \d{4} \d{2}:\d{2}:\d{2} [+-]\d{4}")


def text_nodes(root: Node) -> list:
    container = root.find(lambda node: node.tag == "div" and "container" in node.classes())
    if container is None:
        raise Failure('the page has no <div class="container">')
    row = next((child for child in container.elements() if child.tag == "div" and "row" in child.classes()), None)
    nodes = list(row.children if row is not None else container.children)
    # The date the page was built, before the first heading.
    first = next((i for i, child in enumerate(nodes) if isinstance(child, Node)), None)
    if first is not None and nodes[first].tag == "p" and BUILT.fullmatch(clean(spaced(nodes[first]))):
        del nodes[first]
    return nodes


def unframed(node: Node) -> None:
    """Drop what the page holds for the site or for the PDF, not as text: the link icon after each heading, and the
    instructions to LaTeX, such as `\\clearpage`, in a `latex-literal` block. The footnotes keep their text, as a list
    where the page puts them."""
    kept: list = []
    for child in node.children:
        if isinstance(child, Node):
            if (child.tag == "a" and "header-link" in child.classes()) or "latex-literal" in child.attrs:
                continue
            if child.tag == "div" and "footnotes" in child.classes():
                unframed(child)
                kept += child.children
                continue
            unframed(child)
        kept.append(child)
    node.children = kept


def bold_keywords(body: list) -> list[str]:
    found: list[str] = []

    def visit(node) -> None:
        if not isinstance(node, Node):
            return
        if node.tag in ("strong", "b") and clean(spaced(node)) in KEYWORDS:
            found.append(clean(spaced(node)))
        for child in node.children:
            visit(child)

    for each in body:
        visit(each)
    return list(dict.fromkeys(found))


def tree(nodes: list, prefix: str, canonical: str) -> list[dict]:
    """Groups for the chapters and controls for their sections, numbered as the PDF numbers them."""
    groups: list[dict] = []
    stack: list[tuple[int, dict, list]] = []
    counters: list[int] = []
    chapter = ""
    used: set[str] = set()
    for child in flat(nodes):
        match = HEADING.fullmatch(child.tag) if isinstance(child, Node) else None
        if match is None:
            if not stack:
                if isinstance(child, str) and not child.strip():
                    continue
                raise Failure(f"text before the first heading: {clean(spaced(child) if isinstance(child, Node) else child)[:80]!r}")
            stack[-1][2].append(child)
            continue
        level = int(match[1])
        anchor = child.attrs.get("id")
        if not anchor:
            raise Failure(f"a heading with no id: {clean(spaced(child))!r}")
        if level == 1:
            chapter = child.attrs.get("data-section", "")
            counters = []
            label = chapter
        else:
            if not stack:
                raise Failure(f"a section before the first chapter: {clean(spaced(child))!r}")
            if child.attrs.get("data-section", chapter) != chapter:
                raise Failure(f"{anchor}: in chapter {chapter!r}, but its data-section is {child.attrs['data-section']!r}")
            depth = level - 1
            if depth > len(counters) + 1:
                raise Failure(f"{anchor}: a heading that skips a level")
            counters = counters[:depth] + [0] * (depth - len(counters[:depth]))
            counters[depth - 1] += 1
            label = ".".join([chapter or "0", *map(str, counters)]) if chapter else ""
        while stack and stack[-1][0] >= level:
            stack.pop()
        identifier = f"{prefix}-{label.lower() if label else anchor.lower()}"
        if identifier in used:
            raise Failure(f"two headings have the identifier {identifier}")
        used.add(identifier)
        item: dict = {"id": identifier, "title": clean(spaced(child))}
        if label:
            item["props"] = [{"name": "label", "value": label}]
        item["links"] = [{"href": f"{canonical}#{anchor}", "rel": "reference"}]
        if not stack:
            if level != 1:
                raise Failure(f"a chapter that is not <h1>: {item['title']!r}")
            groups.append(item)
        else:
            stack[-1][1].setdefault("controls", []).append(item)
        stack.append((level, item, []))
        item["_body"] = stack[-1][2]
    for group in groups:
        keyworded(group)
        finish(group, "overview")
    return groups


def keyworded(item: dict) -> None:
    keywords = bold_keywords(item["_body"])
    if keywords:
        item["props"] = item.get("props", []) + [{"name": "keyword", "ns": NS, "value": value} for value in keywords]
    for each in item.get("controls", []):
        keyworded(each)


def build(name: str, facts: dict, folder: Path) -> dict:
    html = verify(folder / facts["file"], facts["sha256"][facts["file"]]).decode("utf-8")
    root = parse(html)
    prune(root)
    unframed(root)
    nodes = text_nodes(root)
    groups = tree(nodes, facts["prefix"], facts["canonical"])
    official = [word for node in nodes for word in words(clean(spaced(node) if isinstance(node, Node) else node))]
    ours = [word for group in groups for word in said(group)]
    if ours != official:
        raise Failure(difference(official, ours))
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [{"name": "source-sha256", "ns": NS, "value": value, "remarks": file} for file, value in facts["sha256"].items()],
                "links": [{"href": facts["canonical"], "rel": "canonical"}, {"href": facts["url"], "rel": "alternate"}],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Download the page at the pinned commit, and record its SHA-256."""
    request = urllib.request.Request(facts["url"], headers={"User-Agent": "compliance-catalogs"})
    with urllib.request.urlopen(request, timeout=120) as response:
        content = response.read()
    (folder / facts["file"]).write_bytes(content)
    facts["sha256"][facts["file"]] = sha256(content)


def summary(catalog: dict) -> str:
    groups = catalog["catalog"]["groups"]
    controls = every([control for group in groups for control in group.get("controls", [])])
    keyworded_ = sum(1 for control in controls if any(prop["name"] == "keyword" for prop in control.get("props", [])))
    return f"chapters {len(groups)}, sections {len(controls)}, with keywords {keyworded_}, word for word"
