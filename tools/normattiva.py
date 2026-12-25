"""Italian laws, word for word from the Akoma Ntoso XML of Normattiva, the official database of the laws in force.

A group for each part of the act that Normattiva marks (capo, titolo, sezione), a control for each article, a part for
each paragraph (comma) and an item for each point (lettera) inside it; the annexes are controls of their own group.
Left out: the opening and closing formulas, and the notes that the administration writes to help the reading ("N O T E"),
which are not law. The notes that Normattiva adds after an article on how a change applies ("AGGIORNAMENTO") are kept
apart from the text, in a part of their own. The double brackets (( )) with which Normattiva marks the words a later act changed are left out too:
they are marks of the consolidation, not words of the law.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from common import NS, Failure, difference, sha256, verify

READS = ("normattiva",)

A = "{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}"
SITE = "https://www.normattiva.it"
LABEL = re.compile(r"(\d+(?:-?[a-z]+)?\.)\s+(?=\S)")
DIVISIONS = {"book", "part", "title", "chapter", "section", "subsection"}


def tag(node: ET.Element) -> str:
    return node.tag.removeprefix(A)


def text(node: ET.Element | None) -> str:
    """The words of a node, without the notes written to help the reader."""
    if node is None:
        return ""
    out = [node.text or ""]
    for child in node:
        if tag(child) != "authorialNote":
            out.append(text(child))
        out.append(child.tail or "")
    return "".join(out)


def clean(value: str) -> str:
    value = value.replace("\xa0", " ").replace("<br>", " ").replace("((", " ").replace("))", " ")
    return re.sub(r"\s+", " ", value).strip()


def paragraphs(node: ET.Element) -> str:
    """The text of a content: each <p> a paragraph."""
    found = [clean(text(p)) for p in node.iter(A + "p") if not any(tag(c) == "authorialNote" for c in p)] if node.find(A + "p") is not None else [clean(text(node))]
    return "\n\n".join(each for each in found if each)


def words(value: str) -> list[str]:
    return re.findall(r"\w+", value)


def token(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


def part(identifier: str, label: str, prose: str, inner: list[dict]) -> dict:
    out: dict = {"id": identifier, "name": "item"}
    if label:
        out["props"] = [{"name": "label", "value": label}]
    if prose:
        out["prose"] = prose
    if inner:
        out["parts"] = inner
    return out


def unique(identifier: str, used: set[str]) -> str:
    while identifier in used:
        identifier += "x"
    used.add(identifier)
    return identifier


def points(prefix: str, node: ET.Element) -> tuple[str, list[dict]]:
    """The introduction of a list and an item for each point."""
    intro = paragraphs(node.find(A + "intro")) if node.find(A + "intro") is not None else ""
    items, used = [], set()
    for point in node.findall(A + "point"):
        label = clean(text(point.find(A + "num")))
        inner_prose, inner = body(f"{prefix}.{token(label) or 'p'}", point)
        items.append(part(unique(f"{prefix}.{token(label) or 'p'}", used), label, inner_prose, inner))
    for child in node:
        if tag(child) not in ("intro", "point"):
            raise Failure(f"{prefix}: a list holds {tag(child)}")
    return intro, items


def body(prefix: str, node: ET.Element) -> tuple[str, list[dict]]:
    """The text of a paragraph or point and the items inside it."""
    prose, items = [], []
    for child in node:
        kind = tag(child)
        if kind in ("num", "heading"):
            continue
        if kind == "content":
            prose.append(paragraphs(child))
        elif kind == "list":
            intro, inner = points(prefix, child)
            prose.append(intro)
            items += inner
        else:
            raise Failure(f"{prefix}: a {tag(node)} holds {kind}")
    return "\n\n".join(each for each in prose if each), items


def notes_only(node: ET.Element) -> bool:
    return not clean(text(node))


UPDATE = re.compile(r"-{5,}|AGGIORNAMENTO \(\d+\)")
POINT = re.compile(r"([a-z](?:-?[a-z]+)?\)|\d+\))\s+(?=\S)")


def lines_of(paragraph: ET.Element) -> list[str]:
    return [line for line in (clean(each) for each in text(paragraph).split("\n")) if line]


def from_lines(lines: list[str]) -> tuple[list[str], list[tuple[str, list[str], list[tuple[str, str]]]]]:
    """A paragraph that Normattiva gives as lines of text, not marked up: the lines before the first numbered one, and
    for each numbered line its label, its lines and the points (a), b)...) under it."""
    before: list[str] = []
    found: list[tuple[str, list[str], list[tuple[str, str]]]] = []
    for line in lines:
        if match := LABEL.match(line):
            found.append((match[1], [line[match.end():]], []))
        elif found and (match := POINT.match(line)):
            found[-1][2].append((match[1], line[match.end():]))
        elif found and found[-1][2]:
            label, prose = found[-1][2][-1]
            found[-1][2][-1] = (label, f"{prose}\n\n{line}")
        elif found:
            found[-1][1].append(line)
        else:
            before.append(line)
    return before, found


def article(law: str, node: ET.Element) -> dict:
    number = clean(text(node.find(A + "num"))).rstrip(".")
    identifier = f"{law}-{token(number)}"
    title = clean(text(node.find(A + "heading")))
    children = [child for child in node if tag(child) not in ("num", "heading")]
    for child in children:
        if tag(child) not in ("paragraph", "section"):
            raise Failure(f"{number}: an article holds {tag(child)}")
        if tag(child) == "section" and not notes_only(child):
            raise Failure(f"{number}: a section that is not notes")
    children = [child for child in children if tag(child) == "paragraph"]
    # Normattiva sometimes gives the heading as a first paragraph with no number.
    first = children[0] if children else None
    if not title and first is not None and first.find(A + "num") is None and len(children) > 1:
        candidate = clean(text(first))
        if candidate and len(candidate) < 300 and not LABEL.match(candidate) and not UPDATE.match(candidate):
            title, children = candidate, children[1:]
    items, notes, used = [], [], set()

    def add(label: str, prose: str, inner: list[dict], old: str) -> None:
        key = unique(f"{identifier}_smt.{token(label) or 'p'}", used)
        items.append(part(key, label, prose, [rename(each, old, key) for each in inner]))

    for paragraph in children:
        label = clean(text(paragraph.find(A + "num")))
        lines = lines_of(paragraph)
        if notes or (lines and UPDATE.match(lines[0]) and not label):
            # The notes Normattiva adds on how a change applies, "AGGIORNAMENTO": not the text of the article.
            notes.append("\n\n".join(lines))
            continue
        if not label and sum(bool(LABEL.match(line)) for line in lines) >= 2:
            before, found = from_lines(lines)
            if not title and before:
                title, before = " ".join(before), []
            if before:
                add("", "\n\n".join(before), [], identifier)
            for each, prose, inner in found:
                add(each, "\n\n".join(prose), [part(f"{identifier}.{token(mark)}", mark, value, []) for mark, value in inner], identifier)
            continue
        prose, inner = body(identifier, paragraph)
        if not label and (match := LABEL.match(prose)):
            label, prose = match[1], prose[match.end():]
        if not label and not prose and not inner:
            continue
        add(label, prose, inner, identifier)
    statement: dict = {"id": f"{identifier}_smt", "name": "statement"}
    if len(items) == 1 and "props" not in items[0] and "parts" not in items[0]:
        statement["prose"] = items[0]["prose"]
    elif items:
        statement["parts"] = items
    control = {"id": identifier, "title": title or number, "props": [{"name": "label", "value": number}], "parts": [statement]}
    if notes:
        control["parts"].append({"id": f"{identifier}_upd", "name": "aggiornamento", "prose": "\n\n".join(notes)})
    official = words(clean(text(node)))
    ours = words(number) + words(title) + spoken(statement) + (words(control["parts"][-1]["prose"]) if notes else [])
    if official != ours:
        raise Failure(f"{number}: {difference(official, ours)}")
    return control


def rename(value: dict, old: str, new: str) -> dict:
    """The items of a paragraph, named after it."""
    value = dict(value, id=new + value["id"][len(old):])
    if "parts" in value:
        value["parts"] = [rename(each, old, new) for each in value["parts"]]
    return value


def spoken(value: dict) -> list[str]:
    out = []
    for prop in value.get("props", []):
        if prop["name"] == "label":
            out += words(prop["value"])
    out += words(value.get("prose", ""))
    for inner in value.get("parts", []):
        out += spoken(inner)
    return out


def division(law: str, node: ET.Element) -> dict:
    title = clean(f"{text(node.find(A + 'num'))} {text(node.find(A + 'heading'))}")
    group: dict = {"id": f"{law}-{token(node.get('eId') or title)}", "title": title or node.get("eId", "")}
    controls, groups = [], []
    for child in node:
        if tag(child) == "article":
            controls.append(article(law, child))
        elif tag(child) in DIVISIONS:
            groups.append(division(law, child))
        elif tag(child) not in ("num", "heading"):
            raise Failure(f"{title}: holds {tag(child)}")
    if controls:
        group["controls"] = controls
    if groups:
        group["groups"] = groups
    return group


def annexes(law: str, node: ET.Element | None) -> list[dict]:
    """Each annex as Normattiva gives it: a document of its own, with its text."""
    if node is None:
        return []
    controls, used = [], set()
    for attachment in node.findall(A + "attachment"):
        document = attachment.find(A + "doc")
        name = clean(document.get("name") or "")
        main = document.find(A + "mainBody")
        prose = "\n\n".join(line for p in main.iter(A + "p") for line in (clean(each) for each in text(p).split("\n")) if line)
        official, ours = words(clean(text(main))), words(prose)
        if official != ours:
            raise Failure(f"{name}: {difference(official, ours)}")
        identifier = unique(f"{law}-{token(name)}", used)
        control = {"id": identifier, "title": name, "props": [{"name": "label", "value": name}], "parts": [{"id": f"{identifier}_smt", "name": "statement", "prose": prose}]}
        controls.append(control)
    return [{"id": f"{law}-allegati", "title": "Allegati", "controls": controls}] if controls else []


def build(law: str, facts: dict, folder: Path) -> dict:
    source = verify(folder / facts["file"], facts["sha256"])
    act = ET.fromstring(source).find(A + "act")
    if act is None:
        raise Failure(f"{facts['file']} is not an act in Akoma Ntoso")
    expression = act.find(f"{A}meta/{A}identification/{A}FRBRExpression/{A}FRBRdate")
    groups, controls = [], []
    for child in act.find(A + "body"):
        if tag(child) == "article":
            controls.append(article(law, child))
        elif tag(child) in DIVISIONS:
            groups.append(division(law, child))
        else:
            raise Failure(f"the body holds {tag(child)}")
    groups += annexes(law, act.find(A + "attachments"))
    found = len(controls) + sum(len(group.get("controls", [])) for each in groups if each["id"] != f"{law}-allegati" for group in walk(each))
    if found != facts["articles"]:
        raise Failure(f"expected {facts['articles']} articles, found {found}")
    if expression is not None and expression.get("date") != facts["version"]:
        raise Failure(f"the text is the version of {expression.get('date')}, source.json says {facts['version']}")
    catalog: dict = {
        "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{facts['urn']}")),
        "metadata": {
            "title": f"{facts['title']} — OSCAL Catalog",
            "last-modified": f"{facts['version']}T00:00:00Z",
            "version": facts["version"],
            "oscal-version": "1.1.2",
            "props": [{"name": "source-sha256", "ns": NS, "value": facts["sha256"], "remarks": facts["file"]},
                      {"name": "urn-nir", "ns": NS, "value": facts["urn"]}],
            "links": [{"href": f"{SITE}/uri-res/N2Ls?{facts['urn']}", "rel": "canonical", "text": "Normattiva"}],
            "remarks": "Generated word for word from the Akoma Ntoso XML of Normattiva, the text in force on the date of its version, by "
                       "tools/build.py. Italian legal texts have no copyright (art. 5 of Law 633/1941). Only the Gazzetta Ufficiale is "
                       "authentic. Not legal advice.",
        },
    }
    if controls:
        catalog["controls"] = controls
    if groups:
        catalog["groups"] = groups
    return {"catalog": catalog}


def walk(group: dict) -> list[dict]:
    return [group] + [each for inner in group.get("groups", []) for each in walk(inner)]


def fetch(law: str, facts: dict, folder: Path) -> None:
    """Normattiva gives the XML in a session: open the act at its URN first, then ask for the text in force on a date."""
    agent = "Mozilla/5.0 (compatible; oscal-catalog-fetch)"
    with tempfile.TemporaryDirectory() as work:
        jar = str(Path(work) / "cookies")
        subprocess.run(["curl", "-sSf", "--max-time", "120", "-A", agent, "-c", jar, "-o", "/dev/null", f"{SITE}/uri-res/N2Ls?{facts['urn']}"], check=True)
        content = subprocess.run(
            ["curl", "-sSf", "--max-time", "300", "-A", agent, "-b", jar,
             f"{SITE}/do/atto/caricaAKN?dataGU={facts['dataGU']}&codiceRedaz={facts['codiceRedaz']}&dataVigenza={facts['vigenza']}"],
            check=True, capture_output=True).stdout
    if not content.startswith(b"<?xml"):
        raise Failure("Normattiva did not give XML")
    (folder / facts["file"]).write_bytes(content)
    facts["sha256"] = sha256(content)


def summary(catalog: dict) -> str:
    body = catalog["catalog"]
    groups = [each for group in body.get("groups", []) for each in walk(group)]
    annex = sum(len(group.get("controls", [])) for group in groups if group["id"].endswith("-allegati"))
    articles = len(body.get("controls", [])) + sum(len(group.get("controls", [])) for group in groups) - annex
    return f"articles {articles}, annexes {annex}, word for word"
