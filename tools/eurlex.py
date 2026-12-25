"""European laws, word for word from the consolidated texts of the Publications Office of the European Union, or from
the act as the Official Journal printed it when there is no consolidated text.

One control for each paragraph; points and subparagraphs are parts of it. Recitals come from the original acts.
Nothing is rewritten, so nothing here says who an obligation applies to.
"""

from __future__ import annotations

import html
import re
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from common import NS, Failure, difference, sha256, verify

READS = ("eur-lex",)

X = "{http://www.w3.org/1999/xhtml}"


def classes(node: ET.Element) -> list[str]:
    return (node.get("class") or "").split()


def noise(node: ET.Element) -> bool:
    """Marks of the consolidation and footnote numbers: not the text of the law."""
    if {"modref", "arrow", "footnote", "superscript"} & set(classes(node)):
        return True
    return node.tag == X + "a" and "oj-note" in "".join(c for n in node.iter() for c in classes(n))


def text(node: ET.Element, skip: tuple[ET.Element, ...] = ()) -> str:
    out = [node.text or ""]
    for child in node:
        if child not in skip and not noise(child):
            out.append(text(child, skip))
        out.append(child.tail or "")
    return "".join(out)


def clean(value: str) -> str:
    value = re.sub(r"\s+", " ", value.replace("\xa0", " ")).strip()
    value = re.sub(r"\s*\( \)", "", value)
    # The space that a removed footnote number leaves before a full stop or a comma.
    return re.sub(r"(?<=\w) ([.,;])(?=\s|$)", r"\1", value)


def blocks(node: ET.Element) -> list[tuple[str, str, list]]:
    """The content of a node in order, as (label, text, children)."""
    found: list[tuple[str, str, list]] = []
    loose = clean(node.text or "")

    def flush() -> None:
        nonlocal loose
        if loose:
            found.append(("", loose, []))
        loose = ""

    for child in node:
        if noise(child):
            pass
        elif "no-parag" in classes(child):
            # A numbered paragraph inside the content: the law quotes a paragraph of another one.
            flush()
            loose = clean(text(child))
        elif "grid-container" in classes(child):
            flush()
            label, body = list(child)[:2]
            inner = blocks(body)
            head = inner.pop(0)[1] if inner and not inner[0][0] and not inner[0][2] else ""
            found.append((clean(text(label)), head, inner))
        elif child.tag in (X + "div", X + "p") and any(
            "grid-container" in classes(n) or n.tag in (X + "p", X + "table") for n in child.iter() if n is not child
        ):
            flush()
            found.extend(blocks(child))
        elif child.tag in (X + "div", X + "p", X + "table"):
            flush()
            value = clean(text(child))
            if value:
                found.append(("", value, []))
        else:
            loose = clean(f"{loose} {text(child)}")
        loose = clean(f"{loose} {child.tail or ''}")
    flush()
    return found


def token(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", label.lower())


def parts(items: list, prefix: str) -> list[dict]:
    result = []
    used: set[str] = set()
    for index, (label, prose, children) in enumerate(items, 1):
        key = token(label) or f"p{index}"
        while key in used:
            key += "x"
        used.add(key)
        part: dict = {"id": f"{prefix}.{key}", "name": "item"}
        if label:
            part["props"] = [{"name": "label", "value": label}]
        if prose:
            part["prose"] = prose
        if children:
            part["parts"] = parts(children, part["id"])
        result.append(part)
    return result


def control(identifier: str, title: str, label: str, items: list) -> dict:
    statement: dict = {"id": f"{identifier}_smt", "name": "statement"}
    if items and not items[0][0] and not items[0][2]:
        statement["prose"] = items[0][1]
        items = items[1:]
    if items:
        statement["parts"] = parts(items, statement["id"])
    return {
        "id": identifier,
        "title": title,
        "props": [{"name": "label", "value": label}],
        "parts": [statement],
    }


def article(law: str, node: ET.Element) -> dict:
    number = node.get("id", "").removeprefix("art_")
    title = clean(" ".join(text(n) for n in node.iter(X + "p") if "stitle-article-norm" in classes(n)))
    paragraphs: list[tuple[str, list]] = []
    rest: list = []
    for child in node:
        if noise(child) or "title-article-norm" in classes(child) or "eli-title" in classes(child):
            continue
        number_span = next((n for n in child if "no-parag" in classes(n)), None)
        # A number with a quotation mark belongs to another law that this article changes.
        if number_span is not None and re.fullmatch(r"\d+[a-z]*\.?", clean(text(number_span))):
            body = [n for n in child if n is not number_span]
            items = [block for n in body for block in (blocks(n) or [("", clean(text(n)), [])])]
            paragraphs.append((clean(text(number_span)).rstrip("."), items))
        else:
            wrapper = ET.Element(X + "div")
            wrapper.append(child)
            target = paragraphs[-1][1] if paragraphs else rest
            target.extend(blocks(wrapper))
    controls = []
    # Some articles have no heading of their own, such as the one on entry into force: their number is their title.
    named = title or f"Article {number}"
    if rest:
        controls.append(control(f"{law}-{number}", named, f"Article {number}", rest))
    for paragraph, items in paragraphs:
        controls.append(control(f"{law}-{number}.{paragraph}", named, f"Article {number}({paragraph})", items))
    return {"id": f"{law}-article-{number}", "title": f"Article {number} — {title}" if title else f"Article {number}", "controls": controls}


NUMBERED = re.compile(r"(\d+(?:\.\d+)*)\.")
HEADING = re.compile(r"(\d+(?:\.\d+)*)\.\s+(.+)")


def annex(law: str, node: ET.Element, by_point: bool = False) -> dict:
    number = node.get("id", "").removeprefix("anx_")
    items = blocks(node)
    heading = " — ".join(item[1] for item in items[:2])
    name = f"{law}-annex-{number.lower()}"
    if by_point:
        return points(name, heading, re.sub(r"^ANNEX\b", "Annex", items[0][1]), items[2:])
    return {"id": f"{name}-group", "title": heading, "controls": [control(name, heading, f"Annex {number}", items[2:])]}


def points(name: str, heading: str, cited: str, items: list) -> dict:
    """An annex whose points are numbered 1., 1.1., 1.1.1.: a group for each numbered heading, a control for each
    numbered point, such as annex-1-6.2.2, with its lettered points as parts. Text under a heading that is not a numbered
    point is a control named after the heading, annex-1-5.2."""
    top: dict = {"id": f"{name}-group", "title": heading, "controls": [], "groups": []}
    stack: list[tuple[int, dict]] = [(0, top)]
    loose: dict[int, tuple[dict, list]] = {}

    def pending(group: dict) -> list:
        if id(group) not in loose:
            key = group["id"].removesuffix("-group")
            label = group["props"][0]["value"] if group is not top else cited
            loose[id(group)] = (group, [key, group["title"], label, []])
            group["controls"].append(loose[id(group)][1])
        return loose[id(group)][1][3]

    for label, prose, children in items:
        if not label and not children and (match := HEADING.fullmatch(prose)):
            depth = match[1].count(".") + 1
            while stack[-1][0] >= depth:
                stack.pop()
            group = {"id": f"{name}-{match[1]}-group", "title": match[2],
                     "props": [{"name": "label", "value": f"{cited}, point {match[1]}"}], "controls": [], "groups": []}
            stack[-1][1]["groups"].append(group)
            stack.append((depth, group))
        elif match := NUMBERED.fullmatch(label):
            parent = stack[-1][1]
            parent["controls"].append(control(f"{name}-{match[1]}", parent["title"], f"{cited}, point {match[1]}",
                                              [("", prose, []), *children] if prose else children))
        else:
            pending(stack[-1][1]).append((label, prose, children))

    def finish(group: dict) -> dict:
        group["controls"] = [control(*each) if isinstance(each, list) else each for each in group["controls"]]
        group["groups"] = [finish(each) for each in group["groups"]]
        return {key: value for key, value in group.items() if value}

    return finish(top)


def said(group: dict, top: bool = True) -> list[str]:
    """The words of a group of the catalog in the order of the official text."""
    ours = words(group["title"])
    if not top:
        ours = words(group["props"][0]["value"].rpartition(", point ")[2]) + ours
    for each in group.get("controls", []):
        label = each["props"][0]["value"]
        if match := re.fullmatch(r"Article \d+[a-z]*\((\w+)\)", label):
            ours.append(match[1])
        elif ", point " in label and each["id"] + "-group" != group["id"]:
            ours += words(label.rpartition(", point ")[2])
        for part in each["parts"]:
            ours += spoken(part)
    for each in group.get("groups", []):
        ours += said(each, top=False)
    return ours


def recitals(law: str, facts: dict, source: bytes) -> dict:
    """The reasons given before the articles. They bind nobody, but courts use them to read the articles."""
    if facts["file"].endswith(".html"):
        found = legacy(source)
    else:
        found = [clean(text(n)) for n in ET.fromstring(source).iter() if re.fullmatch(r"rct_\d+", n.get("id") or "")]
    if len(found) != facts["recitals"]:
        raise Failure(f"{law}: expected {facts['recitals']} recitals in {facts['celex']}, found {len(found)}")
    prefix = f"{law}-{facts['id']}"
    controls = []
    for expected, value in enumerate(found, 1):
        number, prose = re.fullmatch(r"\((\d+)\) (.+)", value).groups()
        if int(number) != expected:
            raise Failure(f"{law}: recital {expected} is numbered {number}")
        recital = control(f"{prefix}-{number}", f"Recital {number}", f"Recital {number}", [("", prose, [])])
        controls.append({"id": recital.pop("id"), "class": "recital"} | recital)
    return {"id": f"{prefix}s", "title": f"Recitals of {facts['regulation']}", "controls": controls}


def legacy(source: bytes) -> list[str]:
    """The recitals of an older act that EUR-Lex has only as plain HTML, with no marks: a paragraph that starts with
    its number, and the next ones until another number. The numbers of the footnotes are written right after a word,
    as in Commission(1); they count up through the act, and are left out, as in the other acts."""
    page = html.unescape(source.decode("utf-8"))
    start, end = page.find("Whereas"), page.find("HAVE ADOPTED")
    if start < 0 or end < start:
        raise Failure("no recitals between 'Whereas' and 'HAVE ADOPTED'")
    paragraphs = [clean(re.sub(r"<[^>]+>", " ", each)) for each in re.findall(r"<p>(.*?)</p>", page[start:end], re.S)]
    found: list[str] = []
    for each in paragraphs:
        if re.match(r"\(\d+\) ", each):
            found.append(each)
        elif found and each:
            found[-1] += " " + each
    notes = [int(number) for each in found for number in re.findall(r"(?<=[^\W\d]|\))\((\d+)\)", each)]
    if notes != list(range(notes[0], notes[0] + len(notes))) if notes else False:
        raise Failure(f"the footnotes of the recitals are not numbered in order: {notes}")
    return [re.sub(r"(?<=[^\W\d]|\))\(\d+\)", "", each) for each in found]


def download(celex: str, kind: str = "application/xhtml+xml") -> bytes:
    request = urllib.request.Request(
        f"http://publications.europa.eu/resource/celex/{celex}",
        headers={"Accept": kind, "Accept-Language": "eng"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def words(value: str) -> list[str]:
    return re.findall(r"\w+", value)


def spoken(value) -> list[str]:
    """Every word a catalog part holds, labels included, in order."""
    out = []
    for prop in value.get("props", []):
        if value.get("name") == "item" and prop["name"] == "label":
            out += words(prop["value"])
    out += words(value.get("prose", ""))
    for part in value.get("parts", []):
        out += spoken(part)
    return out


POINT = re.compile(r"\(?[a-z0-9]+\)|[ivx]+\)|—|-|•|\d+(?:\.\d+)*\.")
PARAGRAPH = re.compile(r"(\d+[a-z]*)\.\s+")


def from_journal(root: ET.Element) -> None:
    """Give an act as the Official Journal printed it the shape of a consolidated text, which the reader knows: the
    heading of an article, its numbered paragraphs, and points laid out as tables of a label and a text."""
    for node in root.iter():
        kind = classes(node)
        if "oj-ti-art" in kind:
            node.set("class", "title-article-norm")
        elif "oj-sti-art" in kind:
            node.set("class", "stitle-article-norm")
    for node in list(root.iter()):
        if re.fullmatch(r"\d{3}\.\d{3}", node.get("id") or ""):
            first = next(iter(node), None)
            match = PARAGRAPH.match(first.text or "") if first is not None else None
            if match:
                first.text = first.text[match.end():]
                number = ET.Element(X + "span", {"class": "no-parag"})
                number.text = f"{match[1]}."
                # The rest of the paragraph in one block, as a consolidated text has it.
                body = ET.Element(X + "div")
                for child in list(node):
                    node.remove(child)
                    body.append(child)
                node.extend([number, body])
    # Innermost tables first, so that a point inside a point is already a point.
    for parent in reversed(list(root.iter())):
        for index, table in reversed(list(enumerate(parent))):
            if table.tag != X + "table":
                continue
            rows = [row for section in table for row in ([section] if section.tag == X + "tr" else section) if row.tag == X + "tr"]
            cells = [[cell for cell in row if cell.tag == X + "td"] for row in rows]
            # Some annexes indent their numbered points with an empty first column.
            cells = [each[1:] if len(each) == 3 and not clean(text(each[0])) else each for each in cells]
            if not rows or any(len(each) != 2 or not POINT.fullmatch(clean(text(each[0]))) for each in cells):
                continue
            grids = []
            for label, body in cells:
                grid = ET.Element(X + "div", {"class": "grid-container"})
                grid.append(label)
                grid.append(body)
                label.tag = body.tag = X + "div"
                grids.append(grid)
            grids[-1].tail = table.tail
            parent.remove(table)
            for offset, grid in enumerate(grids):
                parent.insert(index + offset, grid)


def build(law: str, facts: dict, folder: Path) -> dict:
    source = verify(folder / f"{law}.xhtml", facts["sha256"])
    reasons = [recitals(law, act, verify(folder / act["file"], act["sha256"])) for act in facts["acts"]]
    root = ET.fromstring(source)
    if facts.get("format") == "oj":
        from_journal(root)
    nodes = {node.get("id"): node for node in root.iter() if re.fullmatch(r"(art|anx)_[0-9IVXLC]+[a-z]*", node.get("id") or "")}
    articles = [article(law, node) for key, node in nodes.items() if key.startswith("art_")]
    by_point = facts.get("annexes-by-point", [])
    annexes = [annex(law, node, key.removeprefix("anx_") in by_point) for key, node in nodes.items() if key.startswith("anx_")]
    if len(articles) != facts["articles"]:
        raise Failure(f"expected {facts['articles']} articles, found {len(articles)}")
    # Word for word: nothing lost, added or moved between the official text and the catalog.
    for node, group in zip(nodes.values(), articles + annexes):
        official = words(clean(text(node)))
        ours = said(group)
        if official != ours:
            raise Failure(f"{group['title']}: {difference(official, ours)}")
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{facts['celex']}")),
            "metadata": {
                "title": f"{facts['title']} — {facts['regulation']} — OSCAL Catalog",
                "last-modified": facts["modified"],
                "version": facts["celex"],
                "oscal-version": "1.1.2",
                "props": [{"name": "source-sha256", "value": each["sha256"], "ns": NS, "remarks": each["celex"]} for each in [facts, *facts["acts"]]],
                "links": [{"href": facts["eli"], "rel": "canonical", "text": f"Official Journal version of {facts['regulation']}"}],
                "remarks": f"Generated word for word from {'the act as the Official Journal printed it' if facts.get('format') == 'oj' else 'the consolidated text of the Publications Office of the European Union'} by tools/build.py. Only the Official Journal is authentic. Not legal advice.",
            },
            "groups": reasons + articles + annexes,
        }
    }


def fetch(law: str, facts: dict, folder: Path) -> None:
    """Download the consolidated text and the original acts, and record their SHA-256 in facts."""
    for each, name in [(facts, f"{law}.xhtml"), *((act, act["file"]) for act in facts["acts"])]:
        content = download(each["celex"], "text/html" if name.endswith(".html") else "application/xhtml+xml")
        (folder / name).write_bytes(content)
        each["sha256"] = sha256(content)


def summary(catalog: dict) -> str:
    def inside(group: dict) -> list[dict]:
        return group.get("controls", []) + [each for inner in group.get("groups", []) for each in inside(inner)]

    controls = [control for group in catalog["catalog"]["groups"] for control in inside(group)]
    reasons = sum(control.get("class") == "recital" for control in controls)
    return f"controls {len(controls) - reasons}, recitals {reasons}, word for word"
