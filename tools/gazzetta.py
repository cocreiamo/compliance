"""Acts that the Gazzetta Ufficiale publishes and Normattiva does not carry, such as the guidelines of an Italian
authority, word for word from the page of the act on gazzettaufficiale.it.

The Gazzetta serves the text of such an act as preformatted text, as it was printed: a paragraph starts with a line
indented by two spaces or more, and goes on over the lines at the margin. The reader makes a group for the preamble, up to
the line that `source.json` names as `premises` (such as "Premesso"); a group for the premises, with a control for each
numbered paragraph ("1. Considerazioni preliminari") and inside it one for each paragraph numbered below it ("7.1 ..."),
found in the order of their numbers, so that a number quoted at the start of a line ("2. Ai fini ...") is not taken for a
heading; a group for the decision, from the line that `decision` names ("Tutto cio' premesso, il Garante:"), with the
date and the signatures; and the footnotes, "(1) ...", in a group of their own. The annexes that the act publishes as PDFs
of their own are read as pdfclauses.py reads them. The words of the text are the words of the catalog, in order: the
Gazzetta writes an accented vowel at the end of a word as the vowel and an apostrophe ("e'", "liberta'"), and so does the
catalog.
"""

from __future__ import annotations

import html
import re
import urllib.request
import uuid
from pathlib import Path

import pdfclauses
from common import NS, Failure, difference, sha256, verify

READS = ("gazzetta",)

PRE = re.compile(r"<pre>(.*?)</pre>", re.S)
HEADING = re.compile(r"^ {2,}(\d+(?:\.\d+)*)\.?\s+(\S.*)$")
FOOTNOTE = re.compile(r"^\((\d+)\)\s")
WORD = re.compile(r"\w+")


def words(text: str) -> list[str]:
    return WORD.findall(text)


def text_of(page: str) -> list[str]:
    """The lines of the act: the preformatted text of the page, without its trailing spaces."""
    found = PRE.search(page)
    if not found:
        raise Failure("the page has no preformatted text")
    if "<" in found[1]:
        raise Failure("the preformatted text has markup in it")
    return [line.rstrip() for line in html.unescape(found[1]).split("\n")]


def paragraphs(lines: list[str]) -> list[str]:
    """Each paragraph, joined into one line: it starts with an indented line and goes on over the lines at the margin."""
    out: list[str] = []
    for line in lines:
        if not line.strip():
            continue
        if line[:1] == " " or not out:
            out.append(line.strip())
        else:
            out[-1] += " " + line.strip()
    return [re.sub(r"\s+", " ", each) for each in out]


def follows(new: str, last: str) -> bool:
    """A number comes next after another if it is its first child or the next of one of its ancestors: 7.1 after 7, 8
    after 7.2."""
    a, b = [int(n) for n in new.split(".")], [int(n) for n in last.split(".")] if last else []
    if a == b + [1]:
        return True
    return any(a == b[:at] + [b[at] + 1] for at in range(len(b)))


def premises(prefix: str, lines: list[str]) -> list[dict]:
    """The numbered paragraphs of the premises, as controls nested by their numbers."""
    found: list[tuple[str, str, list[str]]] = []  # number, heading, lines of text
    last, position = "", 0
    while position < len(lines):
        line = lines[position]
        match = HEADING.match(line)
        if match and follows(match[1], last) and len(line) - len(line.lstrip()) <= 4:
            heading = [match[0].strip()]
            position += 1
            while position < len(lines) and lines[position].strip() and lines[position][:1] != " ":
                heading.append(lines[position].strip())
                position += 1
            found.append((match[1], re.sub(r"\s+", " ", " ".join(heading)), []))
            last = match[1]
            continue
        if not found:
            if line.strip():
                raise Failure(f"text before the first numbered paragraph: {line.strip()[:80]!r}")
        else:
            found[-1][2].append(line)
        position += 1
    controls: list[dict] = []
    stack: list[tuple[int, dict]] = []
    for number, heading, body in found:
        ident = f"{prefix}-{number}"
        control: dict = {"id": ident, "class": "paragraph", "title": heading, "props": [{"name": "label", "value": number}]}
        if parts := paragraphs(body):
            control["parts"] = [{"id": f"{ident}_smt", "name": "statement",
                                 "parts": [{"id": f"{ident}_smt.{n}", "name": "paragraph", "prose": prose} for n, prose in enumerate(parts, 1)]}]
        level = number.count(".")
        while stack and stack[-1][0] >= level:
            stack.pop()
        (stack[-1][1].setdefault("controls", []) if stack else controls).append(control)
        stack.append((level, control))
    return controls


def read(prefix: str, lines: list[str], facts: dict) -> tuple[list[dict], list[str]]:
    """The groups of the act, and its words in order."""
    first = next(i for i, line in enumerate(lines) if line.strip())
    mark = next((i for i, line in enumerate(lines) if line.strip() == facts["premises"]), None)
    decision = next((i for i, line in enumerate(lines) if re.match(facts["decision"], line.strip())), None)
    notes = next((i for i, line in enumerate(lines) if i > (decision or 0) and FOOTNOTE.match(line)), len(lines))
    if mark is None or decision is None:
        raise Failure(f"no line is {facts['premises']!r}, or none starts as {facts['decision']!r}")
    groups = [
        {"id": f"{prefix}-preambolo", "class": "preamble", "title": lines[first].strip(),
         "parts": [{"id": f"{prefix}-preambolo_{n}", "name": "paragraph", "prose": prose} for n, prose in enumerate(paragraphs(lines[first + 1:mark]), 1)]},
        {"id": f"{prefix}-premesso", "class": "premises", "title": lines[mark].strip(), "controls": premises(prefix, lines[mark + 1:decision])},
        {"id": f"{prefix}-decisione", "class": "decision", "title": lines[decision].strip(),
         "parts": [{"id": f"{prefix}-decisione_{n}", "name": "paragraph", "prose": prose} for n, prose in enumerate(paragraphs(lines[decision + 1:notes]), 1)]},
    ]
    footnotes: list[tuple[str, str]] = []
    for line in lines[notes:]:
        if match := FOOTNOTE.match(line):
            footnotes.append((match[1], line[match.end():].strip()))
        elif line.strip():
            footnotes[-1] = (footnotes[-1][0], f"{footnotes[-1][1]} {line.strip()}")
    if footnotes:
        groups.append({"id": f"{prefix}-note", "class": "footnotes", "title": "Note",
                       "parts": [{"id": f"{prefix}-note_{number}", "name": "footnote", "props": [{"name": "label", "value": f"({number})"}],
                                  "prose": re.sub(r"\s+", " ", prose)} for number, prose in footnotes]})
    return groups, words("\n".join(lines[first:]))


def spoken(value) -> list[str]:
    """The words a group says, in order: "Note" is our title, not a word of the text."""
    if isinstance(value, list):
        return [word for each in value for word in spoken(each)]
    out = []
    if value.get("class") != "footnotes":
        out += words(value.get("title", ""))
    for prop in value.get("props", []):
        if prop["name"] == "label" and value.get("name") == "footnote":
            out += words(prop["value"])
    out += words(value.get("prose", ""))
    for key in ("parts", "controls", "groups"):
        out += spoken(value.get(key, []))
    return out


def build(name: str, facts: dict, folder: Path) -> dict:
    page = verify(folder / facts["file"], facts["sha256"][facts["file"]]).decode("utf-8")
    groups, official = read(facts["prefix"], text_of(page), facts)
    ours = spoken(groups)
    if ours != official:
        raise Failure(difference(official, ours))
    groups += [pdfclauses.annex(spec, facts, folder) for spec in facts.get("annexes", [])]
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [{"name": "source-sha256", "ns": NS, "value": value, "remarks": file} for file, value in facts["sha256"].items()],
                "links": [{"href": facts["url"], "rel": "canonical"}] + [{"href": href, "rel": "reference", "text": text} for text, href in facts.get("references", {}).items()],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Download the page of the act and the PDFs of its annexes from the addresses that `urls` gives them."""
    for file, url in facts["urls"].items():
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; oscal-catalog-fetch)"})
        with urllib.request.urlopen(request, timeout=120) as response:
            content = response.read()
        if file.endswith(".pdf") != content.startswith(b"%PDF"):
            raise Failure(f"{url} did not give what {file} should be")
        (folder / file).write_bytes(content)
        facts["sha256"][file] = sha256(content)


def summary(catalog: dict) -> str:
    def count(items: list[dict]) -> int:
        return sum(1 + count(item.get("controls", [])) for item in items)

    groups = catalog["catalog"]["groups"]
    paragraphs_ = sum(count(group.get("controls", [])) for group in groups)
    annexes = sum(1 for group in groups if group.get("class") == "annex")
    return f"numbered paragraphs {paragraphs_}, annexes {annexes}, word for word"
