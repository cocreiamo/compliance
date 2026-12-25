"""Standards published only as PDF, with numbered clauses and a table of contents: such as ISO and ETSI standards.

The text is what `pdftotext -layout` gives, at the version source.json names (another version may lay it out
otherwise). The reader drops the lines of the page frame (headers, footers, page numbers) that source.json lists, reads
the table of contents, and then finds each heading it lists, in its order, in the text that follows: so a number at
the start of a line is a heading only where the contents say one comes. Each clause is a group (the first level) or a
control (the levels below); its text is split at blank lines into paragraphs, notes, list items and tables. A table is
kept as the PDF lays it out, as preformatted text; the rest is joined into lines of prose. The words of the text, after
the table of contents, are the words of the catalog, in the same order.

Some PDFs place the letters of a word one by one, and pdftotext reads "T he adop tion o f": for them source.json gives
"joins", a fraction of the height of a line, and two words closer than that are joined again (see joined()). Only
spaces go, and the pieces of a row that pdftotext breaks over two lines are put back on one: no letter is lost or added.

A PDF with no table of contents names its headings in source.json instead: `start`, the first line of the text;
`headings`, the headings that are not numbered, in their order, each with its level; and `clauses`, patterns of the
numbered headings, each with its level, whose number starts a line and whose text, if the pattern does not take it as
the title, is the first line of the clause. Another option, `"lists": "nested"`, reads lists whose items are marked also
as `1.` or `a.`, and whose kinds of mark nest one list in another: a kind not seen yet in the list opens a list inside
the item above, one already seen goes back to its own level. With it, `footnote` may give the pattern of the line that
starts a footnote, kept as a part of its own where the page puts it, which does not end a list.

Two more things source.json may give. "tables": the titles of tables whose rows are clauses, each with its number at
the margin, its title in the next column and its text in the last; pdftotext lays the columns of a row side by side,
line by line, so the row is read column by column: its title, then its text. A row numbered without the letter of its
annex, such as 5.1 in Annex A, is the clause A.5.1, with 5.1 as its label. "subheads": the lines that stand alone as
the heading of a part of a clause's text, such as "Control"; each makes a paragraph of its own.

For white papers: "contents" may be the first entry of contents that have no title; "contents-end", the line where
they stop, such as "List of Tables"; "body", the first line of the text, so that what lies between, such as lists of
figures or acknowledgments, is left out as front matter. "entry-tables": tables whose rows are the entries of a
framework, such as its functions, categories and subcategories, read by pdftable.py into groups and controls.

For documents laid out in chapters: "chapters", the word that opens a chapter, such as "Capitolo": the entry of the
contents "Capitolo 1 Introduzione" is clause 1, at the first level, and its heading may stand anywhere on its line; an
entry that is only "Capitolo 3" takes its title from the next entry. "lettered": entries marked with a letter, as "a)",
below a numbered one, are its clauses: 3.2.2.1.a, labelled "a)". "indent": how far in from the margin a numbered heading
may stand. "annexes": annexes published as PDFs of their own, each a group after the clauses (see annex()). "urls":
where each file is published, for fetch. "references": other documents to link, such as the act that adopted the text.

Where the contents and the text differ: "contents-case": "ignore", for contents that write some words of a heading in
another case than the text: the heading is found whatever the case, and its title is as the text has it; "retitled",
for contents that give a heading in other words: for each such entry of the contents, the heading as the text has it.
For the structure: "groups", the numbers of clauses below the first level that are groups too, inside the group above
them; "props", rules that give a property to clauses, each with the "name" of the property, a regular expression
"clauses" for the numbers of the clauses it applies to, a "pattern" found in the title or else in the clause's own
text, and the "value", made from what the pattern found, such as "ID-\\1" or "\\g<1>".

For guides whose contents have no numbers: "contents-levels": "indent", the level of each entry is how far in the
contents set it (see levelled()). "code", with nested lists: the clauses whose number or title its "clauses" finds keep
the lines indented at least its "indent" as blocks of code, as the PDF lays them out (see coded()); "margin": "frame",
the margin of a page counts the lines of its frame, so that a page of code keeps its indent. Bullets that a symbol
font draws, which pdftotext gives as characters of the Private Use Area, mark list items as the others do. "front":
the headings before the first entry of the contents that the contents do not list, such as a foreword. "links": rules
that link clauses to others, such as the clauses of the text that an amendment changes (see tree()).
"""

from __future__ import annotations

import html
import re
import subprocess
import uuid
from pathlib import Path

import urllib.request

import pdftable
from common import NS, Failure, sha256, verify

READS = ("pdf-clauses",)

# Pages in Arabic or Roman numbers, after leader dots, or after a leader that the PDF draws with a glyph pdftotext cannot
# name (U+FFFD), or after a wide space, or after a single dot and a space, where a long title leaves room for
# no more.
LEADER = re.compile(r"\s*[.\ufffd]{2,}\s*(?:\d+|[ivxlc]+)\s*$|\s{2,}(?:\d+|[ivxlc]+)\s*$|\s?\.\s+(?:\d+|[ivxlc]+)\s*$")
# "1 Scope", "1. Scope", "Annex A Title" or "Annex A: Title"
NUMBERED = re.compile(r"^((?:Annex|Appendix) [A-Z]{1,2}\b|[A-Z]{1,2}\.\d+(?:\.\d+)*|\d+(?:\.\d+)*)[.:]?\s+(.*)$")
# The marks of list items. A bullet that a symbol font draws (Symbol, Wingdings) is a character of the Private Use Area
# for pdftotext, from U+F000 to U+F0FF.
GLYPHS = "•●○▪◦\\-–—\uf000-\uf0ff"
BULLET = re.compile(rf"^\s*(?:[{GLYPHS}]|[a-z]\)|\d+\)|[ivx]+\))\s+")
LEAD = re.compile(r"^\s*\.?\d+\s+")  # the number of a paragraph, such as .12, and the space after it
NUMBERED_PARAGRAPH = re.compile(r"^\s*\.\d+\s")  # a paragraph that starts with its number, as .12, starts a block
MARKED = re.compile(rf"^\s*(?:([{GLYPHS}])|([a-z])([.)])|(\d+)([.)])|([ivx]+)([.)])|([IVX]+)([.)]))\s+")  # the marks of nested lists
NOTE = re.compile(r"^\s*(?:NOTE(?:\s+\d+)?\s*:?|Note \d+ to entry:|EXAMPLE(?:\s+\d+)?\s*:?)\s")
COLUMNS = re.compile(r"\S {3,}\S")
# A heading the contents do not list: its number at the margin, perhaps with a dot after it, then its title after a wide
# space, or after one space when the title starts with a capital or an opening quotation mark.
INNER = re.compile(r"^((?:[A-Z]{1,2}|\d+)(?:\.\d+)+)\.?(?:\s{2,}|\s(?=[A-Z‘“]))(\S.*)$")
ROW = re.compile(r"^((?:[A-Z]{1,2}\.)?\d+(?:\.\d+)*)\s{2,}(\S.*)$")  # a row of a table of clauses, at the margin
ANNEX = re.compile(r"(Annex|Appendix) ([A-Z]{1,2})")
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


BOX_LINE = re.compile(r'<line xMin="[-\d.]+" yMin="([-\d.]+)" xMax="[-\d.]+" yMax="([-\d.]+)">(.*?)</line>', re.S)
BOX_WORD = re.compile(r'<word xMin="([-\d.]+)" yMin="[-\d.]+" xMax="([-\d.]+)" yMax="[-\d.]+">(.*?)</word>')
SPACE = re.compile(r"\s+")


def rows(page: str, ratio: float) -> dict[str, list[set[int]]]:
    """The rows of a page of `pdftotext -bbox-layout`, by their letters without spaces; for each, the places, counted
    in letters, where two words are closer than `ratio` times the height of their line: there they are one word."""
    found = []
    for top, bottom, body in BOX_LINE.findall(page):
        boxes = [(float(left), float(right), html.unescape(text)) for left, right, text in BOX_WORD.findall(body)]
        if boxes:
            found.append((float(top), float(bottom), boxes))
    found.sort(key=lambda line: line[0] + line[1])
    merged: list[list] = []  # the lines whose middle is in a row are on that row: pdftotext may split a row
    for top, bottom, boxes in found:
        height = bottom - top
        if merged and merged[-1][0] <= (top + bottom) / 2 <= merged[-1][1]:
            merged[-1][0], merged[-1][1] = min(merged[-1][0], top), max(merged[-1][1], bottom)
            merged[-1][2] += [(box, height) for box in boxes]
        else:
            merged.append([top, bottom, [(box, height) for box in boxes]])
    out: dict[str, list[set[int]]] = {}
    for _, _, boxes in merged:
        boxes.sort(key=lambda each: each[0][0])
        letters, joins = "", set()
        for at, ((left, right, text), height) in enumerate(boxes):
            if at and left - boxes[at - 1][0][1] < ratio * max(height, boxes[at - 1][1]):
                joins.add(len(letters))
            letters += SPACE.sub("", text)
        out.setdefault(letters, []).append(joins)
    return out


def joined(text: str, boxes: str, ratio: float) -> str:
    """The text of `pdftotext -layout`, with the words that the PDF spaces out letter by letter joined again.

    Some PDFs place each glyph, or a few, on its own, and pdftotext then sees a word in each: "T he adop tion o f". The
    words of `pdftotext -bbox-layout` give the gaps: where two of them are closer than `ratio` times the height of the
    line, the space between them in the text goes. A line of the text is matched to a row of the page by its letters;
    a row that the text breaks over two lines (a piece a little higher than the rest may do it) is put on one line
    again, in the order of the row. Only spaces are taken away, and such rows put together: no letter is lost or
    added."""
    pages = re.findall(r"<page .*?</page>", boxes, re.S)
    out = []
    for number, page in enumerate(text.split("\f")):
        found = rows(pages[number], ratio) if number < len(pages) else {}
        lines = page.split("\n")
        kept: list[str] = []
        at = 0
        while at < len(lines):
            line, key = lines[at], SPACE.sub("", lines[at])
            parts = [line]
            if key and not found.get(key):
                # A row broken over two lines: the rest is the next line that is not blank, after it or, where a
                # piece a little higher came first, before it.
                after = next((i for i in range(at + 1, min(at + 4, len(lines))) if lines[i].strip()), None)
                if after is not None:
                    rest = SPACE.sub("", lines[after])
                    for whole, pieces in ((key + rest, [line.rstrip(), lines[after].strip()]),
                                          (rest + key, [lines[after].rstrip(), line.strip()])):
                        if found.get(whole):
                            parts, key = pieces, whole
                            kept += [""] * (after - at - 1)
                            at = after
                            break
            if key and found.get(key):
                joins = found[key].pop(0)
                pieces, count = [], 0
                for piece in re.split(r"(\s+)", " ".join(parts) if len(parts) > 1 else line):
                    if piece and piece.isspace():
                        if count in joins and pieces:
                            continue
                    else:
                        count += len(piece)
                    pieces.append(piece)
                line = "".join(pieces)
            kept.append(line)
            at += 1
        out.append("\n".join(kept))
    result = "\f".join(out)
    if sorted(SPACE.sub("", result)) != sorted(SPACE.sub("", text)):
        raise Failure("joining the letters of words changed the text")
    return result


def boxes(pdf: Path) -> str:
    return subprocess.run(["pdftotext", "-bbox-layout", str(pdf), "-"], check=True, capture_output=True).stdout.decode("utf-8")


def lines_of(text: str, frame: list[str], pages: bool = False, framed: bool = False) -> list[str]:
    """The lines of every page, without its frame, and without the blank lines at the start and end of a page; with
    pages, a line that is only a form feed after each page, where a footnote ends. With framed, the margin of a page is
    the least indent of all its lines, the frame's too: a page whose text is all indented, such as a page of code, keeps
    its indent."""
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
        measured = [INVISIBLE.sub("", line) for line in page.split("\n")] if framed else kept
        margin = min((len(line) - len(line.lstrip()) for line in measured if line.strip()), default=0)
        out += [line[margin:] for line in kept] + (["\f"] if pages else [])
    return out


def contents(lines: list[str], start: str, end: str | None = None) -> tuple[list[dict], int]:
    """The headings that the table of contents lists, and the index of the first line after it.

    start is the line that opens the contents: their title, or, when they have none, their first entry. end, if given, is
    a line that closes them, such as the title of a list of tables that follows them."""
    begin = next((i for i, line in enumerate(lines) if re.fullmatch(start, line.strip())), None)
    if begin is None:
        raise Failure(f"no table of contents: no line is {start!r}")
    untitled = bool(LEADER.search(lines[begin]))
    entries, pending, index = [], [], begin if untitled else begin + 1
    listing = True  # False in a list of figures or tables after the contents: its entries are not headings
    while index < len(lines):
        line = lines[index].strip()
        if end and re.fullmatch(end, line):
            if pending:
                raise Failure(f"an entry of the contents with no page: {' '.join(pending)!r}")
            break
        index += 1
        if not line:
            if len(pending) == 1 and entries and not NUMBERED.match(pending[0]):
                # A title with no page, such as "List of Figures", alone on its line: another list starts.
                pending, listing = [], False
            elif pending:
                raise Failure(f"an entry of the contents with no page: {' '.join(pending)!r}")
            continue
        if not pending:
            at = indent(lines[index - 1])
        pending.append(line)
        if LEADER.search(line):
            entry = LEADER.sub("", " ".join(pending)).strip()
            pending = []
            numbered = NUMBERED.match(entry)
            if listing and (untitled or not re.fullmatch(start, entry)):  # the contents may list themselves
                entries.append({"number": numbered[1] if numbered else "", "text": entry, "indent": at})
            following = next((l.strip() for l in lines[index:] if l.strip()), "")
            if not LEADER.search(following) and not any(LEADER.search(l) for l in lines[index:index + 4]):
                break
    if not entries:
        raise Failure("the table of contents lists no heading")
    return entries, index


LETTERED = re.compile(r"([a-z])\)\s")


def chaptered(entries: list[dict], word: str) -> list[dict]:
    """Entries of contents that open each chapter with a word and its number, "Capitolo 1 Introduzione": the chapter is
    clause 1, at the first level. An entry that is only the word and the number, "Capitolo 3", takes its title from the
    entry after it, which has no number: the contents put the title on a line of its own."""
    opening = re.compile(rf"{re.escape(word)}\s+(\d+)\b")
    out: list[dict] = []
    for entry in entries:
        match = opening.match(entry["text"])
        if match:
            out.append({**entry, "number": match[1], "chapter": True})
        elif out and out[-1].get("chapter") and opening.fullmatch(out[-1]["text"]) and not entry["number"]:
            out[-1] = {**out[-1], "text": f"{out[-1]['text']} {entry['text']}"}
        else:
            out.append(entry)
    return out


def lettered(entries: list[dict]) -> list[dict]:
    """Entries marked with a letter, "a) Analisi", below a numbered one, 3.2.2.1: its clauses, 3.2.2.1.a, labelled "a)"."""
    out: list[dict] = []
    above = ""
    for entry in entries:
        match = LETTERED.match(entry["text"])
        if match and above and not entry["number"]:
            out.append({**entry, "number": f"{above}.{match[1]}", "label": f"{match[1]})"})
            continue
        out.append(entry)
        if entry["number"]:
            above = entry["number"]
    return out


def levelled(entries: list[dict]) -> list[dict]:
    """Entries of contents with no numbers, whose level is how far in they stand: those at the least indent are the
    first level, those further in the second, and so on."""
    places = sorted({entry["indent"] for entry in entries})
    return [{**entry, "level": places.index(entry["indent"]) + 1} for entry in entries]


def fronted(entries: list[dict], front: list[str]) -> list[dict]:
    """The headings that come before the first entry of the contents, which the contents do not list, such as a
    foreword: each a clause of the first level, with no number."""
    return [{"number": "", "text": text, "level": 1} for text in front] + entries


def named(lines: list[str], start: str, headings: list[dict]) -> tuple[list[dict], int]:
    """The headings that source.json names, for a PDF with no table of contents, and the index of the first line."""
    begin = next((i for i, line in enumerate(lines) if re.fullmatch(start, line.strip())), None)
    if begin is None:
        raise Failure(f"no line is {start!r}, the start of the text")
    return [{"number": "", "text": each["text"], "level": each.get("level", 1)} for each in headings], begin


def numbered(lines: list[str], position: int, rules: list[dict]) -> tuple[dict, list[str], int] | None:
    """A heading that a pattern of source.json finds at the start of a line: the heading, the first line of its text,
    and the position after it. A title the pattern takes may go on over the next lines, at its own column."""
    line = lines[position]
    stripped = line.lstrip()
    indent = len(line) - len(stripped)
    for rule in rules:
        match = re.match(rule["pattern"], stripped)
        if not match:
            continue
        number = match["number"]
        entry = {"number": number, "text": number, "level": rule["level"]}
        position += 1
        if "title" in match.groupdict() and match["title"]:
            column = indent + match.start("title")
            title = [match["title"].strip()]
            while position < len(lines) and lines[position].strip() and len(lines[position]) - len(lines[position].lstrip()) == column:
                title.append(lines[position].strip())
                position += 1
            entry["text"] = f"{number} {' '.join(title)}"
            return entry, [], position
        rest = stripped[match.end():]
        return entry, [" " * (indent + match.end()) + rest] if rest.strip() else [], position
    return None


def depth(number: str) -> int:
    if not number or ANNEX.match(number):
        return 1
    return number.count(".") + 1


def indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def row(lines: list[str], position: int, annex: str, entry: dict | None) -> tuple[dict, list[str], list[str], int]:
    """A row of a table of clauses that starts at the position: its heading, its text, its lines read column by column,
    and the position after it. The row goes on while its lines are indented as far as its title, up to the next
    heading of the contents."""
    first = ROW.match(lines[position])
    column = first.start(2)
    end = position + 1
    while end < len(lines) and (not lines[end].strip() or indent(lines[end]) >= column):
        if entry and heading(lines, end, words(entry["text"])) is not None:
            break
        end += 1
    while not lines[end - 1].strip():
        end -= 1
    span = lines[position:end]
    # The text starts at the least indent of a line below the title, or after a wide gap beside the title.
    edges = [indent(line) for line in span[1:] if line.strip() and indent(line) > column]
    edges += [column + gap.end() for line in span for gap in re.finditer(r"\s{2,}(?=\S)", line[column:]) if gap.start() > 0]
    split = min(edges, default=len(span[0]))
    left, right = [], []
    for line in span:
        cut = split
        if line[cut - 1:cut].strip() and line[cut:cut + 1].strip():
            # A line may cross the column a little: the text starts at the word that starts nearest the column.
            places = [at.start() for at in re.finditer(r"(?<= )\S", line) if at.start() > column]
            if not places:
                raise Failure(f"the row {first[1]} has a word across its columns: {line.strip()[:80]!r}")
            cut = min(places, key=lambda at: abs(at - split))
        left.append(line[:cut].rstrip())
        if line[cut:].strip():  # the text of a row goes on over the lines of the title and over a page
            right.append(line[cut:])
    number = first[1] if not annex or first[1].startswith(annex + ".") else f"{annex}.{first[1]}"
    title = {"number": number, "label": first[1], "text": prose([line for line in left if line.strip()])}
    return title, right, [line for line in left if line.strip()] + right, end


def identifier(prefix: str, entry: dict) -> str:
    if annex := ANNEX.match(entry["number"]):
        return f"{prefix}-{annex[1].lower()}-{annex[2].lower()}"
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


def starts(got: list[str], wanted: list[str], letters: bool = False, case: bool = False) -> bool:
    """Whether the words got are the first of the words wanted; with `letters`, whether their letters are; with `case`,
    whatever their case."""
    if case:
        got, wanted = [each.casefold() for each in got], [each.casefold() for each in wanted]
    if letters:
        return "".join(wanted).startswith("".join(got))
    return got == wanted[:len(got)]


def heading(lines: list[str], position: int, wanted: list[str], letters: bool = False, case: bool = False) -> int | None:
    """Where a heading of the contents ends if it starts at this line, which may go on over the next lines; None if it
    does not start here, or if the line only starts like it, such as a reference to the clause ending a sentence. With
    `letters`, for a PDF whose spaces are not sure, a heading is found by its letters, whatever the spaces in between.
    With `case`, for contents that write some words of a heading in another case, a heading is found whatever the case."""
    got = words(lines[position])
    if not got or not starts(got, wanted, letters, case) or (len(got) < 2 and len(wanted) > 1):
        return None
    position += 1
    while not (starts(got, wanted, letters, case) and starts(wanted, got, letters, case)):
        if position >= len(lines):
            return None
        more = words(lines[position])
        if more and not starts(got + more, wanted, letters, case):
            return None
        got += more
        position += 1
    return position


def sections(lines: list[str], entries: list[dict], letters: bool = False, clauses: list[dict] | None = None,
             tables: list[str] = (), moved: dict | None = None, margin: int = 0,
             case: bool = False) -> list[tuple[dict, list[str]]]:
    """Each heading of the contents with the lines of its text, found in order; and the headings the contents do not
    list: a numbered line at the margin, in or beside the clause or annex the contents name last, whose number comes
    next. With `letters`, a heading is found by its letters (see heading()). And the numbered headings that the
    patterns of `clauses` find, each number once; and the rows of the tables of clauses that `tables` names, where
    `moved` gets, for the first line of each row, the position after it and its lines read column by column. A numbered
    heading may stand up to `margin` spaces in from the margin; the heading of a chapter anywhere on its line. With
    `case`, a heading of the contents is found whatever its case, and its title is the heading as the text writes it."""
    out: list[tuple[dict, list[str]]] = []
    index, position = 0, 0
    listed = {entry["number"] for entry in entries}
    clause = last = annex = ""
    seen: set[str] = set()
    table = False
    titles = [re.compile(each) for each in tables]
    while position < len(lines):
        line = lines[position]
        if any(t.search(line) for t in titles):
            table = True
        entry = entries[index] if index < len(entries) else None
        if table and out and ROW.match(line) and not (entry and heading(lines, position, words(entry["text"])) is not None):
            title, text, read, end = row(lines, position, annex, entry)
            out.append((title, text))
            if moved is not None:
                moved[position] = (end, read)
            position = end
            continue
        found = numbered(lines, position, clauses) if clauses and line.strip() else None
        if found and found[0]["number"] not in seen:
            seen.add(found[0]["number"])
            out.append((found[0], found[1]))
            position = found[2]
            continue
        # Where spaces are not sure, the number of an entry may have some: "3 .1.1".
        term = TERM.match(SPACE.sub("", line) if letters and re.fullmatch(r"[\d. ]+", line.strip()) else line)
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
        # In the chapter of the clause the contents name last, when its number comes next: the contents of a standard
        # may leave out a clause by mistake, or list only some levels.
        if (out and inner and inner[1] not in listed and clause and inner[1].split(".")[0] == clause.split(".")[0]
                and follows(numbers(inner[1]), numbers(last))):
            column = line.index(inner[2], len(inner[1]))
            title = [inner[2]]
            position += 1
            while position < len(lines) and lines[position].strip() and len(lines[position]) - len(lines[position].lstrip()) == column:
                title.append(lines[position].strip())
                position += 1
            out.append(({"number": inner[1], "text": f"{line[:column].strip()} {' '.join(title)}"}, []))
            last = inner[1]
            continue
        if index < len(entries):
            number = entries[index]["number"]
            # A numbered clause starts at the margin: a row of a table that lists clauses is further in.
            at_margin = not number or bool(ANNEX.match(number)) or entries[index].get("chapter") or indent(line) <= margin
            end = heading(lines, position, words(entries[index]["text"]), letters, case) if at_margin else None
            if end is not None:
                found_at, position = position, end
                out.append(({**entries[index], "text": prose(lines[found_at:end])} if case else entries[index], []))
                # Below an annex or appendix, its clauses are numbered with its letter: A.1, A.2; and so are the rows of
                # its tables.
                lettered = ANNEX.match(number)
                annex = lettered[2] if lettered else annex if "." in number and number[0].isalpha() else ""
                clause = last = annex if lettered else number
                table = False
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


def kind(line: str) -> str:
    """The kind of mark of a list item: the glyph, or a, 1 or i with the stop after it."""
    match = MARKED.match(line)
    if match[1]:
        return match[1]
    if match[2]:
        return "a" + match[3]
    if match[4]:
        return "1" + match[5]
    if match[6]:
        return "i" + match[7]
    return "I" + match[9]


class Line(str):
    """A line of text that knows the number of its page."""

    page = 0


def roman(token: str) -> int:
    """The value of a Roman number in lower case, such as iv."""
    values = {"i": 1, "v": 5, "x": 10}
    total = 0
    for index, letter in enumerate(token):
        value = values[letter]
        total += -value if index + 1 < len(token) and values[token[index + 1]] > value else value
    return total


def laid_out(chunk: list[str]) -> bool:
    """A block with columns, not counting the space after a list mark or after the number of a paragraph."""
    return any(COLUMNS.search(MARKED.sub("", LEAD.sub("", line)).strip()) for line in chunk)


def coded(chunks: list[list[str]], least: int) -> tuple[list[list[str]], list[list[str]]]:
    """The blocks of text split where code starts and ends, and the blocks of code. A line indented at least `least`
    starts code, unless it is a list item or goes on with one (it stands further in than the item's mark); the code
    goes on while the lines are indented that far, list marks or not, and over blank lines. A block whose text has
    columns is a table, and is kept whole."""
    out: list[list[str]] = []
    code: list[list[str]] = []
    inside = False  # whether the line before was code
    for chunk in chunks:
        runs: list[tuple[bool, list[str]]] = []
        item = None  # the indent of the mark of the list item that the lines go on with
        for line in chunk:
            at = indent(line)
            if inside and at >= least:
                pass
            elif MARKED.match(line):
                item, inside = at, False
            elif item is not None and at > item:
                inside = False
            else:
                item, inside = None, at >= least
            if runs and runs[-1][0] == inside:
                runs[-1][1].append(line)
            else:
                runs.append((inside, [line]))
        if any(laid_out(lines) for is_code, lines in runs if not is_code):
            out.append(chunk)
            inside = False
            continue
        for is_code, lines in runs:
            out.append(lines)
            if is_code:
                code.append(lines)
    return out, code


def nested(body: list[str], footnote: str | None, code: int | None = None) -> list[dict]:
    """Paragraphs, footnotes, tables and list items, at the blank lines between them; an item may hold a list. With
    `code`, the lines indented that far are blocks of code (see coded()), kept as the PDF lays them out; blocks of code
    with only blank lines between them are one block."""
    # Each line with the number of its page: the indents of two pages cannot be compared, as a page may be laid out
    # further in than the one before it.
    chunks, current, page = [], [], 0
    for line in body + [""]:
        if line == "\f":
            # A page ends: so does a footnote at its foot; any other text may go on.
            if current and footnote and any(re.match(footnote, each.strip()) for each in current):
                chunks.append(current)
                current = []
            page += 1
            continue
        if line.strip():
            line = Line(line)
            line.page = page
            current.append(line)
        elif current:
            chunks.append(current)
            current = []
    codes: list[list[str]] = []
    if code is not None:
        chunks, codes = coded(chunks, code)

    def same_page(one: str, other: str) -> bool:
        return getattr(one, "page", 0) == getattr(other, "page", 0)
    # A list item, a footnote or a numbered paragraph starts a block of its own, even with no blank line before it, as
    # where a page ends; but not in a table.
    # A letter is the mark of an item only if it starts a list, a or i, or comes after the letter of an item before it:
    # "n. 445" at the start of a line is text. A line less indented than the item it follows starts a paragraph.
    pieces: list[list[str]] = []
    letters: set[str] = set()
    romans: set[int] = set()

    def item(line: str) -> bool:
        match = MARKED.match(line)
        if not match:
            return False
        if match[6]:
            romans.add(roman(match[6]))
        if match[2]:
            # v. after iv. is a Roman number.
            if match[2] in "vx" and roman(match[2]) - 1 in romans:
                romans.add(roman(match[2]))
                return True
            if match[2] not in "ai" and chr(ord(match[2]) - 1) not in letters:
                return False
            letters.add(match[2])
            if match[2] == "i":
                romans.add(1)
        return True

    for chunk in chunks:
        if laid_out(chunk) or any(chunk is each for each in codes):
            pieces.append(chunk)
            continue
        for line in chunk:
            marked = item(line)
            if (line is chunk[0] or marked or NUMBERED_PARAGRAPH.match(line) or (footnote and re.match(footnote, line.strip()))
                    or (MARKED.match(pieces[-1][0]) and indent(line) < indent(pieces[-1][0]) and same_page(line, pieces[-1][0]))):
                pieces.append([line])
            else:
                pieces[-1].append(line)
    chunks = pieces
    parts: list[dict] = []
    stack: list[tuple[str, dict, str, str]] = []  # the open lists: the kind of mark of each, its last item, its last mark and its line
    program: list[str] = []  # the lines of the block of code that the last part holds
    for chunk in chunks:
        if any(chunk is each for each in codes):
            if program and parts and parts[-1]["name"] == "code":
                program += [""] + chunk
            else:
                program = list(chunk)
                parts.append({"name": "code"})
            least = min(indent(line) for line in program if line.strip())
            parts[-1]["prose"] = "```\n" + "\n".join(line[least:] for line in program) + "\n```"
            stack = []
            continue
        program = []
        if footnote and re.match(footnote, chunk[0].strip()):
            parts.append({"name": "footnote", "prose": prose(chunk)})  # a footnote does not end a list
            continue
        if laid_out(chunk):
            least = min(len(line) - len(line.lstrip()) for line in chunk)
            parts.append({"name": "table", "prose": "```\n" + "\n".join(line[least:] for line in chunk) + "\n```"})
            stack = []
            continue
        if not MARKED.match(chunk[0]):
            parts.append({"name": "note" if NOTE.match(chunk[0]) else "paragraph", "prose": prose(chunk)})
            stack = []
            continue
        for each in [chunk]:  # each item is a block of its own
            mark = kind(each[0])
            token = each[0].strip().split()[0][:-1]
            # i. is a Roman number, but after h. in a list of letters; v. and x. are Roman numbers after iv. and ix.
            if mark[0] == "a" and token == "i" and not any(k == mark and last == "h" for k, _, last, _ in stack):
                mark = "i" + mark[1]
            if mark[0] == "a" and token in ("v", "x") and any(
                    k == "i" + mark[1] and roman(last) + 1 == roman(token) for k, _, last, _ in stack):
                mark = "i" + mark[1]
            item = {"name": "item", "prose": prose(each)}
            # An item less indented than an open one on the same page is not inside it.
            while stack and indent(stack[-1][3]) > indent(each[0]) and same_page(stack[-1][3], each[0]):
                stack.pop()
            kinds = [k for k, _, _, _ in stack]
            if mark in kinds:
                del stack[kinds.index(mark):]
            if stack:
                stack[-1][1].setdefault("parts", []).append(item)
            else:
                parts.append(item)
            stack.append((mark, item, token, each[0]))
    return parts


def numbered_parts(parts: list[dict], prefix: str) -> list[dict]:
    out = []
    for index, part in enumerate(parts, 1):
        ident = f"{prefix}.{index}"
        inner = numbered_parts(part.pop("parts", []), ident)
        out.append({"id": ident, **part, **({"parts": inner} if inner else {})})
    return out


def blocks(body: list[str], prefix: str, lists: str = "", footnote: str | None = None, subheads: list[str] = (),
           code: int | None = None) -> list[dict]:
    """Paragraphs, notes, list items and tables, at the blank lines between them, and at the subheads; with nested lists,
    blocks of code too."""
    if lists == "nested":
        return numbered_parts(nested(body, footnote, code), prefix)
    if code is not None:
        raise Failure("blocks of code are read only with nested lists")
    chunks, current = [], []
    for line in body + [""]:
        if line.strip() in subheads:  # a paragraph of its own: a blank line before and after
            if current:
                chunks.append(current)
            chunks.append([line])
            current = []
        elif line.strip():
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


def tree(found: list[tuple[dict, list[str]]], prefix: str, lists: str = "", footnote: str | None = None,
         subheads: list[str] = (), grouped: list[str] = (), props: list[dict] = (), code: dict | None = None,
         links: list[dict] = ()) -> list[dict]:
    """The clauses as groups and controls: a clause of the first level is a group, and so is each clause that `grouped`
    names, inside the group above it; the others are controls. Each rule of `props` gives a property to the clauses whose
    number matches its "clauses": its "name", and its "value" made from the first match of its "pattern" in the title,
    or else in the clause's own text. With `code`, the clauses whose number or title its "clauses" finds keep the lines
    indented at least its "indent" as blocks of code (see coded()). Each rule of `links` gives a link to the clauses
    whose number its "clauses" matches: its "href", made from what "clauses" found, such as "other.json#std-\\g<0>", its
    "rel" and, if given, its "text", made in the same way."""
    groups: list[dict] = []
    rules = [(rule, re.compile(rule["pattern"]), re.compile(rule.get("clauses", ""))) for rule in props]
    stack: list[tuple[int, dict]] = []
    used: set[str] = set()
    for entry, body in found:
        level = entry.get("level") or depth(entry["number"])
        ident = identifier(prefix, entry)
        if ident in used:
            raise Failure(f"two headings have the identifier {ident}")
        used.add(ident)
        item: dict = {"id": ident, "title": re.sub(r"\s+", " ", entry["text"]).strip()}
        if entry["number"]:
            item["props"] = [{"name": "label", "value": entry.get("label", entry["number"])}]
        for rule, pattern, clauses in rules:
            if entry["number"] and clauses.search(entry["number"]):
                if match := pattern.search(item["title"]) or pattern.search(prose(body)):
                    item.setdefault("props", []).append({"name": rule["name"], "ns": NS, "value": match.expand(rule["value"])})
        for rule in links:
            if entry["number"] and (found := re.search(rule["clauses"], entry["number"])):
                link = {"href": found.expand(rule["href"]), "rel": rule["rel"]}
                item.setdefault("links", []).append({**link, **({"text": found.expand(rule["text"])} if "text" in rule else {})})
        group = level == 1 or entry["number"] in grouped
        coding = code["indent"] if code and re.search(code["clauses"], entry["number"] or entry["text"]) else None
        parts = blocks(body, f"{ident}_{'ovw' if group else 'smt'}", lists, footnote, subheads, coding)
        if parts:
            item["parts"] = [{"id": f"{ident}_{'ovw' if group else 'smt'}", "name": "overview" if group else "statement", "parts": parts}]
        while stack and stack[-1][0] >= level:
            stack.pop()
        if level == 1:
            groups.append(item)
        elif not stack:
            raise Failure(f"{entry['text']!r} has no clause above it")
        elif group:
            if stack[-1][0] != 1 and stack[-1][1].get("props", [{}])[0].get("value") not in grouped:
                raise Failure(f"{entry['text']!r} is a group, but the clause above it is not")
            stack[-1][1].setdefault("groups", []).append(item)
        else:
            stack[-1][1].setdefault("controls", []).append(item)
        stack.append((level, item))
    return groups


def every(items: list[dict]) -> list[dict]:
    out = []
    for item in items:
        out.append(item)
        out += every(item.get("groups", []) + item.get("controls", []))
    return out


def said(groups: list[dict]) -> list[str]:
    out: list[str] = []

    def visit(value) -> None:
        if isinstance(value, dict):
            if "title" in value:
                out.extend(words(value["title"]))
            if value.get("name") in ("paragraph", "note", "item", "table", "footnote", "code"):
                out.extend(words(value["prose"].removeprefix("```\n").removesuffix("\n```")))
            for key in ("parts", "groups", "controls"):
                for inner in value.get(key, []):
                    visit(inner)

    for group in groups:
        visit(group)
    return out


def reading(lines: list[str], moved: dict) -> list[str]:
    """The lines in the order they are read: the rows of a table of clauses column by column. Each line of a row is cut
    in two between its columns, so no word is lost or added."""
    out, position = [], 0
    while position < len(lines):
        if position in moved:
            end, read = moved[position]
            if sorted(words("\n".join(read))) != sorted(words("\n".join(lines[position:end]))):
                raise Failure(f"a row is not read whole: {lines[position].strip()[:80]!r}")
            out += read
            position = end
        else:
            out.append(lines[position])
            position += 1
    return out


def start_of_body(lines: list[str], after: int, body: str | None) -> int:
    """Where the text starts: right after the contents, or, if source.json names its first line as body, at that line,
    so that what lies between, such as lists of tables and figures or acknowledgments, is left out as front matter."""
    if not body:
        return after
    start = next((i for i in range(after, len(lines)) if re.fullmatch(body, lines[i].strip())), None)
    if start is None:
        raise Failure(f"no line after the contents is {body!r}")
    return start


def build(name: str, facts: dict, folder: Path) -> dict:
    verify(folder / facts["file"], facts["sha256"][facts["file"]])
    text = layout(folder / facts["file"], facts["pdftotext"])
    if "joins" in facts:  # a PDF that spaces out the letters of its words
        text = joined(text, boxes(folder / facts["file"]), facts["joins"])
    lines = lines_of(text, facts["frame"], facts.get("lists") == "nested" and bool(facts.get("footnote")),
                     facts.get("margin") == "frame")
    if "contents" in facts:
        entries, after = contents(lines, facts["contents"], facts.get("contents-end"))
    else:
        entries, after = named(lines, facts["start"], facts.get("headings", []))
    if facts.get("chapters"):
        entries = chaptered(entries, facts["chapters"])
    if facts.get("lettered"):
        entries = lettered(entries)
    if facts.get("contents-levels") == "indent":
        entries = levelled(entries)
    entries = fronted(entries, facts.get("front", []))
    after = start_of_body(lines, after, facts.get("body"))
    # Contents that give a heading in other words than the text: source.json says how the text has it.
    retitled = facts.get("retitled", {})
    if unknown := set(retitled) - {entry["text"] for entry in entries}:
        raise Failure(f"retitled names headings that the contents do not list: {sorted(unknown)}")
    entries = [{**entry, "text": retitled.get(entry["text"], entry["text"])} for entry in entries]
    text = lines[after:]
    # Tables whose rows are entries, read by pdftable.py: they leave the text, and come back as groups or controls.
    laid_out = []
    for spec in facts.get("entry-tables", []):
        begin, end = pdftable.region(text, spec, 0)
        laid_out.append((spec, text[begin:end]))
        text = text[:begin] + text[end:]
    moved: dict = {}
    found = sections(text, entries, "joins" in facts, facts.get("clauses"), facts.get("tables", []), moved, facts.get("indent", 0),
                     facts.get("contents-case") == "ignore")
    groups = tree(found, facts["prefix"], facts.get("lists", ""), facts.get("footnote"), facts.get("subheads", []),
                  facts.get("groups", []), facts.get("props", []), facts.get("code"), facts.get("links", []))
    official = words("\n".join(reading(text, moved)))
    ours = said(groups)
    if "joins" in facts:  # where the spaces are not sure, the letters must be the same, in the same order
        ours, official = list("".join(ours)), list("".join(official))
    if ours != official:
        at = next((i for i, (a, b) in enumerate(zip(ours, official)) if a != b), min(len(ours), len(official)))
        raise Failure(f"lost or added words near {('' if 'joins' in facts else ' ').join(official[max(0, at - 8):at + 8])!r}")
    for spec, region in laid_out:
        pages = pdftable.pages_of(folder / facts["file"], *spec["pages"])
        head, inner_groups, inner_controls = pdftable.table(pages, spec, region, facts["prefix"])
        clause = next((item for item in every(groups) if any(p["name"] == "label" and p["value"] == spec["clause"] for p in item.get("props", []))), None)
        if clause is None:
            raise Failure(f"no clause {spec['clause']} for the table {spec['caption']!r}")
        if not clause.get("parts"):
            clause["parts"] = [{"id": f"{clause['id']}_smt", "name": "statement", "parts": []}]
        own = clause["parts"][0].setdefault("parts", [])
        own += [{"id": f"{clause['parts'][0]['id']}.{len(own) + n}", **part} for n, part in enumerate(head, 1)]
        if inner_groups:
            if any(group is clause for group in groups):
                clause["groups"] = inner_groups
            else:
                raise Failure(f"the table {spec['caption']!r} has groups, but its clause is not a group")
        if inner_controls:
            clause.setdefault("controls", []).extend(inner_controls)
        # Keys in the order OSCAL lists them.
        ordered = {key: clause[key] for key in ("id", "class", "title", "props", "links", "parts", "groups", "controls") if key in clause}
        clause.clear()
        clause.update(ordered)
    groups += [annex(spec, facts, folder) for spec in facts.get("annexes", [])]
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [{"name": "source-sha256", "ns": NS, "value": value, "remarks": file} for file, value in facts["sha256"].items()],
                "links": [{"href": facts["url"], "rel": "canonical"}]
                + [{"href": href, "rel": "reference", "text": text} for text, href in facts.get("references", {}).items()],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def annex(spec: dict, facts: dict, folder: Path) -> dict:
    """An annex published as a PDF of its own: a group, whose title is its lines up to the one that `title` matches.

    `frame` lists the lines of its page frame; `header`, the lines that head every page and are also its title, kept on
    the first page only. With `contents`, the line that opens its own table of contents, the text before the contents is
    its overview, and the headings they list are groups inside it, read as the clauses are; without, its text is read
    into paragraphs, lists and tables. The words of the annex, but its contents, are the words of the group."""
    file = spec["file"]
    verify(folder / file, facts["sha256"][file])
    pages = layout(folder / file, facts["pdftotext"]).split("\f")
    heads = [re.compile(each) for each in spec.get("header", [])]
    pages = pages[:1] + ["\n".join(line for line in page.split("\n") if not any(h.search(line) for h in heads)) for page in pages[1:]]
    nested_notes = facts.get("lists") == "nested" and bool(facts.get("footnote"))
    lines = lines_of("\f".join(pages), spec.get("frame", []), nested_notes)
    end = next((i for i, line in enumerate(lines) if re.fullmatch(spec["title"], line.strip())), None)
    if end is None:
        raise Failure(f"{file}: no line is {spec['title']!r}, the end of the title of the annex")
    ident = f"{facts['prefix']}-{spec['id']}"
    title = prose([line for line in lines[:end + 1] if line.strip() and line != "\f"])
    rest = lines[end + 1:]
    lists, footnote = facts.get("lists", ""), facts.get("footnote")
    inner: list[dict] = []
    if "contents" in spec:
        begin = next((i for i, line in enumerate(rest) if re.fullmatch(spec["contents"], line.strip())), None)
        if begin is None:
            raise Failure(f"{file}: no table of contents: no line is {spec['contents']!r}")
        entries, after = contents(rest, spec["contents"])
        intro, body = rest[:begin], rest[after:]
        inner = tree(sections(body, entries), ident, lists, footnote, facts.get("subheads", []))
        official = words("\n".join(intro + body))
    else:
        intro = rest
        official = words("\n".join(rest))
    group: dict = {"id": ident, "class": "annex", "title": title}
    if parts := blocks(intro, f"{ident}_ovw", lists, footnote, facts.get("subheads", [])):
        group["parts"] = [{"id": f"{ident}_ovw", "name": "overview", "parts": parts}]
    if inner:
        group["groups"] = inner
    ours = words(title) + said([{"parts": group.get("parts", [])}] + inner)
    if ours != words(title) + official:
        at = next((i for i, (a, b) in enumerate(zip(ours, words(title) + official)) if a != b), min(len(ours), len(words(title) + official)))
        raise Failure(f"{file}: lost or added words near {' '.join((words(title) + official)[max(0, at - 8):at + 8])!r}")
    return group


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Download each file from the address that `urls` gives it, and record its SHA-256."""
    if not facts.get("urls"):
        raise Failure("the PDF is not downloaded by this tool: put the file in the folder and record its SHA-256 in source.json")
    for file, url in facts["urls"].items():
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; oscal-catalog-fetch)"})
        with urllib.request.urlopen(request, timeout=120) as response:
            content = response.read()
        if not content.startswith(b"%PDF"):
            raise Failure(f"{url} did not give a PDF")
        (folder / file).write_bytes(content)
        facts["sha256"][file] = sha256(content)


def summary(catalog: dict) -> str:
    def count(items: list[dict]) -> int:
        return sum(1 + count(item.get("controls", [])) for item in items)

    def rows(items: list[dict]) -> int:
        return sum(rows(item.get("groups", [])) + count(item.get("groups", [])) + rows(item.get("controls", [])) for item in items)

    annexes = [group for group in catalog["catalog"]["groups"] if group.get("class") == "annex"]
    groups = [group for group in catalog["catalog"]["groups"] if group.get("class") != "annex"]
    entries = rows(groups)
    return (f"clauses {count(groups)}, top level {len(groups)}{f', entries of tables {entries}' if entries else ''}"
            f"{f', annexes {len(annexes)}' if annexes else ''}, word for word")
