"""W3C specifications made with ReSpec, word for word from the dated version on w3.org.

The text is the chapters that source.json names, as <section>s of the page; the abstract and status, the table of
contents, the references, the acknowledgements and the panels the page adds for its definitions are left out. Each
chapter is a group with its opening text; each section in it is a control, nested as the sections nest, named after
its anchor. A section the page marks as a role, a state or a property is a control of that class, and a deprecated one
says so. The keywords of RFC 2119 that the page marks are properties of the section that uses them. Notes, examples,
lists, definitions, code and tables are parts, in the order of the page.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

import bikeshed
from bikeshed import blocks, prune, said
from common import NS, Failure, difference, every, verify, words
from wcag import Node, clean, parse, spaced

READS = ("respec",)

HEADING = re.compile(r"h[2-6]")
KINDS = ("role", "state", "property")
KEPT = {*bikeshed.NAMED, "header-wrapper"}


def heading_of(section: Node) -> tuple[Node, Node]:
    """The heading of a section, and the element that holds it: the heading itself or the wrapper ReSpec adds. It is
    the first thing in the section."""
    first = section.elements()[0] if section.elements() else None
    if first is not None and HEADING.fullmatch(first.tag):
        return first, first
    if first is not None and "header-wrapper" in first.classes():
        found = next((each for each in first.elements() if HEADING.fullmatch(each.tag)), None)
        if found is not None:
            return found, first
    raise Failure(f"the section {section.attrs.get('id')!r} does not start with its heading")


def plain_wrappers(node: Node) -> None:
    """A <div> that ReSpec uses for layout (a role's description, a note's title) is read as a plain wrapper: only
    notes, examples and issues keep their name."""
    for index, child in enumerate(node.elements()):
        if child.tag == "section" and node.tag not in ("section", "body"):
            # A section inside the text of another, such as inside the description of a role, is read as part of
            # that text, where it stands; its heading is one of its paragraphs.
            child.tag = "div"
        if "header-wrapper" in child.classes() and not (node.tag == "section" and index == 0):
            # A heading inside the text of a section, such as the title of an example, is a paragraph of it.
            heading = next((each for each in child.elements() if HEADING.fullmatch(each.tag)), None)
            if heading is None:
                raise Failure("a header wrapper with no heading")
            child.tag, child.attrs, child.children = "p", {}, heading.children
            continue
        if child.tag == "div" and not (child.classes() & KEPT):
            child.attrs.pop("class", None)
        plain_wrappers(child)
    # The caption of a table, such as a role's "Characteristics:", is the paragraph before it.
    out: list = []
    for child in node.children:
        caption = next((each for each in child.elements() if each.tag == "caption"), None) if isinstance(child, Node) and child.tag == "table" else None
        if caption is not None:
            paragraph = Node("p", {})
            paragraph.children = caption.children
            child.children = [each for each in child.children if each is not caption]
            out.append(paragraph)
        out.append(child)
    node.children = out


def keywords_of(nodes: list) -> list[str]:
    found: list[str] = []

    def visit(node) -> None:
        if isinstance(node, Node) and node.tag != "section":
            if "rfc2119" in node.classes():
                found.append(clean(spaced(node)))
            for child in node.children:
                visit(child)

    for node in nodes:
        visit(node)
    return list(dict.fromkeys(found))


def item_of(section: Node, canonical: str, top: bool) -> dict:
    anchor = section.attrs.get("id")
    if not anchor:
        raise Failure(f"a section with no id: {clean(spaced(section))[:80]!r}")
    heading, holder = heading_of(section)
    item: dict = {"id": bikeshed.token(anchor)}
    kind = next((each for each in KINDS if each in section.classes()), None)
    if kind:
        item["class"] = kind
    item["title"] = clean(spaced(heading))
    props = []
    secno = heading.find(lambda node: "secno" in node.classes())
    if secno is not None and clean(spaced(secno)):
        props.append({"name": "label", "value": clean(spaced(secno))})
    if "deprecated" in section.classes():
        props.append({"name": "status", "ns": NS, "value": "deprecated"})
    body = [child for child in section.children if child is not holder and not (isinstance(child, Node) and child.tag == "section")]
    if any(isinstance(child, Node) and HEADING.fullmatch(child.tag) for child in body):
        raise Failure(f"{anchor}: a heading outside a section of its own")
    props += [{"name": "keyword", "ns": NS, "value": value} for value in keywords_of(body)]
    if props:
        item["props"] = props
    item["links"] = [{"href": f"{canonical}#{anchor}", "rel": "reference"}]
    name = "overview" if top else "statement"
    identifier = f"{item['id']}_{'ovw' if top else 'smt'}"
    prose, parts = blocks(body, identifier)
    if prose or parts:
        part: dict = {"id": identifier, "name": name}
        if prose:
            part["prose"] = prose
        if parts:
            part["parts"] = parts
        item["parts"] = [part]
    inner = [item_of(child, canonical, False) for child in section.elements() if child.tag == "section"]
    if inner:
        item["controls"] = inner
    return item


def build(name: str, facts: dict, folder: Path) -> dict:
    html = verify(folder / facts["html"]["file"], facts["html"]["sha256"]).decode("utf-8")
    root = parse(html)
    prune(root)
    plain_wrappers(root)
    body = root.find(lambda node: node.tag == "body")
    chapters = {child.attrs.get("id"): child for child in (body.elements() if body is not None else []) if child.tag == "section"}
    if missing := [each for each in facts["chapters"] if each not in chapters]:
        raise Failure(f"no such chapters in the page: {', '.join(missing)}")
    nodes = [chapters[each] for each in facts["chapters"]]
    groups = [item_of(node, facts["canonical"], True) for node in nodes]
    official = [word for node in nodes for word in words(clean(spaced(node)))]
    ours = [word for group in groups for word in said(group)]
    if ours != official:
        raise Failure(difference(official, ours))
    controls = [each for group in groups for each in every(group.get("controls", []))]
    counted = {kind: sum(1 for each in controls if each.get("class") == kind) for kind in KINDS}
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
                "last-modified": facts["modified"],
                "version": facts["status"],
                "oscal-version": "1.1.2",
                "props": [{"name": "source-sha256", "value": facts["html"]["sha256"], "ns": NS, "remarks": facts["html"]["file"]}],
                "links": [{"href": facts["canonical"], "rel": "canonical", "text": f"{facts['title']}, {facts['status']}"}],
                "remarks": (
                    f"Generated word for word from {facts['canonical']} ({facts['status']}) by tools/build.py: {len(groups)} chapters "
                    f"and {len(controls)} sections, of which {counted['role']} roles, {counted['state']} states and "
                    f"{counted['property']} properties. Left out: {facts['left-out']}. {facts['copyright']} This document "
                    f"includes material copied from {facts['title']}, {facts['canonical']}, under {facts['licence']['name']}: "
                    f"{facts['licence']['url']}"
                ),
            },
            "groups": groups,
        }
    }


fetch = bikeshed.fetch


def summary(catalog: dict) -> str:
    groups = catalog["catalog"]["groups"]
    controls = [each for group in groups for each in every(group.get("controls", []))]
    kinds = ", ".join(f"{plural} {sum(1 for each in controls if each.get('class') == kind)}" for kind, plural in zip(KINDS, ("roles", "states", "properties")))
    return f"chapters {len(groups)}, sections {len(controls)} ({kinds}), word for word"
