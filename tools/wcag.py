"""WCAG, word for word from the official W3C Recommendation, compared with the wcag.json that the W3C publishes.

Principles and guidelines are groups with their text; each success criterion is a control with its level. The
normative sections after them are controls too: each section of Conformance, each term of the Glossary, and the
Input Purposes. The informative introduction and appendices are left out. Notes and examples are parts, named as the
Recommendation names them. The official profiles are the conformance levels A, AA and AAA of section 5.2.1.
"""

from __future__ import annotations

import json
import re
import urllib.request
import uuid
from html.parser import HTMLParser
from pathlib import Path

from common import NS, Failure, difference, sha256, verify

READS = ("wcag",)

VOID = {"br", "img", "hr", "wbr", "meta", "link", "input", "source", "col"}
INLINE = {"a", "abbr", "strong", "em", "i", "b", "code", "span", "sup", "sub", "cite", "dfn", "var", "kbd", "bdi", "q", "small", "mark", "br", "time"}
LEVELS = ("A", "AA", "AAA")
CLOSES_P = {"p", "ul", "ol", "dl", "div", "section", "aside", "pre", "table", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "details", "figure", "hr"}


class Node:
    def __init__(self, tag: str, attrs: dict[str, str]):
        self.tag, self.attrs, self.children = tag, attrs, []

    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def elements(self) -> list["Node"]:
        return [child for child in self.children if isinstance(child, Node)]

    def find(self, test) -> "Node | None":
        for child in self.elements():
            if test(child):
                return child
            if found := child.find(test):
                return found
        return None


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        # The ends that HTML lets a document leave out: a paragraph ends at a block, an item at the next item.
        if tag in CLOSES_P:
            self.end("p", stop={"li", "dd", "dt", "div", "section", "aside", "td", "th", "blockquote"})
        if tag == "li":
            self.end("li", stop={"ul", "ol"})
        if tag in ("dt", "dd"):
            self.end("dt", stop={"dl"})
            self.end("dd", stop={"dl"})
        node = Node(tag, {key: value or "" for key, value in attrs})
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def end(self, tag: str, stop: set[str]) -> None:
        for depth in range(len(self.stack) - 1, 0, -1):
            if self.stack[depth].tag == tag:
                del self.stack[depth:]
                return
            if self.stack[depth].tag in stop:
                return

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        for depth in range(len(self.stack) - 1, 0, -1):
            if self.stack[depth].tag == tag:
                del self.stack[depth:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse(html: str) -> Node:
    tree = Tree()
    tree.feed(html)
    tree.close()
    return tree.root


def clean(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("\xa0", " ")).strip()


def inline(node: Node | str) -> str:
    if isinstance(node, str):
        return node
    if node.tag == "br":
        return " "
    if node.tag not in INLINE and node.tag != "#root":
        raise Failure(f"block <{node.tag}> inside text")
    return "".join(inline(child) for child in node.children)


def inner(node: Node) -> str:
    """The text of a paragraph or a term, which may hold only text."""
    return "".join(inline(child) for child in node.children)


SKIP = {"header-wrapper", "doclinks", "conformance-level", "change", "note-title", "marker"}


def skipped(node: Node) -> bool:
    return bool(node.classes() & SKIP) or node.tag in ("section", "script", "style")


def blocks(container: Node, prefix: str) -> tuple[str, list[dict]]:
    """The text of a container: its first paragraphs as prose, then everything else as parts, in order."""
    paragraphs: list[str] = []
    parts: list[dict] = []
    loose = ""

    def add(text: str) -> None:
        if not text:
            return
        if parts:
            parts.append({"id": f"{prefix}.{len(parts) + 1}", "name": "paragraph", "prose": text})
        else:
            paragraphs.append(text)

    for child in container.children:
        if isinstance(child, str) or child.tag in INLINE:
            loose += inline(child)
            continue
        add(clean(loose))
        loose = ""
        if skipped(child):
            continue
        number = f"{prefix}.{len(parts) + 1}"
        if child.tag == "p":
            add(clean(inner(child)))
        elif child.tag in ("ul", "ol"):
            for li in child.elements():
                if li.tag != "li":
                    raise Failure(f"<{li.tag}> in a list")
                parts.append(part(li, f"{prefix}.{len(parts) + 1}", "item"))
        elif child.tag == "dl":
            terms = [each for each in child.elements() if each.tag == "dt"]
            definitions = [each for each in child.elements() if each.tag == "dd"]
            if len(terms) != len(definitions):
                raise Failure(f"{prefix}: a definition list with {len(terms)} terms and {len(definitions)} definitions")
            for term, definition in zip(terms, definitions):
                parts.append(part(definition, f"{prefix}.{len(parts) + 1}", "item", clean(inner(term))))
        elif "note" in child.classes():
            title = child.find(lambda node: "note-title" in node.classes())
            parts.append(part(child, number, "note", clean(inline_all(title)) if title else "Note"))
        elif child.tag == "aside" and "example" in child.classes():
            marker = child.find(lambda node: "marker" in node.classes())
            parts.append(part(child, number, "example", clean(inline_all(marker)) if marker else "Example"))
        elif child.tag == "pre":
            add("```\n" + inline_all(child).strip("\n") + "\n```")
        elif child.tag == "div" and not child.attrs.get("class"):
            prose, nested = blocks(child, number)
            add(prose)
            for each in nested:
                each["id"] = f"{prefix}.{len(parts) + 1}"
                parts.append(renumber(each))
        else:
            raise Failure(f"{prefix}: unexpected <{child.tag} class={child.attrs.get('class', '')!r}>")
    add(clean(loose))
    return "\n\n".join(paragraphs), parts


def renumber(value: dict) -> dict:
    for index, each in enumerate(value.get("parts", []), 1):
        each["id"] = f"{value['id']}.{index}"
        renumber(each)
    return value


def inline_all(node: Node) -> str:
    """All the text of a node, whatever its tags."""
    return "".join(child if isinstance(child, str) else (" " if child.tag == "br" else inline_all(child)) for child in node.children)


def part(node: Node, identifier: str, name: str, label: str | None = None) -> dict:
    prose, parts = blocks(node, identifier)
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


def heading(section: Node) -> str:
    wrapper = section.find(lambda node: "header-wrapper" in node.classes())
    title = wrapper.find(lambda node: node.tag in ("h2", "h3", "h4", "h5")) if wrapper else None
    if title is None:
        raise Failure(f"section {section.attrs.get('id')} has no heading")
    number = title.find(lambda node: "secno" in node.classes())
    whole = clean(inline_all(title))
    return clean(whole[len(clean(inline_all(number))):]) if number else whole


def secno(section: Node) -> str:
    wrapper = section.find(lambda node: "header-wrapper" in node.classes())
    number = wrapper.find(lambda node: "secno" in node.classes()) if wrapper else None
    if number is None:
        raise Failure(f"section {section.attrs.get('id')} has no number")
    return clean(inline_all(number)).removeprefix("Success Criterion ").removeprefix("Guideline ").rstrip(".")


def sections(node: Node) -> list[Node]:
    return [child for child in node.elements() if child.tag == "section"]


def statement(section: Node, identifier: str) -> dict:
    prose, parts = blocks(section, f"{identifier}_smt")
    out: dict = {"id": f"{identifier}_smt", "name": "statement"}
    if prose:
        out["prose"] = prose
    if parts:
        out["parts"] = parts
    return out


def control(section: Node, identifier: str, label: str, canonical: str, **extra) -> dict:
    out: dict = {"id": identifier}
    if "class" in extra:
        out["class"] = extra.pop("class")
    out["title"] = extra.pop("title", None) or heading(section)
    out["props"] = [{"name": "label", "value": label}, *({"name": name, "value": value} for name, value in extra.items())]
    out["links"] = [{"href": f"{canonical}#{section.attrs['id']}", "rel": "reference"}]
    out["parts"] = [statement(section, identifier)]
    if not out["parts"][0].get("prose") and not out["parts"][0].get("parts"):
        raise Failure(f"{identifier}: no text")
    return out


def criterion(section: Node, canonical: str) -> dict:
    number = secno(section)
    level = section.find(lambda node: "conformance-level" in node.classes())
    extra = {}
    if level is not None:
        match = re.fullmatch(r"\(Level (A{1,3})\)", clean(inline_all(level)))
        if not match:
            raise Failure(f"{number}: level {clean(inline_all(level))!r}")
        extra["level"] = match[1]
    # "New" marks a success criterion added in this version.
    change = next((child for child in section.elements() if child.tag == "p" and "change" in child.classes()), None)
    if change is not None:
        extra["change"] = clean(inline_all(change))
    return control(section, f"wcag-{number}", number, canonical, **extra)


def parts_group(section: Node, identifier: str, title: str) -> dict:
    prose, parts = blocks(section, f"{identifier}_overview")
    overview: dict = {"id": f"{identifier}_overview", "name": "overview"}
    if prose:
        overview["prose"] = prose
    if parts:
        overview["parts"] = parts
    return {"id": identifier, "title": title, "parts": [overview]}


def normative(section: Node, canonical: str) -> list[dict]:
    """A normative section and the sections inside it, each a control, in the order of the text."""
    number = secno(section)
    out = [control(section, f"wcag-{number}", number, canonical)]
    for child in sections(section):
        out += normative(child, canonical)
    return out


def glossary(section: Node, canonical: str) -> list[dict]:
    terms = section.find(lambda node: node.tag == "dl" and node.attrs.get("id") == "terms")
    if terms is None:
        raise Failure("the glossary has no list of terms")
    out = []
    pending: Node | None = None
    for child in terms.elements():
        if child.tag == "dt":
            pending = child
            continue
        if child.tag != "dd" or pending is None:
            raise Failure(f"glossary: unexpected <{child.tag}>")
        dfn = pending.find(lambda node: node.tag == "dfn")
        if dfn is None or not dfn.attrs.get("id", "").startswith("dfn-"):
            raise Failure(f"glossary: a term without its dfn: {clean(inline_all(pending))!r}")
        slug = dfn.attrs["id"].removeprefix("dfn-")
        identifier = f"wcag-term-{slug}"
        out.append({
            "id": identifier,
            "class": "term",
            "title": clean(inline_all(pending)),
            "props": [{"name": "label", "value": clean(inline_all(pending))}],
            "links": [{"href": f"{canonical}#{dfn.attrs['id']}", "rel": "reference"}],
            "parts": [part(child, f"{identifier}_smt", "statement")],
        })
        pending = None
    return out


def words(value: str) -> list[str]:
    return re.findall(r"\w+", value)


def spoken(value: dict, *, labels: bool = True) -> list[str]:
    out = []
    if labels:
        out += [word for prop in value.get("props", []) if prop["name"] == "label" for word in words(prop["value"])]
    out += words(value.get("prose", ""))
    for each in value.get("parts", []):
        out += spoken(each)
    return out


def spaced(node: Node) -> str:
    """All the text of a node, with a space where a block begins or ends, as a browser shows it."""
    out = []
    for child in node.children:
        if isinstance(child, str):
            out.append(child)
        elif child.tag in INLINE and child.tag != "br":
            out.append(spaced(child))
        else:
            out.append(f" {spaced(child)} ")
    return "".join(out)


def official(html: str) -> list[str]:
    return words(clean(spaced(parse(html))))


def every(groups: list[dict]) -> list[dict]:
    """Every control, in the order of the text."""
    out = []
    for group in groups:
        out += group.get("controls", [])
        out += every(group.get("groups", []))
    return out


def compare(groups: list[dict], data: dict) -> int:
    """Every success criterion and every term, word for word with the wcag.json of the W3C."""
    controls = {each["id"]: each for each in every(groups)}
    count = 0
    for principle in data["principles"]:
        for guideline in principle["guidelines"]:
            for item in guideline["successcriteria"]:
                ours = controls.pop(f"wcag-{item['num']}", None)
                if ours is None:
                    raise Failure(f"success criterion {item['num']} is in wcag.json, not in the Recommendation")
                if ours["title"] != clean(item["handle"]):
                    raise Failure(f"{item['num']}: title {ours['title']!r}, in wcag.json {item['handle']!r}")
                level = next((prop["value"] for prop in ours["props"] if prop["name"] == "level"), "")
                if level != item.get("level", ""):
                    raise Failure(f"{item['num']}: level {level!r}, in wcag.json {item.get('level')!r}")
                said = spoken(ours["parts"][0], labels=False)
                if said != official(item["content"]):
                    raise Failure(f"{item['num']}: " + difference(official(item["content"]), said))
                count += 1
    for term in data["terms"]:
        ours = controls.pop(f"wcag-term-{term['id'].removeprefix('dfn-')}", None)
        if ours is None:
            raise Failure(f"the term {term['name']!r} is in wcag.json, not in the Recommendation")
        said = spoken(ours["parts"][0], labels=False)
        if said != official(term["definition"]):
            raise Failure(f"term {term['name']!r}: " + difference(official(term["definition"]), said))
        count += 1
    left = [identifier for identifier in controls if re.fullmatch(r"wcag-[1-4]\.\d+\.\d+|wcag-term-.*", identifier)]
    if left:
        raise Failure(f"in the Recommendation, not in wcag.json: {', '.join(left)}")
    return count


def build(name: str, facts: dict, folder: Path) -> dict:
    html = verify(folder / facts["html"]["file"], facts["html"]["sha256"]).decode("utf-8")
    data = json.loads(verify(folder / facts["json"]["file"], facts["json"]["sha256"]))
    root = parse(html)
    canonical = facts["canonical"]
    by_id = {}

    def index(node: Node) -> None:
        for child in node.elements():
            if child.tag == "section" and "id" in child.attrs:
                by_id[child.attrs["id"]] = child
            index(child)

    index(root)
    groups: list[dict] = []
    principles = [section for section in by_id.values() if "principle" in section.classes()]
    if len(principles) != 4:
        raise Failure(f"expected 4 principles, found {len(principles)}")
    for principle in principles:
        number = secno(principle)
        groups.append(parts_group(principle, f"wcag-principle-{number}", f"{number}. {heading(principle)}"))
        groups[-1]["groups"] = []
        for guideline in sections(principle):
            gnumber = secno(guideline)
            group = parts_group(guideline, f"wcag-guideline-{gnumber}", f"Guideline {gnumber} {heading(guideline)}")
            group["controls"] = [criterion(each, canonical) for each in sections(guideline)]
            groups[-1]["groups"].append(group)
    for identifier in facts["normative"]:
        section = by_id.get(identifier)
        if section is None:
            raise Failure(f"no section {identifier!r}")
        number = secno(section)
        title = f"{number}. {heading(section)}"
        if identifier == "glossary":
            groups.append({"id": f"wcag-section-{number}", "title": title, "controls": glossary(section, canonical)})
        else:
            groups.append({"id": f"wcag-section-{number}", "title": title, "controls": normative(section, canonical)})
    checked = compare(groups, data)
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"Web Content Accessibility Guidelines (WCAG) {facts['version']} — OSCAL Catalog",
                "last-modified": facts["modified"],
                "version": facts["status"],
                "oscal-version": "1.1.2",
                "props": [
                    {"name": "source-sha256", "value": facts[kind]["sha256"], "ns": NS, "remarks": facts[kind]["file"]}
                    for kind in ("html", "json")
                ],
                "links": [{"href": facts["html"]["url"], "rel": "canonical", "text": f"WCAG {facts['version']}, {facts['status']}"}],
                "remarks": (
                    f"Generated word for word from {facts['html']['url']} ({facts['status']}) by tools/build.py; "
                    f"{checked} success criteria and terms compared with the wcag.json of the W3C. "
                    f"{facts['copyright']} This document includes material copied from Web Content Accessibility "
                    f"Guidelines (WCAG) {facts['version']}, {facts['html']['url']}, under the W3C Document License: "
                    "https://www.w3.org/copyright/document-license-2023/"
                ),
            },
            "groups": groups,
        }
    }


def profiles(name: str, facts: dict, catalog: dict) -> dict[str, dict]:
    """The conformance levels of section 5.2.1: each level holds its success criteria and those of the levels below,
    with the conformance requirements of section 5.2 that every level must satisfy."""
    groups = catalog["catalog"]["groups"]
    criteria = [each for group in groups for sub in group.get("groups", []) for each in sub["controls"]]
    requirements = [each["id"] for group in groups for each in group.get("controls", []) if re.fullmatch(r"wcag-5\.2(\.\d+)?", each["id"])]
    if len(requirements) != 6:
        raise Failure(f"expected section 5.2 and its five conformance requirements, found {requirements}")
    out = {}
    for depth, level in enumerate(LEVELS, 1):
        wanted = set(LEVELS[:depth])
        ids = [each["id"] for each in criteria if any(p["name"] == "level" and p["value"] in wanted for p in each["props"])]
        out[f"{name}-level-{level.lower()}"] = {
            "profile": {
                "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}/level-{level.lower()}")),
                "metadata": {
                    "title": f"WCAG {facts['version']} Level {level} conformance — OSCAL Profile",
                    "last-modified": facts["modified"],
                    "version": facts["status"],
                    "oscal-version": "1.1.2",
                    "links": [{"href": f"{facts['canonical']}#cc1", "rel": "reference", "text": "WCAG 2.2, 5.2.1 Conformance Level"}],
                    "remarks": (
                        f"The Level {level} conformance of section 5.2.1, as the Recommendation defines it: the success criteria of "
                        f"Level {' and '.join(LEVELS[:depth])}, and the conformance requirements of section 5.2. Generated by tools/build.py."
                    ),
                },
                "imports": [{"href": f"../../catalogs/{name}/catalog.json", "include-controls": [{"with-ids": requirements + ids}]}],
            }
        }
    return out


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Download the Recommendation and its wcag.json, and record their SHA-256 in facts."""
    for kind in ("html", "json"):
        with urllib.request.urlopen(facts[kind]["url"], timeout=120) as response:
            content = response.read()
        (folder / facts[kind]["file"]).write_bytes(content)
        facts[kind]["sha256"] = sha256(content)


def summary(catalog: dict) -> str:
    groups = catalog["catalog"]["groups"]
    criteria = sum(len(sub["controls"]) for group in groups for sub in group.get("groups", []))
    others = sum(len(group.get("controls", [])) for group in groups)
    return f"success criteria {criteria}, other controls {others}, word for word"
