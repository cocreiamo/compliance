"""Tables of a PDF whose rows are the entries of a standard, such as a framework core of functions, categories and
subcategories, read into nested groups and controls.

The layout text cannot say which column a word is in, so the table is read again with `pdftotext -bbox-layout`, which
gives the place of each word: a word is in the column whose header starts at or before it. source.json describes each
table under "entry-tables":

  caption   the line that opens the table in the text, and until: the first line after it
  pages     the first and last page of the PDF the table is on
  columns   the first word of the header of each column, left to right; the header, repeated on each page, is kept once
  levels    from the top down, the entries: each in a column, with the pattern of its identifier. An entry of the
            deepest level starts at a line of its column that starts with its identifier (start). An entry above it
            is the text of its column beside its children, from the first line of the first to the next entry, at
            the top of its cell or in the middle, and that text must hold its identifier (id); or, with single, it
            is one line that matches start. parent turns the identifier of an entry into the one of the entry above.
  fields    other columns, the text of each deepest entry on the lines level with it: a property, or a part, with
            items where a line starts with items
  marker    a pattern of marks that stand apart from the text of a cell, such as "A": a property of the entry

The words of the table are those of the layout text: the same words, as many times each, in the order of each
column. The repeated header and the page frame are left out.
"""

from __future__ import annotations

import re
import subprocess
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

from common import NS, Failure

WORD = re.compile(r"\w+")
ALIGNED = 3.0  # points: lines of two columns at most this far apart are level with each other
APART = 12.0  # points: a mark stands this far from the word before it, or from the start of its column


def words(text: str) -> list[str]:
    return WORD.findall(text)


def pages_of(pdf: Path, first: int, last: int) -> list[list[dict]]:
    """The lines of each page, as pdftotext places them: each with its words and their places."""
    out = subprocess.run(["pdftotext", "-bbox-layout", "-f", str(first), "-l", str(last), str(pdf), "-"],
                         check=True, capture_output=True).stdout.decode("utf-8")
    return parse(out)


def parse(xhtml: str) -> list[list[dict]]:
    doc = ElementTree.fromstring(xhtml[xhtml.index("<doc>"):xhtml.index("</doc>") + len("</doc>")])
    pages = []
    for page in doc:
        lines = []
        for line in page.iter():
            if line.tag.split("}")[-1] != "line":
                continue
            found = [{"text": w.text or "", "x": float(w.get("xMin")), "right": float(w.get("xMax")),
                      "y": float(w.get("yMin")), "bottom": float(w.get("yMax"))}
                     for w in line if w.tag.split("}")[-1] == "word"]
            if found:
                lines.append(found)
        pages.append(lines)
    return pages


def body_of(page: list[list[dict]], columns: list[str], header: Counter, caption: list[str] | None) -> tuple[list[dict], dict]:
    """The words of a page below the table's header and above the page number, and where each column starts."""
    flat = sorted((w for line in page for w in line), key=lambda w: (w["y"], w["x"]))
    top = 0.0
    if caption is not None:
        for line in page:
            if words(" ".join(w["text"] for w in line)) == caption:
                top = max(w["bottom"] for w in line)
                break
        else:
            raise Failure(f"the caption {' '.join(caption)!r} is not on the first page of its table")
    flat = [w for w in flat if w["y"] >= top - 0.5]
    first = next((w for w in flat if w["text"] == columns[0]), None)
    if first is None:
        raise Failure(f"a page of the table has no header {columns[0]!r}")
    starts = {}
    for name in columns:
        word = next((w for w in flat if w["text"] == name and abs(w["y"] - first["y"]) < 15), None)
        if word is None:
            raise Failure(f"a page of the table has no header {name!r}")
        starts[name] = word["x"]
    # The header: the words of the header vocabulary in the band of the first header line.
    flat = [w for w in flat if w["y"] >= first["y"] - 15]  # above the header: the frame of the page
    band = [w for w in flat if w["y"] < first["bottom"] + 12]
    taken: Counter = Counter()
    rest = []
    for w in band:
        each = words(w["text"])
        if each and all(taken[x] < header[x] for x in each):
            taken.update(each)
        else:
            rest.append(w)
    if taken != header:
        raise Failure(f"the header of a page is not {' '.join(sorted(header.elements()))!r}")
    body = rest + [w for w in flat if w["y"] >= first["bottom"] + 12]
    # The page number: the lowest line, digits alone.
    lowest = max((w["y"] for w in body), default=0)
    if all(re.fullmatch(r"\d+|[ivx]+", w["text"]) for w in body if abs(w["y"] - lowest) < 1):
        body = [w for w in body if abs(w["y"] - lowest) >= 1]
    return body, starts


def column_lines(pages: list[list[list[dict]]], spec: dict, header: Counter, caption: list[str]) -> dict[str, list[dict]]:
    """For each column, its lines in order: page, place, text and marks."""
    names = spec["columns"]
    marker = re.compile(spec["marker"]) if spec.get("marker") else None
    out: dict[str, list[dict]] = {name: [] for name in names}
    for number, page in enumerate(pages):
        body, starts = body_of(page, names, header, caption if number == 0 else None)
        rows: dict[tuple, list[dict]] = {}
        for line in page:
            ids = {id(w) for w in line}
            inside = [w for w in body if id(w) in ids]
            for w in inside:
                column = max((n for n in names if starts[n] <= w["x"] + 4), key=lambda n: starts[n], default=None)
                if column is None:
                    raise Failure(f"a word left of the table: {w['text']!r}")
                rows.setdefault((column, id(line)), []).append(w)
        for (column, _), found in rows.items():
            found.sort(key=lambda w: w["x"])
            text, marks = [], []
            for index, w in enumerate(found):
                before = found[index - 1]["right"] if index else starts[column]
                if marker and marker.fullmatch(w["text"]) and w["x"] - before > APART:
                    marks.append(w["text"])
                else:
                    text.append(w["text"])
            out[column].append({"page": number, "y": found[0]["y"], "x": found[0]["x"], "text": " ".join(text), "marks": marks})
    for column in out:
        out[column].sort(key=lambda line: (line["page"], line["y"], line["x"]))
    return out


def after(line: dict, start: dict) -> bool:
    return (line["page"], line["y"]) >= (start["page"], start["y"] - ALIGNED)


def read(pages: list[list[list[dict]]], spec: dict, caption: list[str], header_words: list[str]) -> list[dict]:
    """The entries of the table, nested: each a dict with level, id, lines, fields and children."""
    lines = column_lines(pages, spec, Counter(header_words), caption)
    levels = spec["levels"]
    claimed: set[int] = set()
    entries: list[list[dict]] = [[] for _ in levels]
    # Lines that are entries of their own.
    for depth, level in enumerate(levels):
        if level.get("single"):
            pattern = re.compile(level["start"])
            for line in lines[level["column"]]:
                if match := pattern.fullmatch(line["text"]):
                    entries[depth].append({"level": depth, "id": match[level.get("id-group", 1)], "lines": [line], "children": []})
                    claimed.add(id(line))
    # The deepest level: an entry at each line that starts with its identifier.
    deepest = len(levels) - 1
    level = levels[deepest]
    pattern = re.compile(level["start"])
    alone = [line for line in lines[level["column"]] if not line["text"]]
    for line in lines[level["column"]]:
        if not line["text"]:
            continue
        if match := pattern.match(line["text"]):
            entries[deepest].append({"level": deepest, "id": match[1], "lines": [line], "children": []})
        elif not entries[deepest]:
            raise Failure(f"text before the first entry of its column: {line['text']!r}")
        else:
            entries[deepest][-1]["lines"].append(line)
    # A mark on a line of its own, a little above or below the first line of its entry: it goes to the nearest.
    for line in alone:
        near = [entry for entry in entries[deepest] if entry["lines"][0]["page"] == line["page"]]
        if not near:
            raise Failure(f"a mark with no entry on its page: {line['marks']}")
        min(near, key=lambda entry: abs(entry["lines"][0]["y"] - line["y"]))["lines"].append(line)
    # The levels above: each starts level with its first child.
    for depth in range(deepest - 1, -1, -1):
        level, below = levels[depth], levels[depth + 1]
        if level.get("single"):
            continue
        column = [line for line in lines[level["column"]] if id(line) not in claimed]
        starts: list[tuple[str, dict]] = []
        for child in entries[depth + 1]:
            parent = re.sub(below["parent"][0], below["parent"][1], child["id"])
            if starts and starts[-1][0] == parent:
                continue
            starts.append((parent, child["lines"][0]))
        for index, (parent, start) in enumerate(starts):
            end = starts[index + 1][1] if index + 1 < len(starts) else None
            own = [line for line in column if after(line, start) and (end is None or not after(line, end))]
            if not own:
                raise Failure(f"no text of {parent} beside its entries")
            entries[depth].append({"level": depth, "id": parent, "lines": own, "children": []})
        if column and starts and not after(column[0], starts[0][1]):
            raise Failure(f"text before the first entry of its column: {column[0]['text']!r}")
        for entry in entries[depth]:
            found = re.search(level["id"], " ".join(line["text"] for line in entry["lines"]))
            # The identifier may break across lines, as "(CT-" and "P)".
            if not found or re.sub(r"\s+", "", found[1]) != entry["id"]:
                raise Failure(f"the entry {entry['id']} does not name itself as {level['id']!r}")
    # Fields: the lines level with each deepest entry, until the next.
    for field in spec.get("fields", []):
        for line in lines[field["column"]]:
            owner = None
            for entry in entries[deepest]:
                if after(line, entry["lines"][0]):
                    owner = entry
            if owner is None:
                raise Failure(f"text of {field['column']} before the first entry: {line['text']!r}")
            owner.setdefault("fields", {}).setdefault(field["column"], []).append(line)
    # Nest: each entry under the one its identifier names.
    for depth in range(deepest, 0, -1):
        parents = {entry["id"]: entry for entry in entries[depth - 1]}
        for entry in entries[depth]:
            parent = re.sub(levels[depth]["parent"][0], levels[depth]["parent"][1], entry["id"])
            if parent not in parents:
                raise Failure(f"{entry['id']} is under {parent}, which the table does not have")
            parents[parent]["children"].append(entry)
    return entries[0]


def oscal(entries: list[dict], spec: dict, prefix: str) -> tuple[list[dict], list[dict]]:
    """Groups and controls of the entries: the text up to the identifier is the title, the rest the statement."""
    levels = spec["levels"]
    groups, controls = [], []
    for entry in entries:
        level = levels[entry["level"]]
        text = " ".join(line["text"] for line in entry["lines"] if line["text"])
        found = re.search(level.get("id") or level["start"], text)
        title, rest = text[:found.end()].strip(), text[found.end():]
        rest = re.sub(r"^\s*:\s*", "", rest) if rest.lstrip().startswith(":") and not title.endswith(":") else rest.strip()
        if title.endswith(":"):
            title = title[:-1].rstrip()
        ident = f"{prefix}-{re.sub(r'[^A-Za-z0-9._-]', '-', entry['id'])}"
        item: dict = {"id": ident, "class": level["class"], "title": title,
                      "props": [{"name": "label", "value": entry["id"]}]}
        for line in entry["lines"]:
            for mark in line["marks"]:
                item["props"].append({"name": "marker", "ns": NS, "value": mark})
        parts = []
        if rest.strip():
            parts.append({"id": f"{ident}_smt", "name": "statement", "prose": rest.strip()})
        for field in spec.get("fields", []):
            got = entry.get("fields", {}).get(field["column"], [])
            for line in got:
                for mark in line["marks"]:
                    item["props"].append({"name": "marker", "ns": NS, "value": mark})
            value = " ".join(line["text"] for line in got if line["text"]).strip()
            if not value:
                continue
            if field.get("as") == "prop":
                item["props"].append({"name": field["name"], "ns": NS, "value": value})
                continue
            part: dict = {"id": f"{ident}_{field['name']}", "name": field["name"]}
            if field.get("items"):
                pieces: list[list[str]] = []
                for line in got:
                    if re.match(field["items"], line["text"]) or not pieces:
                        pieces.append([line["text"]])
                    else:
                        pieces[-1].append(line["text"])
                if all(re.match(field["items"], piece[0]) for piece in pieces):
                    part["parts"] = [{"id": f"{ident}_{field['name']}.{n}", "name": "item", "prose": " ".join(piece)}
                                     for n, piece in enumerate(pieces, 1)]
                else:
                    part["prose"] = value
            else:
                part["prose"] = value
            parts.append(part)
        if parts:
            item["parts"] = parts
        inner_groups, inner_controls = oscal(entry["children"], spec, prefix)
        if inner_groups:
            item["groups"] = inner_groups
        if inner_controls:
            item["controls"] = inner_controls
        (groups if level.get("group") else controls).append(item)
    return groups, controls


def said(items: list[dict]) -> list[str]:
    """Every word of the entries: titles, marks, properties of fields, statements and parts."""
    out: list[str] = []

    def part(value: dict) -> None:
        out.extend(words(value.get("prose", "")))
        for each in value.get("parts", []):
            part(each)

    for item in items:
        out.extend(words(item["title"]))
        out.extend(w for prop in item.get("props", []) if prop["name"] != "label" for w in words(prop["value"]))
        for each in item.get("parts", []):
            part(each)
        out.extend(said(item.get("groups", [])))
        out.extend(said(item.get("controls", [])))
    return out


def region(lines: list[str], spec: dict, start: int) -> tuple[int, int]:
    """The lines of the table in the layout text: from its caption to the line before until."""
    caption = words(spec["caption"])
    begin = next((i for i in range(start, len(lines)) if words(lines[i]) == caption), None)
    if begin is None:
        raise Failure(f"no line is the caption {spec['caption']!r}")
    end = next((i for i in range(begin + 1, len(lines)) if re.fullmatch(spec["until"], lines[i].strip())), None)
    if end is None:
        raise Failure(f"no line after {spec['caption']!r} is {spec['until']!r}")
    return begin, end


def table(pages: list[list[list[dict]]], spec: dict, laid_out: list[str], prefix: str) -> tuple[list[dict], list[dict], list[dict]]:
    """The parts of the caption and the header, then the groups or controls of the entries, as one list for the
    clause; it fails unless they hold the words of the laid-out table, as many times each."""
    caption = words(laid_out[0])
    header = spec["header"]
    entries = read(pages, spec, caption, words(" ".join(header)))
    groups, controls = oscal(entries, spec, prefix)
    official = Counter(words("\n".join(laid_out)))
    ours = Counter(caption) + Counter(said(groups + controls))
    for _ in pages:
        ours += Counter(words(" ".join(header)))
    if ours != official:
        lost = official - ours
        added = ours - official
        raise Failure(f"the table {spec['caption']!r} lost {sorted(lost.elements())[:12]} and added {sorted(added.elements())[:12]}")
    head = [{"name": "table-caption", "prose": " ".join(laid_out[0].split())},
            {"name": "table-header", "prose": " | ".join(header)}]
    return head, groups, controls
