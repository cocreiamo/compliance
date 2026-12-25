"""RFCs published before the XML of the RFC Editor (before RFC 8650): word for word from the official plain text.

The plain text is the only official form, so each block of text between blank lines becomes a control, in its own
words. Without the official paragraph anchors of the XML, a paragraph is named by its section and its place in it,
counted here; the link goes to the section. Page headers and footers are dropped, and a paragraph that a page break
cuts in two is joined again.
"""

from __future__ import annotations

import re
import urllib.request
import uuid
from pathlib import Path

from common import NS, Failure, sha256, verify

READS = ("rfc-text",)

PAGE = re.compile(r"^(\S.*\s{2,}\[Page \d+\]|RFC \d+\s{2,}\S.*\s{2,}\w+ \d{4})$")
HEADING = re.compile(r"^(\d+(?:\.\d+)*)\.\s+(\S.*)$")


def clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def lines_of(plain: str) -> list[str]:
    """The lines of the text without the page breaks. Blank lines around a page break count as one, and none when
    the text goes on in lower case, since then the break cut a paragraph."""
    out: list[str] = []
    cut = False
    for line in plain.replace("\f", "\n").splitlines():
        line = line.rstrip()
        if PAGE.match(line):
            cut = True
            continue
        if cut and line:
            while out and not out[-1]:
                out.pop()
            if not line.lstrip()[:1].islower():
                out.append("")
            cut = False
        if line or not cut:
            out.append(line)
    return out


def body(plain: str, first: str, sections: int) -> list[str]:
    """The lines from section 1 to the section after the last one."""
    lines = lines_of(plain)
    starts = [i for i, line in enumerate(lines) if line == f"1.  {first}"]
    ends = [i for i, line in enumerate(lines) if re.match(rf"^{sections + 1}\.  ", line)]
    if not starts or not ends:
        raise Failure("cannot find the body in the plain text")
    return lines[starts[-1]:ends[-1]]


def blocks(lines: list[str]) -> list[list[str]]:
    out: list[list[str]] = [[]]
    for line in lines:
        if line:
            out[-1].append(line)
        elif out[-1]:
            out.append([])
    return [each for each in out if each]


def groups_of(lines: list[str], rfc: int) -> list[dict]:
    """One group for each section and subsection, in the order of the text, with one control for each block."""
    groups: list[dict] = []
    for block in blocks(lines):
        heading = HEADING.match(block[0]) if not block[0].startswith(" ") else None
        if heading:
            # A long heading wraps onto lines indented under its words.
            if any(not line.startswith(" ") for line in block[1:]):
                raise Failure(f"section {heading[1]}: a heading followed by text with no blank line")
            title = clean(" ".join([heading[2], *block[1:]]))
            groups.append({"id": f"rfc{rfc}-section-{heading[1]}", "title": f"{heading[1]}. {title}", "controls": []})
            continue
        if not groups:
            raise Failure("text before the first section")
        if not block[0].startswith(" ") and not any(line.startswith(" ") for line in block[1:]):
            # A figure may start at the margin, but its other lines are indented; text never starts there.
            raise Failure(f"a line that is neither a heading nor indented: {block[0]!r}")
        group = groups[-1]
        number = group["id"].removeprefix(f"rfc{rfc}-section-")
        paragraph = len(group["controls"]) + 1
        identifier = f"rfc{rfc}-{number}-{paragraph}"
        group["controls"].append({
            "id": identifier,
            "title": group["title"].split(". ", 1)[1],
            "props": [{"name": "label", "value": f"Section {number}, paragraph {paragraph}"}],
            "links": [{"href": f"https://www.rfc-editor.org/rfc/rfc{rfc}#section-{number}", "rel": "reference"}],
            "parts": [{"id": f"{identifier}_smt", "name": "statement", "prose": clean(" ".join(block))}],
        })
    return groups


def words(value: str) -> list[str]:
    return re.findall(r"\w+", value)


def build(name: str, facts: dict, folder: Path) -> dict:
    plain = verify(folder / facts["txt"]["file"], facts["txt"]["sha256"]).decode("utf-8")
    if not re.search(rf"^Request for Comments: {facts['rfc']}\b", plain, re.M):
        raise Failure(f"the plain text is not RFC {facts['rfc']}")
    lines = body(plain, facts["first"], facts["sections"])
    groups = groups_of(lines, facts["rfc"])
    numbers = [each["id"].removeprefix(f"rfc{facts['rfc']}-section-") for each in groups if "." not in each["id"].split("-")[-1]]
    if numbers != [str(n) for n in range(1, facts["sections"] + 1)]:
        raise Failure(f"expected sections 1 to {facts['sections']}, found {', '.join(numbers)}")
    for each in groups:
        below = any(other["id"].startswith(each["id"] + ".") for other in groups)
        if not each["controls"]:
            if not below:
                raise Failure(f"{each['title']} has no text")
            # A section that is only a heading for its subsections: OSCAL wants no empty list.
            del each["controls"]
    # Word for word: every word of the body is in the catalog, in the same order.
    official = [word for line in lines for word in words(line)]
    ours = [word for each in groups for word in words(each["title"]) + [w for c in each.get("controls", []) for w in words(c["parts"][0]["prose"])]]
    if official != ours:
        raise Failure("the catalog does not hold the words of the body in order")
    series = f" ({facts['series']})" if "series" in facts else ""
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/rfc{facts['rfc']}")),
            "metadata": {
                "title": f"RFC {facts['rfc']}{series} — {facts['title']} — OSCAL Catalog",
                "last-modified": facts["modified"],
                "version": f"RFC {facts['rfc']}",
                "oscal-version": "1.1.2",
                "props": [{"name": "source-sha256", "value": facts["txt"]["sha256"], "ns": NS, "remarks": facts["txt"]["file"]}],
                "links": [{"href": facts["canonical"], "rel": "canonical", "text": f"RFC {facts['rfc']} at the RFC Editor"}],
                "remarks": (
                    "Generated word for word from the official plain text of the RFC Editor by tools/build.py; this RFC has "
                    "no official XML. Paragraph numbers are counted here, not official. The text is © IETF Trust and the "
                    "persons identified as the document authors."
                ),
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Download the official plain text and record its SHA-256 in facts."""
    with urllib.request.urlopen(facts["txt"]["url"], timeout=120) as response:
        content = response.read()
    (folder / facts["txt"]["file"]).write_bytes(content)
    facts["txt"]["sha256"] = sha256(content)


def summary(catalog: dict) -> str:
    return f"controls {sum(len(group.get('controls', [])) for group in catalog['catalog']['groups'])}, word for word"
