"""NIST AI publications laid out as the Generative AI Profile (NIST AI 600-1), word for word from the PDF.

The text is what `pdftotext -bbox-layout` gives, at the version source.json names: each word with its place on the
page. The reader keeps the numbered sections and Appendix A, from the first section to the appendix that holds the
references. It leaves out the cover, the table of contents, the page numbers, the footnotes and the marks that point
to them (the words smaller than the text), the references, and the header row of each table. The ligatures the
PDF draws as one glyph (ﬁ) are written as their letters (fi).

Sections 1 and 2 and Appendix A are read by the blocks of text pdftotext finds: a heading is a block with a number,
a paragraph or a list item is a block; a block at the top of a page that goes on with the last one of the page before
is joined to it. The risks of section 2 (2.1, 2.2, ...) are controls, each with its Trustworthy AI Characteristics.
The tables of section 3 are read word by word: each word goes to the column (Action ID, Suggested Action, GAI Risks)
in which it starts, as the header row of the table places them; the lines of a column are cut into cells where a
wider space parts them, and each cell goes to the row of the
Action ID nearest to it; a row with two cells in a column stops the build. Each subcategory (GOVERN 1.1) is a control, with its AI
Actor Tasks; each suggested action is a control inside it, with its GAI Risks as a property.

Every word kept from the PDF is in the catalog as many times as in the PDF, and no other word is.
"""

from __future__ import annotations

import html
import re
import subprocess
import uuid
from collections import Counter
from pathlib import Path

from common import NS, Failure, sha256, verify

READS = ("nist-ai-pdf",)

WORD = re.compile(r"\w+")
SMALL = 10.5  # the height of the footnote numbers and of the marks that point to them; the text is 13 or more
SUBCATEGORY = re.compile(r"(GOVERN|MAP|MEASURE|MANAGE) (\d+\.\d+):")
# As printed: the PDF has one as "GV4.3--001". The identifier is made from its parts; the title keeps the print.
ACTION = re.compile(r"(GV|MP|MS|MG)-?(\d+\.\d+)-+(\d{3})")
SECTION = re.compile(r"(\d+(?:\.\d+)*\.)$")
APPENDIX = re.compile(r"(Appendix [A-Z]\.|(?:[A-Z]|\d+)(?:\.\d+)+\.)\s+(.+)")
NUMBERED_ITEM = re.compile(r"(\d+\.)\s+(.+)", re.S)
CHARACTERISTICS = re.compile(r"(Trustworthy AI Characteristics?):\s+(.+)", re.S)
ACTORS = re.compile(r"(AI Actor Tasks|AI Actors):")
# The PDF draws ff, fi, fl, ffi and ffl as one glyph: they are the letters.
LIGATURES = str.maketrans({"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"})
END = (".", "?", "!", ":", ";", "”", ")")


def words(text: str) -> list[str]:
    return WORD.findall(text)


# ---- The words of the PDF and their places

def read(pdf: Path, version: str) -> str:
    found = subprocess.run(["pdftotext", "-v"], capture_output=True, text=True).stderr.split("\n")[0]
    if found.strip() != f"pdftotext version {version}":
        raise Failure(f"this text was read with pdftotext {version}, here there is {found.strip()!r}: the layout may differ")
    return subprocess.run(["pdftotext", "-bbox-layout", str(pdf), "-"], check=True, capture_output=True).stdout.decode("utf-8")


BOX = r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"'


def pages_of(layout: str) -> list[list[list[list[dict]]]]:
    """Each page as its blocks, each block as its lines, each line as its words: text, x0, y0, x1, y1. Without the
    page number, the footnotes and the marks that point to them."""
    pages = []
    for number, page in enumerate(layout.split("<page ")[1:], 1):
        found = [[[{"text": html.unescape(w[5]).translate(LIGATURES), "x0": float(w[1]), "y0": float(w[2]), "x1": float(w[3]), "y1": float(w[4]), "page": number}
                   for w in re.finditer(rf"<word {BOX}>([^<]*)</word>", line)]
                  for line in re.findall(r"<line [^>]*>(.*?)</line>", block, re.S)]
                 for block in re.findall(r"<block [^>]*>(.*?)</block>", page, re.S)]
        small = [w for b in found for line in b for w in line if w["y1"] - w["y0"] < SMALL]
        # A footnote starts with its number, small, at the left margin: the rest of the page is footnotes.
        foot = min((w["y0"] for w in small if w["x0"] < 80), default=10_000)
        kept = []
        for block in found:
            lines = [[w for w in line if w["y1"] - w["y0"] >= SMALL and w["y0"] < foot - 1 and w["y0"] < 730] for line in block]
            lines = [line for line in lines if line]
            if lines:
                kept.append(lines)
        pages.append(kept)
    return pages


def text_of(line: list[dict]) -> str:
    return " ".join(w["text"] for w in line)


def block_text(block: list[list[dict]]) -> str:
    return " ".join(text_of(line) for line in block)


# ---- Sections 1, 2 and Appendix A, block by block

def elements(blocks: list[list[list[dict]]]) -> list[dict]:
    """Headings, paragraphs and list items, in order."""
    out: list[dict] = []
    bullets = lambda b: all(text_of(line) == "•" for line in b)  # noqa: E731
    # Bullets drawn apart from their text, and the text block beside them, whichever comes first.
    pairs = {}
    for block in blocks:
        if bullets(block) and len(block) > 1:
            first = block[0][0]
            beside = next((b for b in blocks if b is not block and b[0][0]["page"] == first["page"] and 0 < b[0][0]["x0"] - first["x0"] < 30
                           and abs(b[0][0]["y0"] - first["y0"]) < 3 and not bullets(b)), None)
            if beside is None:
                raise Failure(f"page {first['page']}: bullets with no text beside them")
            pairs[id(block)] = beside
    consumed = {id(b) for b in pairs.values()}
    blocks = [b for b in blocks if id(b) not in consumed]
    index = 0
    while index < len(blocks):
        block = blocks[index]
        first = block[0][0]
        text = block_text(block)
        following = blocks[index + 1] if index + 1 < len(blocks) else None
        if SECTION.fullmatch(text) and following and abs(following[0][0]["y0"] - first["y0"]) < 3:
            out.append({"kind": "heading", "label": text, "title": block_text(following), "page": first["page"], "top": first["y0"]})
            index += 2
            continue
        if len(block) == 1 and (match := APPENDIX.fullmatch(text)):
            out.append({"kind": "heading", "label": match[1], "title": match[2], "page": first["page"], "top": first["y0"]})
        elif id(block) in pairs:
            # Each line of the text block beside the bullets is an item, or goes on with the item above it.
            beside = pairs[id(block)]
            tops = [line[0]["y0"] for line in block]
            items: list[str] = []
            for line in beside:
                # A line starts an item where a bullet stands beside it, or in it; otherwise it goes on with the item above.
                if line[0]["text"] == "•":
                    items.append(text_of(line[1:]))
                elif any(abs(top - line[0]["y0"]) < 3 for top in tops) or not items:
                    items.append(text_of(line))
                else:
                    items[-1] += " " + text_of(line)
            out += [{"kind": "item", "text": item, "page": first["page"], "top": first["y0"]} for item in items]
        elif first["text"] == "•" and len(block[0]) > 1:
            # Bullets in the lines of the block: each starts an item.
            for line in block:
                if line[0]["text"] == "•":
                    out.append({"kind": "item", "text": text_of(line[1:]), "page": first["page"], "top": line[0]["y0"]})
                else:
                    out[-1]["text"] += " " + text_of(line)
        elif text == "•":
            # A bullet in a block of its own: the block after it is the item.
            out.append({"kind": "item", "text": block_text(following), "page": first["page"], "top": first["y0"]})
            index += 2
            continue
        elif len(block) == 1 and first["x0"] < 80 and not text.endswith(END) and len(words(text)) <= 8 and not CHARACTERISTICS.match(text):
            out.append({"kind": "subheading", "title": text, "page": first["page"], "top": first["y0"]})
        elif (match := NUMBERED_ITEM.fullmatch(text)) and first["x0"] > 80:
            out.append({"kind": "item", "label": match[1], "text": match[2], "page": first["page"], "top": first["y0"]})
        else:
            out.append({"kind": "paragraph", "text": text, "page": first["page"], "top": first["y0"], "x": first["x0"]})
        index += 1
    # A paragraph or an item cut by the end of a page goes on in the first block of the next page.
    joined: list[dict] = []
    for element in out:
        last = joined[-1] if joined else None
        if (element["kind"] == "paragraph" and last and last["kind"] in ("paragraph", "item") and element["page"] == last["page"] + 1
                and not last["text"].endswith(END) and element is next(e for e in out if e["page"] == element["page"])):
            last["text"] += " " + element["text"]
            continue
        joined.append(element)
    return joined


def paragraphs(prefix: str, found: list[dict]) -> list[dict]:
    """Parts for paragraphs, items and the sections that an unnumbered heading opens."""
    parts: list[dict] = []
    target = parts
    count = 0
    for element in found:
        count += 1
        identifier = f"{prefix}_{count}"
        if element["kind"] == "subheading":
            section = {"id": identifier, "name": "section", "title": element["title"], "parts": []}
            parts.append(section)
            target = section["parts"]
        elif element["kind"] == "item":
            part = {"id": identifier, "name": "item"}
            if "label" in element:
                part["props"] = [{"name": "label", "value": element["label"]}]
            target.append({**part, "prose": element["text"]})
        elif (match := CHARACTERISTICS.fullmatch(element["text"])):
            parts.append({"id": f"{prefix}_tac", "name": "trustworthy-ai-characteristics", "title": match[1], "prose": match[2]})
        else:
            target.append({"id": identifier, "name": "paragraph", "prose": element["text"]})
    return [part for part in parts if part.get("parts", True)]


def sections(prefix: str, found: list[dict]) -> list[dict]:
    """A group for each section of the first level, a control for each one below."""
    groups: list[dict] = []
    current: list[dict] = []
    for element in found:
        if element["kind"] == "heading":
            current = []
            label = element["label"].removeprefix("Appendix ")
            identifier = f"{prefix}-{label.rstrip('.').lower()}"
            item = {"id": identifier, "class": "section", "title": element["title"], "props": [{"name": "label", "value": element["label"]}],
                    "elements": current}
            depth = label.count(".")
            appendix = label[0].isalpha()
            if depth == 1:
                groups.append(item)
            elif not groups:
                raise Failure(f"{element['label']} has no section above it")
            elif appendix and depth == 2:
                groups[-1].setdefault("groups", []).append(item)
            elif not appendix and depth == 2:
                item["class"] = "risk" if label.startswith("2.") else "section"
                groups[-1].setdefault("controls", []).append(item)
            elif appendix and depth == 3 and groups[-1].get("groups"):
                groups[-1]["groups"][-1].setdefault("controls", []).append(item)
            else:
                raise Failure(f"{element['label']}: a section deeper than the reader knows")
        else:
            if not groups:
                raise Failure(f"text before the first section: {element.get('text', element.get('title'))[:60]}")
            current.append(element)

    def finish(item: dict) -> dict:
        parts = paragraphs(item["id"], item.pop("elements"))
        if parts:
            item["parts"] = parts
        for inner in item.get("controls", []) + item.get("groups", []):
            finish(inner)
        return item

    return [finish(group) for group in groups]


# ---- The tables of section 3, word by word

def lines_by_place(found: list[dict], tolerance: float = 2.5) -> list[list[dict]]:
    """Words in lines, top to bottom and left to right, page by page."""
    lines: list[list[dict]] = []
    for word in sorted(found, key=lambda w: (w["page"], w["y0"], w["x0"])):
        if lines and lines[-1][0]["page"] == word["page"] and abs(lines[-1][0]["y0"] - word["y0"]) <= tolerance:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda w: w["x0"]) for line in lines]


def cells(found: list[dict]) -> list[dict]:
    """The words of a column in cells: a cell ends where a wider space than between lines, or a page, follows."""
    out: list[dict] = []
    for line in lines_by_place(found):
        top, bottom, page = min(w["y0"] for w in line), max(w["y1"] for w in line), line[0]["page"]
        if out and out[-1]["page"] == page and top - out[-1]["bottom"] < 5:
            out[-1]["lines"].append(line)
            out[-1]["bottom"] = bottom
        else:
            out.append({"page": page, "top": top, "bottom": bottom, "lines": [line]})
    for cell in out:
        cell["text"] = " ".join(text_of(line) for line in cell["lines"])
    return out


def table(subcategory: dict, rows_words: list[dict], bounds: tuple[float, float]) -> None:
    """The rows of the table of a subcategory: an Action ID, its suggested action and its GAI risks."""
    action_x, risk_x = bounds
    columns: dict[str, list[dict]] = {"id": [], "action": [], "risks": []}
    for word in rows_words:
        column = "id" if word["x0"] < action_x - 8 else "risks" if word["x0"] >= risk_x - 10 else "action"
        columns[column].append(word)
    identifiers = []
    for word in columns["id"]:
        if not ACTION.fullmatch(word["text"]):
            raise Failure(f"page {word['page']}: {word['text']!r} in the column of the Action IDs")
        identifiers.append({"id": word["text"], "page": word["page"], "middle": (word["y0"] + word["y1"]) / 2, "action": [], "risks": []})
    if not identifiers:
        raise Failure(f"{subcategory['title']}: a table with no Action ID")
    for column in ("action", "risks"):
        for cell in cells(columns[column]):
            # The Action ID nearest to the cell: inside its height, or above or below it.
            near = sorted((max(cell["top"] - row["middle"], row["middle"] - cell["bottom"], 0), index)
                          for index, row in enumerate(identifiers) if row["page"] == cell["page"])
            if not near or near[0][0] > 40:
                raise Failure(f"page {cell['page']}: a cell with no Action ID beside it: {cell['text'][:60]}")
            if len(near) > 1 and near[1][0] == near[0][0]:
                raise Failure(f"page {cell['page']}: a cell between two Action IDs: {cell['text'][:60]}")
            beside = [identifiers[near[0][1]]]
            if beside[0][column]:
                raise Failure(f"{beside[0]['id']}: two cells of {column}: {beside[0][column][0][:40]} | {cell['text'][:40]}")
            beside[0][column].append(cell["text"])
    for row in identifiers:
        parsed = ACTION.fullmatch(row["id"])
        control: dict = {"id": f"{subcategory['prefix']}-{parsed[1].lower()}-{parsed[2]}-{parsed[3]}", "class": "suggested-action", "title": row["id"],
                         "props": [{"name": "label", "value": row["id"]}]}
        if row["risks"]:
            control["props"].append({"name": "gai-risks", "ns": NS, "value": " ".join(row["risks"])})
        if not row["action"]:
            raise Failure(f"{row['id']}: no suggested action")
        control["parts"] = [{"id": f"{control['id']}_smt", "name": "statement", "prose": " ".join(row["action"])}]
        subcategory["control"].setdefault("controls", []).append(control)


def suggested_actions(prefix: str, found: list[dict]) -> tuple[list[dict], list[str]]:
    """A group for each function, a control for each subcategory, a control inside it for each suggested action. Also
    the words of the header rows, which are not in the catalog."""
    functions: dict[str, dict] = {}
    headers: list[str] = []
    state = ""
    subcategory: dict = {}
    bounds = (0.0, 0.0)
    body: list[dict] = []

    def close() -> None:
        nonlocal body
        if body:
            table(subcategory, body, bounds)
        body = []

    for line in lines_by_place(found):
        text = text_of(line)
        match = SUBCATEGORY.match(text)
        if match and line[0]["x0"] < 50:
            close()
            function, number = match[1], match[2]
            short = {"GOVERN": "gv", "MAP": "mp", "MEASURE": "ms", "MANAGE": "mg"}[function]
            group = functions.setdefault(function, {"id": f"{prefix}-{function.lower()}", "class": "function", "title": function, "controls": []})
            control = {"id": f"{prefix}-{short}-{number}", "class": "subcategory", "title": f"{function} {number}",
                       "props": [{"name": "label", "value": f"{function} {number}"}],
                       "parts": [{"id": f"{prefix}-{short}-{number}_smt", "name": "statement", "prose": text[match.end():].strip()}]}
            group["controls"].append(control)
            subcategory = {"prefix": prefix, "title": control["title"], "control": control}
            state = "heading"
        elif line[0]["text"] == "Action" and len(line) > 1 and line[1]["text"] == "ID" and line[0]["x0"] < 50:
            close()
            named = {w["text"]: w["x0"] for w in line}
            bounds = (named["Suggested"], named.get("GAI", named["Risks"]))
            headers += words(text)
            state = "table"
        elif (actors := ACTORS.match(text)) and line[0]["x0"] < 50:
            close()
            subcategory["control"]["parts"].append({"id": f"{subcategory['control']['id']}_act", "name": "ai-actor-tasks",
                                                    "title": actors[1], "prose": text[actors.end():].strip()})
            state = "actors"
        elif state == "heading":
            subcategory["control"]["parts"][0]["prose"] += " " + text
        elif state == "actors":
            subcategory["control"]["parts"][-1]["prose"] += " " + text
        elif state == "table":
            body += line
        else:
            raise Failure(f"page {line[0]['page']}: text outside the tables: {text[:60]}")
    close()
    return list(functions.values()), headers


# ---- The catalog

def said(value) -> list[str]:
    """Every word of the catalog: titles, prose, labels not in the title and the GAI risks."""
    out: list[str] = []
    if isinstance(value, list):
        for inner in value:
            out += said(inner)
        return out
    if value.get("class") != "function":  # the name of a function: the tables say it in each subcategory
        for prop in value.get("props", []):
            if (prop["name"] == "label" and prop["value"] != value.get("title")) or prop["name"] == "gai-risks":
                out += words(prop["value"])
        out += words(value.get("title", ""))
    out += words(value.get("prose", ""))
    for key in ("parts", "controls", "groups"):
        out += said(value.get(key, []))
    return out


def build(name: str, facts: dict, folder: Path) -> dict:
    verify(folder / facts["file"], facts["sha256"][facts["file"]])
    pages = pages_of(read(folder / facts["file"], facts["pdftotext"]))
    blocks = [block for page in pages for block in page]
    # The first section and the appendix of references as headings, not as lines of the table of contents.
    first = next(i for i, b in enumerate(blocks) if [block_text(b), block_text(blocks[i + 1])] == facts["first"])
    last = next(i for i, b in enumerate(blocks) if block_text(b) == facts["last"])
    appendix = next(i for i, b in enumerate(blocks) if i > first and APPENDIX.fullmatch(block_text(b)) and block_text(b).startswith("Appendix A."))
    start = next(w for b in blocks[first:] for line in b for w in line if SUBCATEGORY.match(text_of(line)) and w is line[0])
    in_tables = lambda w: (w["page"], w["y0"]) >= (start["page"], start["y0"] - 1)  # noqa: E731
    before = [b for b in blocks[first:appendix] if not in_tables(b[0][0])]
    tables = [w for b in blocks[first:appendix] for line in b for w in line if in_tables(w)]
    if any(in_tables(w) for b in before for line in b for w in line):
        raise Failure("a block runs into the tables")
    prefix = facts["prefix"]
    groups = sections(prefix, elements(before))
    functions, headers = suggested_actions(prefix, tables)
    groups[-1].setdefault("groups", []).extend(functions)
    groups += sections(prefix, elements(blocks[appendix:last]))
    official = Counter(w for b in blocks[first:last] for line in b for word in line for w in words(word["text"])) - Counter(headers)
    ours = Counter(said(groups))
    if official != ours:
        lost, added = official - ours, ours - official
        raise Failure(f"words lost {dict(list(lost.items())[:12])}, added {dict(list(added.items())[:12])}")
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": facts["title"],
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [{"name": "source-sha256", "ns": NS, "value": facts["sha256"][facts["file"]], "remarks": facts["file"]}],
                "links": [{"href": facts["url"], "rel": "canonical"}],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    content = subprocess.run(["curl", "-sSfL", "--max-time", "300", "-A", "oscal-fetch", facts["download"]], check=True, capture_output=True).stdout
    (folder / facts["file"]).write_bytes(content)
    facts["sha256"][facts["file"]] = sha256(content)


def summary(catalog: dict) -> str:
    def every(items: list[dict]) -> list[dict]:
        return [c for item in items for c in [item, *every(item.get("controls", []))]]

    controls = every([c for g in catalog["catalog"]["groups"] for c in g.get("controls", []) + [x for inner in g.get("groups", []) for x in inner.get("controls", [])]])
    kinds = Counter(c.get("class") for c in controls)
    return f"risks {kinds['risk']}, subcategories {kinds['subcategory']}, suggested actions {kinds['suggested-action']}, word for word"
