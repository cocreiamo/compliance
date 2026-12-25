"""W3C specifications made with Bikeshed, word for word from the dated version on w3.org.

The text is the <main> of the page and its Conformance section. Left out, because the page generates them from that
text or adds them for the reader: the abstract and status, the table of contents, the indexes, the references, the IDL
index and the issues index, the tests of web-platform-tests and the browser support of MDN. Each chapter is a group
with its opening text; each section in it is a control, nested as the headings nest. Notes, examples, issues, lists,
definitions, code and tables are parts, in the order of the page.
"""

from __future__ import annotations

import re
import urllib.request
import uuid
from pathlib import Path

from common import NS, Failure, difference, sha256, verify
from wcag import Node, clean, inline_all, parse, spaced, words

READS = ("bikeshed",)

HEADING = re.compile(r"h([2-6])")
INLINE = {"a", "abbr", "b", "bdi", "br", "c-", "cite", "code", "data", "dfn", "em", "i", "img", "kbd", "mark", "q", "s",
          "samp", "small", "span", "strong", "sub", "sup", "time", "u", "var", "wbr", "del", "ins",
          "tt", "font"}  # tt and font: inline elements of older HTML, as The Open Group still writes it
NAMED = ("note", "example", "issue")
# Sections the page marks as not normative: their text says so, so they are read as plain wrappers.
WRAPPERS = {"non-normative", "informative"}


def leftover(node: Node) -> bool:
    """What the page adds to the specification for its readers."""
    kind = node.classes()
    return (
        node.tag in ("script", "style", "link", "meta", "wpt")
        or bool(kind & {"wpt-tests-block", "mdn-anno", "self-link", "dfn-panel", "toc", "issue-return"})
    )


def prune(node: Node) -> None:
    node.children = [child for child in node.children if isinstance(child, str) or not leftover(child)]
    for child in node.elements():
        prune(child)


def is_inline(child) -> bool:
    if isinstance(child, str):
        return True
    if child.tag in ("del", "ins"):
        return all(is_inline(each) for each in child.children)
    return child.tag in INLINE


def text_of(node) -> str:
    """The text of inline content; what the page strikes through is kept, marked as Markdown marks it."""
    if isinstance(node, str):
        return node
    if node.tag == "br":
        return " "
    inner = "".join(text_of(child) for child in node.children)
    if node.tag == "del" and clean(inner):
        return f"~~{inner}~~"
    return inner


def blocks(children: list, prefix: str) -> tuple[str, list[dict]]:
    """The text of a run of blocks: the first paragraphs as prose, then everything else as parts, in order."""
    paragraphs: list[str] = []
    parts: list[dict] = []
    loose = ""

    def add(value: str) -> None:
        if not value:
            return
        if parts:
            parts.append({"id": f"{prefix}.{len(parts) + 1}", "name": "paragraph", "prose": value})
        else:
            paragraphs.append(value)

    def number() -> str:
        return f"{prefix}.{len(parts) + 1}"

    for child in children:
        if is_inline(child):
            loose += text_of(child)
            continue
        add(clean(loose))
        loose = ""
        kind = child.classes()
        named = next((each for each in NAMED if each in kind), None)
        if named:
            parts.append(piece(child.children, number(), named))
        elif child.tag == "p":
            add(clean(text_of(child)) if all(is_inline(each) for each in child.children) else clean(spaced(child)))
        elif child.tag in ("ul", "ol"):
            start = int(child.attrs.get("start", "1"))
            for index, li in enumerate(child.elements()):
                if li.tag != "li":
                    raise Failure(f"{prefix}: <{li.tag}> in a list")
                item = piece(li.children, number(), "item")
                if child.tag == "ol":
                    # The number the browser shows for a step, which is not in the text.
                    item = {"id": item["id"], "name": "item", "props": [{"name": "marker", "value": f"{start + index}."}],
                            **{key: value for key, value in item.items() if key not in ("id", "name")}}
                parts.append(item)
        elif child.tag == "dl":
            terms: list[str] = []
            for each in child.elements():
                if each.tag == "dt":
                    terms.append(clean(text_of(each)) if all(is_inline(x) for x in each.children) else clean(spaced(each)))
                elif each.tag == "dd":
                    parts.append(piece(each.children, number(), "item", " ".join(terms) if terms else None))
                    terms = []
                else:
                    raise Failure(f"{prefix}: <{each.tag}> in a definition list")
            if terms:
                raise Failure(f"{prefix}: a term with no definition: {terms}")
        elif child.tag == "pre":
            parts.append({"id": number(), "name": "code", "prose": "```\n" + inline_all(child).strip("\n") + "\n```"})
        elif child.tag == "table":
            rows = [row for section in child.elements() for row in (section.elements() if section.tag in ("thead", "tbody", "tfoot") else [section]) if row.tag == "tr"]
            for row in rows:
                cells = [clean(spaced(cell)) for cell in row.elements() if cell.tag in ("th", "td")]
                parts.append({"id": number(), "name": "row", "prose": " | ".join(cells)})
        elif child.tag == "blockquote":
            parts.append(piece(child.children, number(), "quotation"))
        elif child.tag in ("div", "section", "ins", "del") and not (kind - WRAPPERS - {"algorithm"}):
            # A wrapper the page uses for an algorithm, or what it inserts or strikes through as a whole.
            prose, nested = blocks(child.children, number())
            if child.tag == "del":
                prose = f"~~{prose}~~" if prose else prose
            add(prose)
            for each in nested:
                parts.append(renumber(each, number()))
        elif child.tag == "hr":
            continue
        else:
            raise Failure(f"{prefix}: unexpected <{child.tag} class={child.attrs.get('class', '')!r}>")
    add(clean(loose))
    return "\n\n".join(paragraphs), parts


def renumber(value: dict, identifier: str) -> dict:
    value["id"] = identifier
    for index, each in enumerate(value.get("parts", []), 1):
        renumber(each, f"{identifier}.{index}")
    return value


def piece(children: list, identifier: str, name: str, label: str | None = None) -> dict:
    prose, parts = blocks(children, identifier)
    out: dict = {"id": identifier, "name": name}
    if label:
        out["props"] = [{"name": "label", "value": label}]
    if prose:
        out["prose"] = prose
    if parts:
        out["parts"] = parts
    if not prose and not parts and not label:
        raise Failure(f"{identifier}: no text")
    return out


def flat(nodes: list) -> list:
    """The page in order, without the sections and plain wrappers that hold headings."""
    out = []
    for child in nodes:
        if isinstance(child, Node) and child.tag in ("section", "div") and not (child.classes() - WRAPPERS) and child.find(lambda n: HEADING.fullmatch(n.tag)):
            out += flat(child.children)
        else:
            out.append(child)
    return out


def token(value: str) -> str:
    name = re.sub(r"[^\w.-]", "-", value)
    return name if re.match(r"[^\W\d]", name) else f"_{name}"


def tree(nodes: list, prefix: str, canonical: str) -> list[dict]:
    """Groups for the chapters and controls for their sections, from the headings in order."""
    groups: list[dict] = []
    stack: list[tuple[int, dict, list]] = []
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
        while stack and stack[-1][0] >= level:
            stack.pop()
        item: dict = {"id": f"{prefix}-{token(anchor)}", "title": clean(spaced(child))}
        secno = child.find(lambda n: "secno" in n.classes())
        if secno is not None and clean(spaced(secno)):
            item["props"] = [{"name": "label", "value": clean(spaced(secno))}]
        item["links"] = [{"href": f"{canonical}#{anchor}", "rel": "reference"}]
        if not stack:
            if level != 2:
                raise Failure(f"a chapter that is not <h2>: {item['title']!r}")
            groups.append(item)
        else:
            stack[-1][1].setdefault("controls", []).append(item)
        stack.append((level, item, []))
        item["_body"] = stack[-1][2]
    for group in groups:
        finish(group, "overview")
    return groups


def finish(item: dict, name: str) -> None:
    body = item.pop("_body")
    identifier = f"{item['id']}_{'ovw' if name == 'overview' else 'smt'}"
    prose, parts = blocks(body, identifier)
    if prose or parts:
        part: dict = {"id": identifier, "name": name}
        if prose:
            part["prose"] = prose
        if parts:
            part["parts"] = parts
        item["parts"] = [part]
    for each in item.get("controls", []):
        finish(each, "statement")
    # Keys in the order OSCAL lists them.
    ordered = {key: item[key] for key in ("id", "class", "title", "props", "links", "parts", "controls") if key in item}
    item.clear()
    item.update(ordered)


def spoken(value: dict) -> list[str]:
    out = words(value.get("prose", ""))
    for each in value.get("parts", []):
        if each["name"] == "item":
            out += [word for prop in each.get("props", []) if prop["name"] == "label" for word in words(prop["value"])]
        out += spoken(each)
    return out


def said(item: dict) -> list[str]:
    out = words(item["title"])
    for each in item.get("parts", []):
        out += spoken(each)
    for each in item.get("controls", []):
        out += said(each)
    return out


def every(controls: list[dict]) -> list[dict]:
    out = []
    for each in controls:
        out.append(each)
        out += every(each.get("controls", []))
    return out


def conformance_of(root: Node) -> list:
    """The Conformance section after <main>: the <div> it heads, or, in older pages, its heading and what follows it
    up to the next chapter."""
    for parent in [root, *every_node(root)]:
        for index, child in enumerate(parent.children):
            if isinstance(child, Node) and child.tag == "h2" and child.attrs.get("id") in ("w3c-conformance", "conformance"):
                if parent.tag == "div" and parent.elements()[0] is child:
                    return list(parent.children)
                out = [child]
                for each in parent.children[index + 1:]:
                    if isinstance(each, Node) and each.tag == "h2":
                        break
                    out.append(each)
                return out
    return []


def every_node(node: Node) -> list[Node]:
    out = []
    for child in node.elements():
        out.append(child)
        out += every_node(child)
    return out


LICENCE = ("the W3C Software and Document License", "https://www.w3.org/copyright/software-license-2023/")


def build(name: str, facts: dict, folder: Path) -> dict:
    html = verify(folder / facts["html"]["file"], facts["html"]["sha256"]).decode("utf-8")
    root = parse(html)
    prune(root)
    main = root.find(lambda node: node.tag == "main")
    conformance = conformance_of(root)
    if main is None or not conformance:
        raise Failure("the page has no <main>, or no Conformance section")
    nodes = list(main.children) + conformance
    groups = tree(nodes, facts["prefix"], facts["canonical"])
    official = words(clean(spaced(main))) + [word for node in conformance for word in words(clean(spaced(node) if isinstance(node, Node) else node))]
    ours = [word for group in groups for word in said(group)]
    if ours != official:
        raise Failure(difference(official, ours))
    sections = sum(len(every(group.get("controls", []))) for group in groups)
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
                    f"and {sections} sections. A Working Draft may change. {facts['copyright']} This document includes material "
                    f"copied from {facts['title']}, {facts['canonical']}, under "
                    f"{facts.get('licence', {}).get('name', LICENCE[0])}: {facts.get('licence', {}).get('url', LICENCE[1])}"
                ),
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Download the dated version, and record its SHA-256."""
    with urllib.request.urlopen(facts["html"]["url"], timeout=120) as response:
        content = response.read()
    (folder / facts["html"]["file"]).write_bytes(content)
    facts["html"]["sha256"] = sha256(content)


def summary(catalog: dict) -> str:
    groups = catalog["catalog"]["groups"]
    return f"chapters {len(groups)}, sections {sum(len(every(group.get('controls', []))) for group in groups)}, word for word"
