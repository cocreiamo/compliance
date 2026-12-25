"""The basic security measures that the Italian National Cybersecurity Agency (ACN) sets for NIS entities, word for word
from the PDF of the annex to its determination.

The text is what `pdftotext -layout` gives, at the version source.json names. A group for each function ("1. GOVERNO
(GOVERN)") and each category ("1.1. Contesto organizzativo (GV.OC): ..."), with its description; a control for each
measure ("1.1.1. GV.OC-04: ..."), named after its code, with its description as statement and an item for each
requirement ("1.") and point ("a)") inside it. The tables of the Appendix are kept as the PDF lays them out. The
footnotes are kept in a group of their own; their numbers in the text, the page frame (running header, page numbers)
and the title at the top of the first page are left out. The words of the text are the words of the catalog, in order.
"""

from __future__ import annotations

import re
import urllib.request
import uuid
from pathlib import Path

from common import NS, Failure, difference, sha256, verify
from pdfclauses import layout

READS = ("acn-misure",)

FUNCTION = re.compile(r"^(\d+)\.\s+([A-ZÀ-Ù' ]+\([A-Z]+\))$")
CATEGORY = re.compile(r"^(\d+\.\d+)\.\s+(.*\(([A-Z]{2}\.[A-Z]{2})\):.*)$")
# The code ends with a colon, once with a full stop.
MEASURE = re.compile(r"^(\d+\.\d+\.\d+)\.\s+([A-Z]{2}\.[A-Z]{2}-\d{2})[:.]\s+(.*)$")
REQUIREMENT = re.compile(r"^\s{4,}(\d+)\.\s+(.*)$")
POINT = re.compile(r"^\s{4,}([a-z])\)\s+(.*)$")
WORD = re.compile(r"\w+")


def words(text: str) -> list[str]:
    return WORD.findall(text)


def pages(text: str, frame: str) -> tuple[list[str], list[tuple[str, str]]]:
    """The lines of the text without the page frame, and the footnotes, each with its number."""
    body: list[str] = []
    notes: list[tuple[str, str]] = []
    for page in text.split("\f"):
        lines = [line for line in page.split("\n") if not re.fullmatch(r"\s*\d+ di \d+\s*", line) and line.strip() != frame]
        # A footnote: its number alone at the margin, its text indented below, at the foot of the page.
        at = next((i for i, line in enumerate(lines) if re.fullmatch(r"\d+", line) and i + 1 < len(lines) and lines[i + 1].startswith("  ")), None)
        if at is not None:
            for line in lines[at:]:
                if re.fullmatch(r"\d+", line):
                    notes.append((line, ""))
                elif line.strip():
                    notes[-1] = (notes[-1][0], f"{notes[-1][1]} {line.strip()}".strip())
            lines = lines[:at]
        body += lines
    return body, notes


def joined(lines: list[str]) -> str:
    return re.sub(r"\s+", " ", " ".join(line.strip() for line in lines)).strip()


def unmark(text: str, numbers: list[str]) -> str:
    """The text without the numbers of the footnotes, which the PDF sets after a word: "compreso1."."""
    for number in numbers:
        text, found = re.subn(rf"(?<=[^\W\d]){number}(?=[\s.,;:)]|$)", "", text, count=1)
        if not found:
            raise Failure(f"the mark of footnote {number} is not in the text")
    return text


def build_groups(law: str, lines: list[str]) -> tuple[list[dict], list[str]]:
    """The groups, and the lines the catalog says, for the word check."""
    groups: list[dict] = []
    current: list | None = None  # the lines of the open text: a description, a requirement or a point
    function = category = control = requirement = None
    appendix: list[str] = []
    in_appendix = False

    started = False
    for line in lines:
        bare = line.strip()
        if not started:
            if FUNCTION.match(line):
                started = True
            else:
                continue
        if bare == "Appendice" or in_appendix:
            in_appendix = True
            appendix.append(line)
            continue
        if match := FUNCTION.match(line):
            function = {"id": f"{law}-{match[1]}", "class": "function", "title": match[2], "props": [{"name": "label", "value": match[1]}], "groups": []}
            groups.append(function)
            current, category, control, requirement = None, None, None, None
        elif match := CATEGORY.match(line):
            category = {"id": f"{law}-{match[3].lower()}", "class": "category", "props": [{"name": "label", "value": match[1]}], "_lines": [match[2]], "controls": []}
            function["groups"].append(category)
            current, control, requirement = category["_lines"], None, None
        elif match := MEASURE.match(line):
            control = {"id": f"{law}-{match[2].lower()}", "class": "measure", "title": match[2], "props": [{"name": "label", "value": match[1]}],
                       "_lines": [match[3]], "_items": []}
            category["controls"].append(control)
            current, requirement = control["_lines"], None
        elif control is not None and (match := REQUIREMENT.match(line)):
            requirement = {"label": f"{match[1]}.", "lines": [match[2]], "points": []}
            control["_items"].append(requirement)
            current = requirement["lines"]
        elif requirement is not None and current is not None and (match := POINT.match(line)) and control["_items"] and control["_items"][-1] is requirement:
            point = {"label": f"{match[1]})", "lines": [match[2]]}
            requirement["points"].append(point)
            current = point["lines"]
        elif bare:
            if current is None:
                raise Failure(f"a line out of place: {bare}")
            current.append(bare)
    return groups, appendix


def finish(law: str, groups: list[dict], appendix: list[str], notes: list[tuple[str, str]]) -> list[dict]:
    """The groups as OSCAL, from the lines collected."""
    for function in groups:
        for category in function["groups"]:
            description = joined(category.pop("_lines"))
            title, _, rest = description.partition("): ")
            category["title"] = f"{title})"
            category["parts"] = [{"id": f"{category['id']}_ovw", "name": "overview", "prose": rest}]
            for control in category["controls"]:
                statement: dict = {"id": f"{control['id']}_smt", "name": "statement", "prose": joined(control.pop("_lines"))}
                items = []
                for requirement in control.pop("_items"):
                    rid = f"{control['id']}_smt.{requirement['label'].rstrip('.')}"
                    item: dict = {"id": rid, "name": "item", "props": [{"name": "label", "value": requirement["label"]}], "prose": joined(requirement["lines"])}
                    if requirement["points"]:
                        item["parts"] = [{"id": f"{rid}.{point['label'].rstrip(')')}", "name": "item", "props": [{"name": "label", "value": point["label"]}],
                                          "prose": joined(point["lines"])} for point in requirement["points"]]
                    items.append(item)
                if items:
                    statement["parts"] = items
                control["parts"] = [statement]
    if appendix:
        title = appendix[0].strip()
        tables, table = [], None
        for line in appendix[1:]:
            if line.strip().startswith("Tabella "):
                table = {"title": line.strip(), "lines": []}
                tables.append(table)
            elif table is not None:
                table["lines"].append(line.rstrip())
            elif line.strip():
                raise Failure(f"a line out of place in the appendix: {line.strip()}")
        parts = []
        for index, each in enumerate(tables, 1):
            body = "\n".join(each["lines"]).strip("\n")
            parts.append({"id": f"{law}-appendice_t{index}", "name": "table", "title": each["title"], "prose": f"```\n{body}\n```"})
        groups.append({"id": f"{law}-appendice", "class": "appendix", "title": title, "parts": parts})
    if notes:
        groups.append({"id": f"{law}-note", "class": "footnotes", "title": "Note",
                       "parts": [{"id": f"{law}-note_{number}", "name": "footnote", "props": [{"name": "label", "value": number}], "prose": prose}
                                 for number, prose in notes]})
    return groups


def spoken(value) -> list[str]:
    if isinstance(value, list):
        return [word for each in value for word in spoken(each)]
    out = []
    for prop in value.get("props", []):
        if prop["name"] == "label":
            out += words(prop["value"])
    if value.get("class") != "footnotes":  # "Note" is our title, not a word of the text
        out += words(value.get("title", ""))
    out += words(value.get("prose", ""))
    for key in ("parts", "controls", "groups"):
        out += spoken(value.get(key, []))
    return out


def build(name: str, facts: dict, folder: Path) -> dict:
    verify(folder / facts["file"], facts["sha256"])
    text = layout(folder / facts["file"], facts["pdftotext"])
    lines, notes = pages(text, facts["frame"])
    numbers = [number for number, _ in notes]
    lines = unmark("\n".join(lines), numbers).split("\n")
    groups, appendix = build_groups(facts["prefix"], lines)
    groups = finish(facts["prefix"], groups, appendix, notes)
    start = next(i for i, line in enumerate(lines) if FUNCTION.match(line))
    official = words("\n".join(lines[start:])) + [w for number, prose in notes for w in words(number) + words(prose)]
    ours = spoken(groups)
    if official != ours:
        raise Failure(difference(official, ours))
    measures = sum(len(category["controls"]) for function in groups if function.get("class") == "function" for category in function["groups"])
    if measures != facts["measures"]:
        raise Failure(f"expected {facts['measures']} measures, found {measures}")
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{facts['url']}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [{"name": "source-sha256", "ns": NS, "value": facts["sha256"], "remarks": facts["file"]}],
                "links": [{"href": facts["url"], "rel": "canonical"}, {"href": facts["determination"], "rel": "reference", "text": facts["adopted"]}],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    request = urllib.request.Request(facts["url"], headers={"User-Agent": "Mozilla/5.0 (compatible; oscal-catalog-fetch)"})
    with urllib.request.urlopen(request, timeout=120) as response:
        content = response.read()
    if not content.startswith(b"%PDF"):
        raise Failure("the address did not give a PDF")
    (folder / facts["file"]).write_bytes(content)
    facts["sha256"] = sha256(content)


def summary(catalog: dict) -> str:
    groups = catalog["catalog"]["groups"]
    measures = [control for function in groups if function.get("class") == "function" for category in function["groups"] for control in category["controls"]]
    requirements = sum(len(control["parts"][0].get("parts", [])) for control in measures)
    return f"measures {len(measures)}, requirements {requirements}, word for word"
