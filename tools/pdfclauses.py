"""Standards published only as PDF, with numbered clauses and a table of contents: such as ISO and ETSI standards.

The text is what `pdftotext -layout` gives, at the version source.json names (another version may lay it out
otherwise). The reader drops the lines of the page frame (headers, footers, page numbers) that source.json lists, reads
the table of contents, and then finds each heading it lists, in its order, in the text that follows: so a number at
the start of a line is a heading only where the contents say one comes. Each clause is a group (the first level) or a
control (the levels below); its text is split at blank lines into paragraphs, notes, list items and tables. A table is
kept as the PDF lays it out, as preformatted text; the rest is joined into lines of prose. The words of the text, after
the table of contents, are the words of the catalog, in the same order.
"""

from __future__ import annotations

import re
import subprocess
import uuid
from pathlib import Path

from common import NS, Failure, verify

# Pages in Arabic or Roman numbers, after leader dots, or after a leader that the PDF draws with a glyph pdftotext cannot
# name (U+FFFD), or after a wide space.
LEADER = re.compile(r"\s*[.\ufffd]{2,}\s*(?:\d+|[ivxlc]+)\s*$|\s{2,}(?:\d+|[ivxlc]+)\s*$")
NUMBERED = re.compile(r"^(Annex [A-Z]{1,2}\b|[A-Z]{1,2}\.\d+(?:\.\d+)*|\d+(?:\.\d+)*)\.?\s+(.*)$")  # "1 Scope" or "1. Scope"
BULLET = re.compile(r"^\s*(?:[•\-–—]|[a-z]\)|\d+\)|[ivx]+\))\s+")
NOTE = re.compile(r"^\s*(?:NOTE(?:\s+\d+)?\s*:?|Note \d+ to entry:|EXAMPLE(?:\s+\d+)?\s*:?)\s")
COLUMNS = re.compile(r"\S {3,}\S")
# A heading the contents do not list: its number at the margin, then its title after a wide space, or after one space
# when the title starts with a capital or an opening quotation mark.
INNER = re.compile(r"^((?:[A-Z]{1,2}|\d+)(?:\.\d+)+)(?:\s{2,}|\s(?=[A-Z‘“]))(\S.*)$")
TERM = re.compile(r"^((?:[A-Z]{1,2}\.)?\d+(?:\.\d+)+)$")  # an entry of terms and definitions: its number alone, the term below
WORD = re.compile(r"\w+")
INVISIBLE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u2060\ufeff]")


def words(text: str) -> list[str]:
    return WORD.findall(text)


def layout(pdf: Path, version: str) -> str:
    found = subprocess.run(["pdftotext", "-v"], capture_output=True, text=True).stderr.split("\n")[0]
    if found.strip() != f"pdftotext version {version}":
        raise Failure(f"this text was read with pdftotext {version}, here there is {found.strip()!r}: the layout may differ")
    return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True).stdout.decode("utf-8")


def lines_of(text: str, frame: list[str]) -> list[str]:
    """The lines of every page, without its frame, and without the blank lines at the start and end of a page."""
    patterns = [re.compile(each) for each in frame]
    out: list[str] = []
    for page in text.split("\f"):
        # Control and format characters that some PDFs leave in their text, such as a backspace or U+FEFF, are not text.
        kept = [INVISIBLE.sub("", line).rstrip() for line in page.split("\n") if not any(p.search(line) for p in patterns)]
        while kept and not kept[0].strip():
            kept.pop(0)
        while kept and not kept[-1].strip():
            kept.pop()
        # Left and right pages may have different margins: the margin of a page is its least indent.
        margin = min((len(line) - len(line.lstrip()) for line in kept if line.strip()), default=0)
        out += [line[margin:] for line in kept]
    return out


def contents(lines: list[str], start: str) -> tuple[list[dict], int]:
    """The headings that the table of contents lists, and the index of the first line after it."""
    begin = next((i for i, line in enumerate(lines) if re.fullmatch(start, line.strip())), None)
    if begin is None:
        raise Failure(f"no table of contents: no line is {start!r}")
    entries, pending, index = [], [], begin + 1
    listing = True  # False in a list of figures or tables after the contents: its entries are not headings
    while index < len(lines):
        line = lines[index].strip()
        index += 1
        if not line:
            if len(pending) == 1 and entries and not NUMBERED.match(pending[0]):
                # A title with no page, such as "List of Figures", alone on its line: another list starts.
                pending, listing = [], False
            elif pending:
                raise Failure(f"an entry of the contents with no page: {' '.join(pending)!r}")
            continue
        pending.append(line)
        if LEADER.search(line):
            entry = LEADER.sub("", " ".join(pending)).strip()
            pending = []
            numbered = NUMBERED.match(entry)
            if listing and not re.fullmatch(start, entry):  # the contents may list themselves
                entries.append({"number": numbered[1] if numbered else "", "text": entry})
            following = next((l.strip() for l in lines[index:] if l.strip()), "")
            if not LEADER.search(following) and not any(LEADER.search(l) for l in lines[index:index + 4]):
                break
    if not entries:
        raise Failure("the table of contents lists no heading")
    return entries, index


def depth(number: str) -> int:
    if not number or number.startswith("Annex "):
        return 1
    return number.count(".") + 1


def identifier(prefix: str, entry: dict) -> str:
    if entry["number"].startswith("Annex "):
        return f"{prefix}-annex-{entry['number'][6:].lower()}"
    if entry["number"]:
        return f"{prefix}-{entry['number']}"
    return f"{prefix}-{re.sub(r'[^a-z0-9]+', '-', entry['text'].lower()).strip('-')}"


def numbers(number: str) -> list:
    return [int(part) if part.isdigit() else part for part in number.split(".")]


def follows(new: list, last: list) -> bool:
    """A number comes next after another if it is its first child or the next of one of its ancestors."""
    if new in (last + [0], last + [1]):  # a clause may start with a .0, such as "General"
        return True
    return any(isinstance(last[at], int) and new == last[:at] + [last[at] + 1] for at in range(len(last)))


def heading(lines: list[str], position: int, wanted: list[str]) -> int | None:
    """Where a heading of the contents ends if it starts at this line, which may go on over the next lines; None if it
    does not start here, or if the line only starts like it, such as a reference to the clause ending a sentence."""
    got = words(lines[position])
    if not got or got != wanted[:len(got)] or (len(got) < 2 and len(wanted) > 1):
        return None
    position += 1
    while got != wanted:
        if position >= len(lines):
            return None
        more = words(lines[position])
        if more and got + more != wanted[:len(got) + len(more)]:
            return None
        got += more
        position += 1
    return position


def sections(lines: list[str], entries: list[dict]) -> list[tuple[dict, list[str]]]:
    """Each heading of the contents with the lines of its text, found in order; and the headings the contents do not
    list: a numbered line at the margin, in or beside the clause the contents name last, whose number comes next."""
    out: list[tuple[dict, list[str]]] = []
    index, position = 0, 0
    listed = {entry["number"] for entry in entries}
    clause = last = ""
    while position < len(lines):
        line = lines[position]
        term = TERM.match(line)
        if (out and term and term[1] not in listed and clause and term[1].startswith(clause.rsplit(".", 1)[0] + ".")
                and follows(numbers(term[1]), numbers(last))):
            position += 1
            while position < len(lines) and not lines[position].strip():
                position += 1
            if position >= len(lines):
                raise Failure(f"the entry {term[1]} has no term")
            out.append(({"number": term[1], "text": f"{term[1]} {lines[position].strip()}"}, []))
            last = term[1]
            position += 1
            continue
        inner = INNER.match(line)
        # Below the clause, or beside it: the contents of a standard may leave out a clause by mistake.
        if (out and inner and inner[1] not in listed and clause and inner[1].startswith(clause.rsplit(".", 1)[0] + ".")
                and follows(numbers(inner[1]), numbers(last))):
            column = line.index(inner[2], len(inner[1]))
            title = [inner[2]]
            position += 1
            while position < len(lines) and lines[position].strip() and len(lines[position]) - len(lines[position].lstrip()) == column:
                title.append(lines[position].strip())
                position += 1
            out.append(({"number": inner[1], "text": f"{inner[1]} {' '.join(title)}"}, []))
            last = inner[1]
            continue
        if index < len(entries):
            number = entries[index]["number"]
            # A numbered clause starts at the margin: a row of a table that lists clauses is further in.
            at_margin = not number or number.startswith("Annex ") or not line[:1].isspace()
            end = heading(lines, position, words(entries[index]["text"])) if at_margin else None
            if end is not None:
                position = end
                out.append((entries[index], []))
                # Below an annex, its clauses are numbered with its letter: A.1, A.2.
                clause = last = number[6:] if number.startswith("Annex ") else number
                index += 1
                continue
        if not out:
            if line.strip():
                raise Failure(f"text before the first heading: {line.strip()[:80]!r}")
        else:
            out[-1][1].append(line)
        position += 1
    if index < len(entries):
        raise Failure(f"a heading of the contents is not in the text: {entries[index]['text']!r}")
    return out


def prose(chunk: list[str]) -> str:
    return re.sub(r"\s+", " ", " ".join(line.strip() for line in chunk)).strip()


def columned(line: str) -> bool:
    """A line with columns: wide spaces between its words, not counting the space after a list mark or a note label."""
    return bool(COLUMNS.search(BULLET.sub("", NOTE.sub("", line)).strip()))


def blocks(body: list[str], prefix: str) -> list[dict]:
    """Paragraphs, notes, list items and tables, at the blank lines between them."""
    chunks, current = [], []
    for line in body + [""]:
        if line.strip():
            current.append(line)
        elif current:
            chunks.append(current)
            current = []
    # A note or a list item starts a block of its own, even with no blank line before it; but not in a table, where a
    # cell may start with a list mark: a block with columns is kept whole.
    pieces: list[list[str]] = []
    tables: list[list[str]] = []
    for chunk in chunks:
        if any(columned(line) for line in chunk):
            pieces.append(chunk)
            tables.append(chunk)
            continue
        for line in chunk:
            if not pieces or line is chunk[0] or NOTE.match(line) or (BULLET.match(line) and not BULLET.match(pieces[-1][0])):
                pieces.append([line])
            else:
                pieces[-1].append(line)
    chunks = pieces
    parts: list[dict] = []
    for chunk in chunks:
        if any(chunk is table for table in tables):
            indent = min(len(line) - len(line.lstrip()) for line in chunk)
            parts.append({"name": "table", "prose": "```\n" + "\n".join(line[indent:] for line in chunk) + "\n```"})
        elif NOTE.match(chunk[0]):
            parts.append({"name": "note", "prose": prose(chunk)})
        elif BULLET.match(chunk[0]):
            items: list[list[str]] = []
            for line in chunk:
                if BULLET.match(line) or not items:
                    items.append([line])
                else:
                    items[-1].append(line)
            parts += [{"name": "item", "prose": prose(item)} for item in items]
        else:
            parts.append({"name": "paragraph", "prose": prose(chunk)})
    return [{"id": f"{prefix}.{index}", **part} for index, part in enumerate(parts, 1)]


def tree(found: list[tuple[dict, list[str]]], prefix: str) -> list[dict]:
    groups: list[dict] = []
    stack: list[tuple[int, dict]] = []
    used: set[str] = set()
    for entry, body in found:
        level = depth(entry["number"])
        ident = identifier(prefix, entry)
        if ident in used:
            raise Failure(f"two headings have the identifier {ident}")
        used.add(ident)
        item: dict = {"id": ident, "title": re.sub(r"\s+", " ", entry["text"]).strip()}
        if entry["number"]:
            item["props"] = [{"name": "label", "value": entry["number"]}]
        parts = blocks(body, f"{ident}_{'ovw' if level == 1 else 'smt'}")
        if parts:
            item["parts"] = [{"id": f"{ident}_{'ovw' if level == 1 else 'smt'}", "name": "overview" if level == 1 else "statement", "parts": parts}]
        while stack and stack[-1][0] >= level:
            stack.pop()
        if level == 1:
            groups.append(item)
        elif not stack:
            raise Failure(f"{entry['text']!r} has no clause above it")
        else:
            stack[-1][1].setdefault("controls", []).append(item)
        stack.append((level, item))
    return groups


def said(groups: list[dict]) -> list[str]:
    out: list[str] = []

    def visit(value) -> None:
        if isinstance(value, dict):
            if "title" in value:
                out.extend(words(value["title"]))
            if value.get("name") in ("paragraph", "note", "item", "table"):
                out.extend(words(value["prose"].removeprefix("```\n").removesuffix("\n```")))
            for key in ("parts", "controls"):
                for inner in value.get(key, []):
                    visit(inner)

    for group in groups:
        visit(group)
    return out


def build(name: str, facts: dict, folder: Path) -> dict:
    verify(folder / facts["file"], facts["sha256"][facts["file"]])
    lines = lines_of(layout(folder / facts["file"], facts["pdftotext"]), facts["frame"])
    entries, after = contents(lines, facts["contents"])
    found = sections(lines[after:], entries)
    groups = tree(found, facts["prefix"])
    official = words("\n".join(lines[after:]))
    ours = said(groups)
    if ours != official:
        at = next((i for i, (a, b) in enumerate(zip(ours, official)) if a != b), min(len(ours), len(official)))
        raise Failure(f"lost or added words near {' '.join(official[max(0, at - 8):at + 8])!r}")
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [{"name": "source-sha256", "ns": NS, "value": value, "remarks": file} for file, value in facts["sha256"].items()],
                "links": [{"href": facts["url"], "rel": "canonical"}],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    raise Failure("the PDF is not downloaded by this tool: put the file in the folder and record its SHA-256 in source.json")


def summary(catalog: dict) -> str:
    def count(items: list[dict]) -> int:
        return sum(1 + count(item.get("controls", [])) for item in items)

    groups = catalog["catalog"]["groups"]
    return f"clauses {count(groups)}, top level {len(groups)}, word for word"
