"""Zalando RESTful API and Event Guidelines, word for word from the page Zalando publishes.

The page is the one GitHub Pages serves from the gh-pages branch, at the commit source.json names. Each chapter is a
group with its opening text; each section in it is a control, nested as the page nests them. A numbered rule is the
control zalando-<number>, labelled #<number> as the guidelines cite it, with the keyword of its title (MUST, SHOULD,
MAY...). Notes, warnings, lists, code and tables are parts, in the order of the page. The footnotes are the last group.
"""

from __future__ import annotations

import re
import urllib.request
import uuid
from pathlib import Path

from common import NS, Failure, difference, sha256, verify
from wcag import Node, clean, inline_all, parse, spaced, words

READS = ("zalando",)

SECTIONS = re.compile(r"sect[1-5]")


def is_section(child) -> bool:
    return isinstance(child, Node) and any(SECTIONS.fullmatch(each) for each in child.classes())


def heading_of(section: Node) -> Node:
    first = section.elements()[0]
    if not re.fullmatch(r"h[2-6]", first.tag) or "id" not in first.attrs:
        raise Failure(f"a section that does not start with its heading: <{first.tag}>")
    return first


def keyword(heading: Node) -> str | None:
    span = heading.find(lambda node: any(each.endswith("-keyword") for each in node.classes()))
    return clean(inline_all(span)) if span else None


def text_of(node: Node) -> str:
    return clean(spaced(node))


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
        if isinstance(child, str) or child.tag in ("a", "code", "strong", "em", "span", "sup", "sub", "b", "i", "br", "mark"):
            loose += child if isinstance(child, str) else spaced(child)
            continue
        add(clean(loose))
        loose = ""
        kind = child.classes()
        if "toc" in kind or child.attrs.get("id") == "toc" or child.tag in ("script", "style", "link", "meta", "noscript"):
            continue  # the table of contents repeats the headings
        if child.tag == "p" or "paragraph" in kind:
            add(text_of(child))
        elif "ulist" in kind or "olist" in kind or child.tag in ("ul", "ol"):
            items = child if child.tag in ("ul", "ol") else next(each for each in child.elements() if each.tag in ("ul", "ol"))
            for li in items.elements():
                if li.tag != "li":
                    raise Failure(f"{prefix}: <{li.tag}> in a list")
                parts.append(piece(li.children, number(), "item"))
        elif "dlist" in kind:
            dl = next(each for each in child.elements() if each.tag == "dl")
            terms = [each for each in dl.elements() if each.tag == "dt"]
            definitions = [each for each in dl.elements() if each.tag == "dd"]
            if len(terms) != len(definitions):
                raise Failure(f"{prefix}: a definition list with {len(terms)} terms and {len(definitions)} definitions")
            for term, definition in zip(terms, definitions):
                parts.append(piece(definition.children, number(), "item", text_of(term)))
        elif "listingblock" in kind:
            pre = child.find(lambda node: node.tag == "pre")
            if pre is None:
                raise Failure(f"{prefix}: a listing with no <pre>")
            parts.append({"id": number(), "name": "code", "prose": "```\n" + inline_all(pre).strip("\n") + "\n```"})
        elif "admonitionblock" in kind:
            name = next(each for each in ("note", "warning", "tip", "important", "caution") if each in kind)
            content = child.find(lambda node: node.tag == "td" and "content" in node.classes())
            parts.append(piece(content.children, number(), name, name.capitalize()))
        elif "imageblock" in kind:
            image = child.find(lambda node: node.tag == "img")
            parts.append({"id": number(), "name": "image", "props": [{"name": "alt", "value": image.attrs.get("alt", "")}],
                          "links": [{"href": image.attrs["src"], "rel": "image"}]})
        elif child.tag == "table" and "tableblock" in kind:
            for row in (each for section in child.elements() if section.tag in ("thead", "tbody", "tfoot") for each in section.elements()):
                cells = [text_of(cell) for cell in row.elements() if cell.tag in ("th", "td")]
                parts.append({"id": number(), "name": "row", "prose": " | ".join(cells)})
        elif child.tag == "div" and not kind:
            prose, nested = blocks(child.children, number())
            add(prose)
            for each in nested:
                parts.append(renumber(each, number()))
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
    if label is not None:
        out["props"] = [{"name": "label", "value": label}]
    if prose:
        out["prose"] = prose
    if parts:
        out["parts"] = parts
    if not prose and not parts:
        raise Failure(f"{identifier}: no text")
    return out


def identifier_of(anchor: str) -> str:
    return f"zalando-{anchor.lstrip('_')}"


def control(section: Node, canonical: str) -> dict:
    heading = heading_of(section)
    anchor = heading.attrs["id"]
    identifier = identifier_of(anchor)
    body = [child for child in section.children if child is not heading and not is_section(child)]
    subsections = [child for child in section.elements() if is_section(child)]
    out: dict = {"id": identifier, "title": text_of(heading)}
    props = []
    if anchor.isdigit():
        out["class"] = "rule"
        props.append({"name": "label", "value": f"#{anchor}"})
        if word := keyword(heading):
            props.append({"name": "keyword", "value": word})
    else:
        out["class"] = "section"
    if "do-not-use" in section.classes():
        props.append({"name": "status", "value": "do-not-use"})
    if props:
        out["props"] = props
    out["links"] = [{"href": f"{canonical}#{anchor}", "rel": "reference"}]
    prose, parts = blocks(body, f"{identifier}_smt")
    if prose or parts:
        statement: dict = {"id": f"{identifier}_smt", "name": "statement"}
        if prose:
            statement["prose"] = prose
        if parts:
            statement["parts"] = parts
        out["parts"] = [statement]
    if subsections:
        out["controls"] = [control(each, canonical) for each in subsections]
    return out


def chapter(section: Node, canonical: str) -> dict:
    heading = heading_of(section)
    body = next(each for each in section.elements() if "sectionbody" in each.classes())
    own = [child for child in body.children if not is_section(child)]
    subsections = [child for child in body.elements() if is_section(child)]
    identifier = identifier_of(heading.attrs["id"])
    out: dict = {"id": identifier, "title": text_of(heading)}
    prose, parts = blocks(own, f"{identifier}_ovw")
    if prose or parts:
        overview: dict = {"id": f"{identifier}_ovw", "name": "overview"}
        if prose:
            overview["prose"] = prose
        if parts:
            overview["parts"] = parts
        out["parts"] = [overview]
    if subsections:
        out["controls"] = [control(each, canonical) for each in subsections]
    return out


def spoken(value: dict) -> list[str]:
    out = words(value.get("prose", ""))
    for each in value.get("parts", []):
        out += [word for prop in each.get("props", []) if prop["name"] == "label" and each["name"] == "item" for word in words(prop["value"])]
        out += spoken(each)
    return out


def said(item: dict) -> list[str]:
    """The words of a group or control as the page shows them, its sections after its text."""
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


def build(name: str, facts: dict, folder: Path) -> dict:
    html = verify(folder / facts["html"]["file"], facts["html"]["sha256"]).decode("utf-8")
    root = parse(html)
    content = root.find(lambda node: node.attrs.get("id") == "content")
    footnotes = root.find(lambda node: node.attrs.get("id") == "footnotes")
    canonical = facts["canonical"]
    groups = []
    for child in content.elements():
        if "sect1" in child.classes():
            groups.append(chapter(child, canonical))
        elif child.attrs.get("id") == "toc" or child.tag in ("script", "style", "link", "meta", "noscript"):
            continue
        else:
            raise Failure(f"unexpected <{child.tag} class={child.attrs.get('class', '')!r}> in the page")
    if footnotes is not None:
        notes = [each for each in footnotes.elements() if "footnote" in each.classes()]
        groups.append({"id": "zalando-footnotes", "title": "Footnotes", "parts": [
            {"id": f"zalando-footnote-{index}", "name": "footnote", "prose": text_of(note)} for index, note in enumerate(notes, 1)
        ]})
    # Word for word: the page, without its table of contents, in order.
    while toc := content.find(lambda node: (node.attrs.get("id") == "toc" or "toc" in node.classes() or node.tag in ("script", "style", "noscript")) and node.children):
        toc.children = []
    official = words(clean(spaced(content))) + (words(clean(spaced(footnotes))) if footnotes is not None else [])
    # The footnotes have no heading on the page: their group is titled by us, so only their text is compared.
    ours = [word for group in groups for word in (said(group) if group["id"] != "zalando-footnotes" else spoken({"parts": group["parts"]}))]
    if ours != official:
        raise Failure(difference(official, ours))
    rules = sum(1 for group in groups for each in every(group.get("controls", [])) if each.get("class") == "rule")
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
                "last-modified": facts["modified"],
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [
                    {"name": "source-sha256", "value": facts[kind]["sha256"], "ns": NS, "remarks": facts[kind]["file"]}
                    for kind in ("html",)
                ],
                "links": [{"href": canonical, "rel": "canonical", "text": facts["title"]}],
                "remarks": (
                    f"Generated word for word from {facts['html']['url']} by tools/build.py: {rules} numbered rules and the "
                    f"sections around them. {facts['copyright']}"
                ),
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Download the page at the commit source.json names, and record its SHA-256."""
    for kind in ("html",):
        with urllib.request.urlopen(facts[kind]["url"], timeout=120) as response:
            content = response.read()
        (folder / facts[kind]["file"]).write_bytes(content)
        facts[kind]["sha256"] = sha256(content)


def summary(catalog: dict) -> str:
    controls = [each for group in catalog["catalog"]["groups"] for each in every(group.get("controls", []))]
    rules = sum(1 for each in controls if each.get("class") == "rule")
    return f"rules {rules}, other sections {len(controls) - rules}, word for word"
