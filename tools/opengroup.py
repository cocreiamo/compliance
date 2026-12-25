"""The Open Group's HTML pages of its standards, such as a chapter of POSIX (The Open Group Base Specifications).

The text is what lies between the page's `top` anchor and its "return to top of page" link: the header, the navigation
and the copyright footer around it are the frame of the site. Inside, the reader is the one of Bikeshed specifications:
a group for the chapter (h2), a control for each section (h3 and deeper), each list item with its number, each term
of a definition list as a label.
"""

from __future__ import annotations

import re
import urllib.request
import uuid
from pathlib import Path

from bikeshed import HEADING, every, prune, said, tree
from common import NS, Failure, sha256, verify
from wcag import Node, clean, difference, parse, spaced, words

READS = ("opengroup",)


def text_nodes(root: Node) -> list:
    body = root.find(lambda node: node.tag == "body")
    if body is None:
        raise Failure("the page has no <body>")
    children = list(body.children)
    start = next((i for i, child in enumerate(children) if isinstance(child, Node) and child.tag == "a" and child.attrs.get("name") == "top"), None)
    end = next((i for i, child in enumerate(children) if isinstance(child, Node) and child.tag == "a" and child.attrs.get("href") == "#top"), None)
    if start is None or end is None or end <= start:
        raise Failure("the page has no `top` anchor followed by a link back to it")
    return children[start + 1:end]


def anchored(nodes: list) -> None:
    """The Open Group puts the id of a heading on an empty anchor at its start: give it to the heading."""
    for node in nodes:
        if not isinstance(node, Node):
            continue
        if HEADING.fullmatch(node.tag) and not node.attrs.get("id"):
            first = next((child for child in node.children if isinstance(child, Node)), None)
            if first is not None and first.tag == "a" and first.attrs.get("id") and not clean(spaced(first)):
                node.attrs["id"] = first.attrs["id"]
                node.children.remove(first)
        # An empty <dd></dd> or <dt></dt>, as at the start of the Utility Syntax Guidelines, holds no text.
        node.children[:] = [child for child in node.children
                            if not (isinstance(child, Node) and child.tag in ("dd", "dt") and not clean(spaced(child)))]
        anchored(node.children)


def labelled(items: list[dict]) -> None:
    """The number that starts a heading, such as 12.1, is its label."""
    for item in items:
        if number := re.match(r"(\d+(?:\.\d+)*)\.?\s", item["title"]):
            item.setdefault("props", []).insert(0, {"name": "label", "value": number[1]})
            item.update({key: item.pop(key) for key in ("links", "parts", "controls") if key in item})
        labelled(item.get("controls", []))


def build(name: str, facts: dict, folder: Path) -> dict:
    html = verify(folder / facts["file"], facts["sha256"][facts["file"]]).decode("utf-8")
    root = parse(html)
    prune(root)
    nodes = text_nodes(root)
    anchored(nodes)
    groups = tree(nodes, facts["prefix"], facts["url"])
    labelled(groups)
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
                "links": [{"href": facts["url"], "rel": "canonical"}],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    with urllib.request.urlopen(facts["url"], timeout=120) as response:
        content = response.read()
    (folder / facts["file"]).write_bytes(content)
    facts["sha256"][facts["file"]] = sha256(content)


def summary(catalog: dict) -> str:
    groups = catalog["catalog"]["groups"]
    return f"chapters {len(groups)}, sections {sum(len(every(group.get('controls', []))) for group in groups)}, word for word"
