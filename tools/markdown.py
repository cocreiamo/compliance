"""Standards published as Markdown, word for word: OWASP ASVS and AISVS, SLSA, the Google AIPs and CloudEvents.

Only the structure is added: groups, controls, identifiers and the levels that the standard gives each requirement.
No word is written, dropped or changed: every word of a page is in its group as many times as in the page, every
paragraph is in the page as it is, and the requirements of ASVS agree with the data that OWASP publishes beside them.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import uuid
from pathlib import Path

from common import NS, Failure, sha256, verify

READS = ("asvs", "slsa", "aip", "cloudevents", "spec-markdown", "clig", "openfeature", "scvs", "aisvs")

# \w without the underscore is a letter or a number of any script.
WORD = r"[^\W_]"


def slug(text: str) -> str:
    text = re.sub(r"<[^>]*>", "", text.lower())
    return re.sub(r"\s+", "-", re.sub(r"[^\w\s-]", "", text).strip())


def token(text: str) -> str:
    """An OSCAL identifier starts with a letter or an underscore."""
    name = re.sub(r"[^\w.-]", "-", text)
    return name if re.match(r"[^\W\d]", name) else f"_{name}"


def plain(title: str) -> str:
    """A title as plain text: without tags, and without the link to itself that the site shows as a symbol."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", "", title).replace("🔗", "", 1)).strip()


def sections_of(text: str) -> list[dict]:
    """The sections of a page: the text under each heading. A `#` inside a block of code is no heading."""
    sections = [{"title": "", "depth": 0, "lines": []}]
    fence = ""
    for line in text.split("\n"):
        mark = (re.match(r"\s*(```+|~~~+)", line) or [None, ""])[1]
        if mark and not fence:
            fence = mark
        elif mark and mark.startswith(fence):
            fence = ""
        heading = None if fence else re.match(r"(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if heading:
            sections.append({"title": heading[2], "depth": len(heading[1]), "lines": []})
        else:
            sections[-1]["lines"].append(line)
    return sections


def unique_names():
    """Gives each name once: the second `example` becomes `example-2`."""
    used: dict[str, int] = {}

    def unique(name: str) -> str:
        used[name] = used.get(name, 0) + 1
        return name if used[name] == 1 else f"{name}-{used[name]}"

    return unique


# ---- OWASP ASVS: a chapter for each page, a table row for each requirement.

ASVS_ROW = re.compile(r"^\| \*\*(\d+\.\d+\.\d+)\*\* \| (.*) \| (\d) \|\s*$")
ASVS_TABLE_HEAD = re.compile(r"^\| # \| Description \| Level \|\s*$|^\| :---: \| :--- \| :---: \|\s*$")


def asvs_page(name: str, text: str) -> dict:
    found = sections_of(text)
    chapter, sections = (found[1] if len(found) > 1 else None), found[2:]
    if not chapter or chapter["depth"] != 1:
        raise Failure(f"{name}: the page does not start with its title")
    number = re.match(r"(V\d+) ", chapter["title"])
    if number:
        identifier = number[1].lower()
    else:
        bare = re.sub(r"^Appendix-", "appendix-", re.sub(r"^0x\d+-", "", name)).replace("_", "-")
        identifier = token(slug(bare))
    unique = unique_names()
    group = {"id": identifier, "class": "chapter" if number else "information", "title": chapter["title"], "parts": [], "groups": []}
    for section in [{**chapter, "title": ""}, *sections]:
        requirement_section = re.match(r"V(\d+\.\d+) ", section["title"])
        prose, controls = [], []
        for line in section["lines"]:
            if row := ASVS_ROW.match(line):
                requirement, description, level = row.groups()
                controls.append({
                    "id": f"v{requirement}", "class": "requirement", "title": f"V{requirement}",
                    "props": [{"name": "label", "value": f"V{requirement}"}, {"name": "level", "ns": NS, "value": level}],
                    "parts": [{"id": f"v{requirement}_smt", "name": "statement", "prose": description}],
                })
            elif not ASVS_TABLE_HEAD.search(line):
                prose.append(line)
        words = "\n".join(prose).strip()

        def overview(part_id: str, title: str = "") -> dict:
            part = {"id": part_id, "name": "overview"}
            if title:
                part["title"] = title
            if words:
                part["prose"] = words
            return part

        if requirement_section:
            section_id = f"v{requirement_section[1]}"
            entry = {"id": section_id, "class": "section", "title": section["title"]}
            if words:
                entry["parts"] = [overview(f"{section_id}_ovw")]
            entry["controls"] = controls
            group["groups"].append(entry)
        else:
            if controls:
                raise Failure(f'{name}: requirements under "{section["title"]}", which has no number')
            if section["title"] or words:
                group["parts"].append(overview(f"{identifier}_{unique(token(slug(section['title']) or 'intro'))}", section["title"]))
    if not group["groups"]:
        del group["groups"]
    return group


# ---- OWASP SCVS: a chapter for each page, a table row for each requirement, with a mark under each level that needs it.

SCVS_ROW = re.compile(r"^\| \*\*(\d+\.\d+)\*\* \| (.*?) \|([^|]*)\|([^|]*)\|([^|]*)\|\s*$")
SCVS_TABLE_HEAD = re.compile(r"^\| # \| Description \| L1 \| L2 \| L3 \|\s*$|^\| :---: \| :--- \| :---: \| :---: \| :---: \|\s*$")


def scvs_page(name: str, text: str) -> dict:
    found = sections_of(text)
    chapter, sections = (found[1] if len(found) > 1 else None), found[2:]
    if not chapter or chapter["depth"] != 1:
        raise Failure(f"{name}: the page does not start with its title")
    number = re.match(r"V(\d+): ", chapter["title"])
    identifier = f"scvs-v{number[1]}" if number else f"scvs-{token(slug(re.sub(r'^0x[0-9a-f]+-', '', name).replace('_', '-')))}"
    unique = unique_names()
    group: dict = {"id": identifier, "class": "chapter" if number else "information", "title": chapter["title"], "parts": []}
    controls = []
    for section in [{**chapter, "title": ""}, *sections]:
        prose = []
        for line in section["lines"]:
            if row := SCVS_ROW.match(line):
                requirement, description, *marks = row.groups()
                levels = [str(level) for level, mark in enumerate(marks, 1) if mark.strip() == "✓"]
                if any(mark.strip() not in ("", "✓") for mark in marks) or not levels:
                    raise Failure(f"{name}: requirement {requirement} has no level, or a mark that is not ✓")
                controls.append({
                    "id": f"scvs-{requirement}", "class": "requirement", "title": requirement,
                    "props": [{"name": "label", "value": requirement}, *({"name": "level", "ns": NS, "value": level} for level in levels)],
                    "parts": [{"id": f"scvs-{requirement}_smt", "name": "statement", "prose": description}],
                })
            elif not SCVS_TABLE_HEAD.search(line):
                prose.append(line)
        words = "\n".join(prose).strip()
        if section["title"] or words:
            part: dict = {"id": f"{identifier}_{unique(token(slug(section['title']) or 'intro'))}", "name": "overview"}
            if section["title"]:
                part["title"] = section["title"]
            if words:
                part["prose"] = words
            group["parts"].append(part)
    if not group["parts"]:
        del group["parts"]
    if controls:
        group["controls"] = controls
    return group


# ---- OWASP AISVS: a chapter for each page, a section for each numbered heading, a table row for each requirement.

AISVS_ROW = re.compile(r"^\| \*\*(AC\.\d+\.\d+|\d+\.\d+\.\d+)\*\* \| (.*) \| ?([123]?) \|\s*$")
AISVS_TABLE_HEAD = re.compile(r"^\| # \| Description \| Level \|\s*$")
AISVS_TABLE_RULE = re.compile(r"^\|(?:\s*:?-+:?\s*\|){3}\s*$")


def aisvs_lines(text: str) -> list[str]:
    """The lines of a page without the heading of each table of requirements and the rule below it."""
    lines, out, index = text.split("\n"), [], 0
    while index < len(lines):
        if AISVS_TABLE_HEAD.match(lines[index]) and index + 1 < len(lines) and AISVS_TABLE_RULE.match(lines[index + 1]):
            index += 2
            continue
        out.append(lines[index])
        index += 1
    return out


def aisvs_number(requirement: str) -> str:
    """The canonical form of an identifier, as Appendix B writes it: C5.1.1, and AC.1.1 in Appendix C."""
    return requirement if requirement.startswith("AC.") else f"C{requirement}"


def aisvs_page(name: str, text: str) -> dict:
    found = sections_of("\n".join(aisvs_lines(text)))
    chapter, sections = (found[1] if len(found) > 1 else None), found[2:]
    if "\n".join(found[0]["lines"]).strip() or not chapter or chapter["depth"] != 1:
        raise Failure(f"{name}: the page does not start with its title")
    number = re.match(r"(C\d+) ", chapter["title"])
    appendix = re.match(r"Appendix ([A-Z]):", chapter["title"])
    if number:
        identifier = f"aisvs-{number[1].lower()}"
    elif appendix:
        identifier = f"aisvs-appendix-{appendix[1].lower()}"
    else:
        identifier = f"aisvs-{token(slug(re.sub(r'^0x[0-9a-f]+-', '', name).replace('_', '-')))}"
    unique = unique_names()
    group: dict = {"id": identifier, "class": "chapter" if number else "appendix" if appendix else "information",
                   "title": chapter["title"], "parts": [], "groups": []}
    for section in [{**chapter, "title": ""}, *sections]:
        numbered = re.match(r"(C\d+\.\d+|AC\.\d+) ", section["title"])
        prose, controls = [], []
        for line in section["lines"]:
            if row := AISVS_ROW.match(line):
                requirement, description, level = row.groups()
                canonical = aisvs_number(requirement)
                control = {"id": f"aisvs-{canonical.lower()}", "class": "requirement", "title": canonical,
                           "props": [{"name": "label", "value": canonical}],
                           "parts": [{"id": f"aisvs-{canonical.lower()}_smt", "name": "statement", "prose": description}]}
                if level:
                    control["props"].append({"name": "level", "ns": NS, "value": level})
                elif description.strip() == "Requirement removed.":
                    control["props"].append({"name": "status", "value": "withdrawn"})
                else:
                    raise Failure(f"{name}: requirement {requirement} has no level")
                if not numbered or not requirement.startswith(numbered[1].removeprefix("C") + "."):
                    raise Failure(f"{name}: requirement {requirement} is not under its section")
                controls.append(control)
            else:
                prose.append(line)
        words = "\n".join(prose).strip()
        if numbered:
            section_id = f"aisvs-{numbered[1].lower()}"
            entry: dict = {"id": section_id, "class": "section", "title": section["title"]}
            if words:
                entry["parts"] = [{"id": f"{section_id}_ovw", "name": "overview", "prose": words}]
            if controls:
                entry["controls"] = controls
            group["groups"].append(entry)
        elif controls:
            raise Failure(f'{name}: requirements under "{section["title"]}", which has no number')
        elif section["title"] or words:
            part: dict = {"id": f"{identifier}_{unique(token(slug(section['title']) or 'intro'))}", "name": "overview"}
            if section["title"]:
                part["title"] = section["title"]
            if words:
                part["prose"] = words
            group["parts"].append(part)
    for key in ("parts", "groups"):
        if not group[key]:
            del group[key]
    return group


# ---- SLSA: a section for each heading, and tables in which each row is a requirement with the levels that need it.

LEVEL_TABLE = re.compile(r"<th>L1\b")
SLSA_ROW = re.compile(r'^<tr id="([^"]+)">\s*(?:<td>(.*)<td>)?\s*$')
SLSA_LEVELS = re.compile(r"^<td>\s*(?:✓)?\s*(?:<td>\s*✓?\s*)+$")
KEYWORDS = re.compile(r"\b(MUST NOT|MUST|SHALL NOT|SHALL|REQUIRED|SHOULD NOT|SHOULD|NOT RECOMMENDED|RECOMMENDED|MAY|OPTIONAL)\b")


def levels_of(cells: str, track: str) -> list[str]:
    return [f"{track}-l{index}" for index, cell in enumerate(cells.split("<td>")[1:], 1) if "✓" in cell]


def levels_of_sections(text: str, track: str) -> dict[str, list[str]]:
    """The levels of the requirements that are sections and not rows: the table at the start of the page names them."""
    pattern = r'<td(?: colspan=\d)?><a href="#([^"]+)">[^<]*</a>\n\s*(<td>\s*✓?.*✓.*)\n'
    return {anchor: levels_of(cells, track) for anchor, cells in re.findall(pattern, text)}


def slsa_control(identifier: str, kind: str, title: str, prose: str, levels: list[str]) -> dict:
    keywords = list(dict.fromkeys(KEYWORDS.findall(prose)))
    props = [{"name": "level", "ns": NS, "value": value} for value in levels]
    props += [{"name": "keyword", "ns": NS, "value": value} for value in keywords]
    control = {"id": identifier, "class": kind, "title": title}
    if props:
        control["props"] = props
    if prose:
        control["parts"] = [{"id": f"{identifier}_smt", "name": "statement", "prose": prose}]
    return control


def front_matter(name: str, text: str) -> tuple[str, str, str]:
    """Title and description of the page, which stand before its text between two lines of dashes."""
    match = re.fullmatch(r"---\n(.*?)\n---\n(.*)", text, re.S)
    head, body = (match[1], match[2]) if match else ("", None)

    def field(key: str) -> str:
        found = re.search(rf"^{key}:((?:.*)(?:\n[ \t]+.*)*)", head, re.M)
        value = re.sub(r"^\s*\|\s*\n", "", found[1] if found else "", count=1)
        return re.sub(r'^"(.*)"$', r"\1", re.sub(r"\s+", " ", value).strip())

    if not head or body is None or not field("title"):
        raise Failure(f"{name}: the page has no title")
    return field("title"), field("description"), body


def slsa_page(name: str, text: str) -> dict:
    title, description, body = front_matter(name, text)
    identifier = token(name)
    track = name.split("-")[0]
    named = levels_of_sections(body, track)
    unique = unique_names()
    controls: list[dict] = []
    state = {"introduction": "", "in_row": False, "in_level_table": False}
    current = {"id": f"{identifier}_int", "kind": "", "title": "", "levels": [], "text": []}

    def close() -> None:
        prose = "\n".join(current["text"]).strip()
        if current["id"] == f"{identifier}_int":
            state["introduction"] = prose
        elif current["kind"] == "rest":
            # What follows the rows belongs to the section that holds the table.
            section = next((control for control in reversed(controls) if control["class"] == "section"), None)
            if prose and not section:
                raise Failure(f"{name}: this belongs to no section: {prose}")
            if prose and section:
                section["parts"] = [*section.get("parts", []), {"id": f"{section['id']}_smt-after", "name": "statement", "prose": prose}]
        else:
            controls.append(slsa_control(current["id"], current["kind"], current["title"], prose, current["levels"]))

    def start(anchor: str, kind: str, heading: str, levels: list[str] | None = None) -> None:
        close()
        current.update(id=f"{identifier}.{token(unique(anchor))}", kind=kind, title=heading, levels=levels or [], text=[])

    for section in sections_of(body):
        heading, depth, lines = section["title"], section["depth"], section["lines"]
        # A heading inside a row belongs to the requirement.
        if depth > 0 and state["in_row"]:
            current["text"].append(f"{'#' * depth} {heading}")
        elif depth > 0:
            anchor = slug(plain(heading))
            start(anchor, "requirement" if anchor in named else "section", plain(heading), named.get(anchor))
        index = 0
        while index < len(lines):
            line = lines[index]
            if LEVEL_TABLE.search(line):
                state["in_level_table"] = "<th>Requirement<th>Description" in line
            row = SLSA_ROW.match(line) if state["in_level_table"] else None
            if row:
                row_title = row[2]
                # The title can also stand on the line below.
                if row_title is None:
                    index += 1
                    row_title = re.sub(r"^<td>", "", lines[index])
                if index + 1 < len(lines) and lines[index + 1].strip() == "<td>":
                    index += 1
                start(row[1], "requirement", plain(row_title))
                state["in_row"] = True
            elif state["in_row"] and SLSA_LEVELS.search(line):
                current["levels"] = levels_of(line, track)
                state["in_row"] = False
                close()
                current.update(id="", kind="rest", title="", levels=[], text=[])
            elif current["kind"] != "rest" or line.strip() != "</table>":
                current["text"].append(line)
            if "</table>" in line:
                state["in_level_table"] = False
            index += 1
    if state["in_row"]:
        raise Failure(f"{name}: {current['id']} has no levels")
    close()
    group = {"id": identifier, "class": "page", "title": title}
    parts = [part for part in (
        {"id": f"{identifier}_ovw", "name": "overview", "prose": description},
        {"id": f"{identifier}_int", "name": "overview", "prose": state["introduction"]},
    ) if part["prose"]]
    if parts:
        group["parts"] = parts
    if controls:
        group["controls"] = controls
    return group


# ---- Google AIP: a group for each AIP, a control for each section, with the keywords that the AIP sets in bold.

AIP_KEYWORDS = re.compile(r"\*\*(must not|must|should not|should|may|required|recommended|optional)\*\*", re.I)
AIP_FIELDS = ("id", "state", "created", "updated")


def aip_front(name: str, text: str) -> tuple[dict[str, str], str]:
    """The fields of the AIP, which stand before its text between two lines of dashes, and the text."""
    match = re.fullmatch(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not match:
        raise Failure(f"{name}: the AIP has no front matter")
    fields = {key: value.strip() for key, value in re.findall(r"^(\w+): *(.*)$", match[1], re.M) if value.strip()}
    category = re.search(r"^placement:\n(?:[ \t]+.*\n)*?[ \t]+category: *(.*)$", match[1] + "\n", re.M)
    if category:
        fields["category"] = category[1].strip()
    if fields.get("id") != str(int(name)):
        raise Failure(f"{name}: the AIP says it is {fields.get('id')}")
    return fields, match[2]


def aip_control(identifier: str, title: str, prose: str) -> dict:
    keywords = list(dict.fromkeys(word.lower() for word in AIP_KEYWORDS.findall(prose)))
    control = {"id": identifier, "class": "section", "title": title}
    if keywords:
        control["props"] = [{"name": "keyword", "ns": NS, "value": value} for value in keywords]
    if prose:
        control["parts"] = [{"id": f"{identifier}_smt", "name": "statement", "prose": prose}]
    return control


def aip_page(name: str, text: str) -> dict:
    fields, body = aip_front(name, text)
    found = sections_of(body)
    if found[0]["lines"] and "\n".join(found[0]["lines"]).strip():
        raise Failure(f"{name}: text before the title")
    if len(found) < 2 or found[1]["depth"] != 1:
        raise Failure(f"{name}: the AIP does not start with its title")
    identifier = f"aip-{int(name)}"
    unique = unique_names()
    group: dict = {
        "id": identifier,
        "class": "aip",
        "title": plain(found[1]["title"]),
        "props": [{"name": "label", "value": f"AIP-{int(name)}"}]
        + [{"name": key, "ns": NS, "value": fields[key]} for key in (*AIP_FIELDS[1:], "category") if key in fields],
        "links": [{"href": f"https://google.aip.dev/{int(name)}", "rel": "reference"}],
    }
    introduction = "\n".join(found[1]["lines"]).strip()
    if introduction:
        group["parts"] = [{"id": f"{identifier}_int", "name": "overview", "prose": introduction}]
    controls = []
    for section in found[2:]:
        if section["depth"] == 1:
            raise Failure(f"{name}: a second title, {section['title']}")
        title = plain(section["title"])
        controls.append(aip_control(f"{identifier}.{token(unique(slug(title)))}", title, "\n".join(section["lines"]).strip()))
    if controls:
        group["controls"] = controls
    return group


# ---- CloudEvents: a group for each document, a control for each section, with its BCP 14 keywords.

def cloudevents_page(name: str, text: str, url: str = "") -> dict:
    description = ""
    if text.startswith("---\n"):
        # A page of a site (MDX, as Mintlify serves it): its title is in its front matter, and its headings start at ##.
        title, description, body = front_matter(name, text)
        found = sections_of(body)
        found = [{"title": "", "depth": 0, "lines": []}, {"title": title, "depth": 1, "lines": found[0]["lines"]}, *found[1:]]
        if any(section["depth"] == 1 for section in found[2:]):
            raise Failure(f"{name}: a title in the text as well as in the front matter")
    else:
        found = sections_of(text)
    if "\n".join(found[0]["lines"]).strip() or len(found) < 2 or found[1]["depth"] != 1:
        raise Failure(f"{name}: the document does not start with its title")
    identifier = token(name)
    unique = unique_names()
    group: dict = {"id": identifier, "class": "document", "title": plain(found[1]["title"])}
    introduction = "\n".join(found[1]["lines"]).strip()
    parts = [{"id": f"{identifier}_dsc", "name": "description", "prose": description}] if description else []
    if introduction:
        parts.append({"id": f"{identifier}_int", "name": "overview", "prose": introduction})
    if parts:
        group["parts"] = parts
    controls = []
    for section in found[2:]:
        title = plain(section["title"])
        # The anchor the heading names itself, as AsyncAPI does, or the one GitHub makes from it.
        named = re.search(r'<a name="([^"]+)"', section["title"])
        anchor = unique(named[1] if named else slug(title))
        prose = "\n".join(section["lines"]).strip()
        control = slsa_control(f"{identifier}.{token(anchor)}", "section", title, prose, [])
        if url:
            control["links"] = [{"href": f"{url}#{anchor}", "rel": "reference"}]
        controls.append(control)
    if controls:
        group["controls"] = controls
    return group


# ---- Command Line Interface Guidelines: a group for each chapter, a control for each guideline in bold.

CLIG_ANCHOR = re.compile(r"\s*\{#([\w-]+)\}\s*$")
CLIG_RULE = re.compile(r"^\*\*(.+?)\*\*[ \t]*\n?")


def clig_text(text: str) -> str:
    """The page as the site shows it: without the anchors Hugo reads from headings, and &nbsp; as the space it is."""
    lines = [CLIG_ANCHOR.sub("", line) if line.startswith("#") else line for line in text.split("\n")]
    return "\n".join(lines).replace("&nbsp;", "\xa0")


def clig_guidelines(identifier: str, prose: str, unique) -> tuple[str, list[dict]]:
    """The text before the first guideline, and each guideline: the paragraph that starts in bold, up to the next."""
    pieces = re.split(r"\n\s*\n(?=\*\*)", "\n\n" + prose)
    opening = pieces[0].strip()
    controls = []
    for piece in pieces[1:]:
        match = CLIG_RULE.match(piece)
        title = match[1].strip()
        control = {"id": f"{identifier}.{token(unique(slug(title)))}", "class": "guideline", "title": title}
        if rest := piece[match.end():].strip():
            control["parts"] = [{"id": f"{control['id']}_smt", "name": "statement", "prose": rest}]
        controls.append(control)
    return opening, controls


def clig_page(name: str, text: str, url: str = "") -> dict:
    found = sections_of(text.replace("&nbsp;", "\xa0"))
    if "\n".join(found[0]["lines"]).strip() or len(found) < 2 or found[1]["depth"] != 1:
        raise Failure(f"{name}: the page does not start with its title")
    unique = unique_names()
    root: dict = {"id": "clig", "class": "guide", "title": found[1]["title"]}
    if opening := "\n".join(found[1]["lines"]).strip():
        root["parts"] = [{"id": "clig_ovw", "name": "overview", "prose": opening}]
    chapters: list[dict] = []
    for section in found[2:]:
        prose = "\n".join(section["lines"]).strip()
        named = CLIG_ANCHOR.search(section["title"])
        title = plain(CLIG_ANCHOR.sub("", section["title"]))
        # The anchor the page gives the heading, or the one Hugo makes from it.
        anchor = named[1] if named else unique(slug(title))
        identifier = f"clig-{token(anchor)}"
        item: dict = {"id": identifier, "title": title}
        if url:
            item["links"] = [{"href": f"{url}#{anchor}", "rel": "reference"}]
        if section["depth"] == 2:
            item["class"] = "chapter"
            if prose:
                item["parts"] = [{"id": f"{identifier}_ovw", "name": "overview", "prose": prose}]
            chapters.append(item)
            continue
        if section["depth"] != 3 or not chapters:
            raise Failure(f"{name}: unexpected heading {section['title']!r}")
        chapter = chapters[-1]
        if chapter["id"] == "clig-guidelines":
            item["class"] = "section"
            opening, controls = clig_guidelines(identifier, prose, unique)
            if opening:
                item["parts"] = [{"id": f"{identifier}_ovw", "name": "overview", "prose": opening}]
            if controls:
                item["controls"] = controls
            chapter.setdefault("groups", []).append(item)
        else:
            item["class"] = "principle"
            if prose:
                item["parts"] = [{"id": f"{identifier}_smt", "name": "statement", "prose": prose}]
            chapter.setdefault("controls", []).append(item)
    root["groups"] = chapters
    return root


# ---- OpenFeature: a group for each page and heading, a control for each numbered requirement and condition.

OPENFEATURE_RULE = re.compile(r"^(Requirement|Condition|Conditional Requirement) (\d+(?:\.\d+)+)$")
MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
OPENFEATURE_SECTION = re.compile(r"^(\d+(?:\.\d+)+)\.? ")
OPENFEATURE_STATUS = re.compile(r"img\.shields\.io/static/v1\?label=Status&message=(\w+)")


def openfeature_text(name: str, text: str) -> str:
    """The words of a page: its description and its body. The rest of the front matter only places the page on the site."""
    _, description, body = front_matter(name, text)
    return f"{description}\n{body}"


def openfeature_rule(page: str, kind: str, number: str, title: str, lines: list[str], url: str) -> dict:
    """A requirement or condition: the quotation under its heading is its statement, the rest its guidance."""
    start = 0
    while start < len(lines) and not lines[start].strip():
        start += 1
    # A rule that is not yet stable says so with a badge before its statement.
    badge = OPENFEATURE_STATUS.search(lines[start]) if start < len(lines) else None
    if badge:
        start += 1
    quoted = start
    while quoted < len(lines) and (lines[quoted].startswith(">") or (quoted == start and not lines[quoted].strip())):
        if not lines[quoted].strip():
            start += 1
        quoted += 1
    statement = "\n".join(re.sub(r"^> ?", "", line) for line in lines[start:quoted]).strip()
    if not statement:
        raise Failure(f"{page}: {title} has no quoted statement")
    identifier = f"{kind.lower().replace(' ', '-')}-{number}"
    control: dict = {"id": identifier, "class": kind.lower().replace(" ", "-"), "title": title,
                     "props": [{"name": "label", "value": title}]}
    if badge:
        control["props"].append({"name": "status", "ns": NS, "value": badge[1]})
    control["props"] += [{"name": "keyword", "ns": NS, "value": value} for value in dict.fromkeys(KEYWORDS.findall(statement))]
    if url:
        control["links"] = [{"href": f"{url}#{slug(title)}", "rel": "reference"}]
    control["parts"] = [{"id": f"{identifier}_smt", "name": "statement", "prose": statement}]
    if badge:
        control["parts"].insert(0, {"id": f"{identifier}_sts", "name": "status", "prose": "\n".join(lines[:start]).strip()})
    if rest := "\n".join(lines[quoted:]).strip():
        control["parts"].append({"id": f"{identifier}_gdn", "name": "guidance", "prose": rest})
    return control


def openfeature_page(name: str, text: str, url: str = "") -> dict:
    _, description, body = front_matter(name, text)
    found = sections_of(body)
    if "\n".join(found[0]["lines"]).strip() or len(found) < 2 or found[1]["depth"] != 1:
        raise Failure(f"{name}: the page does not start with its title")
    identifier = token(re.sub(r"^\d+-", "", name))
    unique = unique_names()

    def section_group(group_id: str, title: str, lines: list[str]) -> dict:
        group: dict = {"id": group_id, "class": "section", "title": plain(title)}
        if url and group_id != identifier:
            # GitHub names the anchor after the words of a heading, not the address of a link in it.
            anchor = slug(MARKDOWN_LINK.sub(r"\1", plain(title)))
            group["links"] = [{"href": f"{url}#{anchor}", "rel": "reference"}]
        if prose := "\n".join(lines).strip():
            group["parts"] = [{"id": f"{group_id}_ovw", "name": "overview", "prose": prose}]
        return group

    page = section_group(identifier, found[1]["title"], found[1]["lines"])
    page["class"] = "page"
    if status := OPENFEATURE_STATUS.search("\n".join(found[1]["lines"])):
        page["props"] = [{"name": "status", "ns": NS, "value": status[1]}]
    if description:
        page["parts"] = [{"id": f"{identifier}_dsc", "name": "description", "prose": description}, *page.get("parts", [])]
    stack: list[tuple[int, dict]] = [(1, page)]
    condition: dict | None = None
    # The numbered sections (### 1.1.) are sections of the page, whatever heading stands above them, and so are
    # the other headings of their level.
    numbered = [section["depth"] for section in found[2:] if OPENFEATURE_SECTION.match(plain(section["title"]))]
    for section in found[2:]:
        title = plain(section["title"])
        if section["depth"] == 1:
            raise Failure(f"{name}: a second title, {title}")
        depth = 2 if numbered and section["depth"] == min(numbered) else section["depth"]
        while stack[-1][0] >= depth:
            stack.pop()
        if rule := OPENFEATURE_RULE.match(title):
            control = openfeature_rule(name, rule[1], rule[2], title, section["lines"], url)
            if rule[1] == "Conditional Requirement":
                if not condition or not rule[2].startswith(condition["id"].removeprefix("condition-") + "."):
                    raise Failure(f"{name}: {title} is under no condition of its number")
                condition.setdefault("controls", []).append(control)
                continue
            condition = control if rule[1] == "Condition" else None
            stack[-1][1].setdefault("controls", []).append(control)
            continue
        number = OPENFEATURE_SECTION.match(title)
        words = MARKDOWN_LINK.sub(r"\1", title)
        group_id = f"section-{number[1]}" if number else f"{identifier}.{token(unique(slug(words)))}"
        group = section_group(group_id, section["title"], section["lines"])
        if number:
            group["props"] = [{"name": "label", "value": number[1]}]
        stack[-1][1].setdefault("groups", []).append(group)
        stack.append((depth, group))
    return page


def openfeature_rules(groups: list[dict]) -> list[dict]:
    """The requirements and conditions in the order of the pages, each with its conditional requirements."""
    out = []
    for group in groups:
        for control in group.get("controls", []):
            out.append(control)
        out += openfeature_rules(group.get("groups", []))
    return out


def check_openfeature_data(groups: list[dict], data: str) -> None:
    """OpenFeature also publishes its rules as data, specification.json: the two must agree, words and keywords."""
    def published(rules: list[dict]) -> list[str]:
        return [row for rule in rules for row in (
            f"{rule['id']}|{rule['RFC 2119 keyword'] or ''}|{' '.join(words_of(rule['content']))}", *published(rule["children"]))]

    def converted(controls: list[dict]) -> list[str]:
        rows = []
        for control in controls:
            # specification.json names only the first keyword of a rule.
            keyword = next((p["value"] for p in control["props"] if p["name"] == "keyword"), "")
            prose = next(part["prose"] for part in control["parts"] if part["name"] == "statement")
            statement = MARKDOWN_LINK.sub(r"\1", prose)
            rows += [f"{control['title']}|{keyword}|{' '.join(words_of(statement))}", *converted(control.get("controls", []))]
        return rows

    theirs, ours = published(json.loads(data)["rules"]), converted(openfeature_rules(groups))
    if theirs != ours:
        different = [row for row in theirs if row not in ours] + [row for row in ours if row not in theirs]
        raise Failure("the requirements differ from specification.json:\n" + "\n".join(different[:10]))


# ---- Proof that no word was lost.

def words_of(text: str) -> list[str]:
    # Only what is a tag: a "<" in the text, such as "less than", does not start one.
    return re.findall(rf"{WORD}+", re.sub(r"</?[A-Za-z!][^<>]*>", " ", text))


def texts_of(group: dict) -> list[str]:
    def of_parts(parts: list[dict]) -> list[str]:
        return [text for part in parts for text in (part.get("title", ""), part.get("prose", ""), *of_parts(part.get("parts", [])))]

    def of_controls(controls: list[dict]) -> list[str]:
        out = []
        for control in controls:
            bare_number = control["class"] == "requirement" and re.fullmatch(r"(?:V|C|AC\.)[\d.]+", control["title"])
            out += ["" if bare_number else control["title"], *of_parts(control.get("parts", [])), *of_controls(control.get("controls", []))]
        return out

    out = [group["title"], *of_parts(group.get("parts", [])), *of_controls(group.get("controls", []))]
    for inner in group.get("groups", []):
        out += texts_of(inner)
    return out


def proses_of(value) -> list[str]:
    if isinstance(value, dict):
        return [prose for key, inner in value.items() for prose in ([inner] if key == "prose" else proses_of(inner))]
    if isinstance(value, list):
        return [prose for inner in value for prose in proses_of(inner)]
    return []


def count(words: list[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    for word in words:
        found[word] = found.get(word, 0) + 1
    return found


def check_words(name: str, text: str, group: dict, kind: str) -> None:
    """Every word of the page is in the group, as many times as in the page, and no other; and every paragraph is
    in the page as it is."""
    if kind == "asvs":
        source = "\n".join(ASVS_ROW.sub(r"\2", line, count=1) for line in text.split("\n") if not ASVS_TABLE_HEAD.search(line))
    elif kind == "scvs":
        source = "\n".join(SCVS_ROW.sub(r"\1 \2", line, count=1) for line in text.split("\n") if not SCVS_TABLE_HEAD.search(line))
    elif kind == "aisvs":
        source = "\n".join(AISVS_ROW.sub(r"\2", line, count=1) for line in aisvs_lines(text))
    elif kind == "aip":
        source = aip_front(name, text)[1]
    elif kind in ("cloudevents", "spec-markdown") and not text.startswith("---\n"):
        source = text
    elif kind == "clig":
        source = clig_text(text)
    elif kind == "openfeature":
        source = openfeature_text(name, text)
    else:
        title, description, body = front_matter(name, text)
        source = f"{title}\n{description}\n{body}"

    def spaced(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip()

    whole = spaced(source)
    # The statement of an OpenFeature rule is its quotation without the marks of the quotation.
    unquoted = spaced(re.sub(r"^> ?", "", source, flags=re.M)) if kind == "openfeature" else whole
    for paragraph in (spaced(each) for prose in proses_of(group) for each in re.split(r"\n\s*\n", prose)):
        if paragraph not in whole and paragraph not in unquoted:
            raise Failure(f"{name}: this paragraph is not in the source: {paragraph}")
    before = count(words_of(source))
    after = count([word for text in texts_of(group) for word in words_of(text)])
    changed = [word for word in dict.fromkeys([*before, *after]) if before.get(word) != after.get(word)]
    if changed:
        listed = ", ".join(f"{word} ({before.get(word, 0)} in the source, {after.get(word, 0)} in the catalog)" for word in changed[:20])
        raise Failure(f"{name}: lost or added: {listed}")


def requirements_of(group: dict) -> list[dict]:
    own = [control for control in group.get("controls", []) if control["class"] == "requirement"]
    return own + [control for inner in group.get("groups", []) for control in requirements_of(inner)]


def check_against_data(groups: list[dict], data: str) -> None:
    """ASVS also publishes its requirements as data: the two must agree."""
    def rows(items: list[dict]) -> list[str]:
        out = []
        for item in items:
            if "Items" in item:
                out += rows(item["Items"])
            else:
                out.append(f"{item['Shortcode']}|{item.get('L')}|{' '.join(words_of(item.get('Description', '')))}")
        return out

    published = rows(json.loads(data)["Requirements"])
    converted = []
    for control in (control for group in groups for control in requirements_of(group)):
        level = next((prop["value"] for prop in control.get("props", []) if prop["name"] == "level"), None)
        converted.append(f"{control['title']}|{level}|{' '.join(words_of(control['parts'][0]['prose']))}")
    different = [row for row in published if row not in converted] + [row for row in converted if row not in published]
    if different or len(published) != len(converted):
        raise Failure("the requirements differ from the published data:\n" + "\n".join(different[:10]))


def check_scvs_data(groups: list[dict], data: str) -> None:
    """SCVS also publishes its requirements as data: the two must agree, words and levels."""
    published = [f"{item['id']}|{''.join(str(n) for n in (1, 2, 3) if item[f'l{n}'])}|{' '.join(words_of(item['text']))}" for item in json.loads(data)]
    converted = [
        f"{control['title']}|{''.join(p['value'] for p in control['props'] if p['name'] == 'level')}|{' '.join(words_of(control['parts'][0]['prose']))}"
        for group in groups for control in group.get("controls", []) if control["class"] == "requirement"
    ]
    if published != converted:
        different = [row for row in published if row not in converted] + [row for row in converted if row not in published]
        raise Failure("the requirements differ from the published data:\n" + "\n".join(different[:10]))


def check_aisvs_inventory(groups: list[dict]) -> None:
    """Appendix B of AISVS names every requirement of the chapters: the two must name the same ones."""
    chapters = {control["title"] for group in groups if group["class"] == "chapter" for control in requirements_of(group)
                if not any(prop["name"] == "status" for prop in control["props"])}
    appendix = next((group for group in groups if group["id"] == "aisvs-appendix-b"), None)
    if appendix is None:
        raise Failure("Appendix B is missing")
    named = set(re.findall(r"\bC\d+\.\d+\.\d+\b", "\n".join(proses_of(appendix))))
    if named != chapters:
        raise Failure(f"Appendix B and the chapters differ: {sorted(named ^ chapters)[:10]}")


def convert_page(name: str, text: str, kind: str, url: str = "") -> dict:
    if kind in ("cloudevents", "spec-markdown"):
        group = cloudevents_page(name, text, url)
    elif kind == "clig":
        group = clig_page(name, text, url)
    elif kind == "openfeature":
        group = openfeature_page(name, text, url)
    else:
        group = {"asvs": asvs_page, "slsa": slsa_page, "aip": aip_page, "scvs": scvs_page, "aisvs": aisvs_page}[kind](name, text)
    check_words(name, text, group, kind)
    return group


def check_identifiers(groups: list[dict]) -> None:
    seen: set[str] = set()

    def visit(value) -> None:
        if isinstance(value, list):
            for inner in value:
                visit(inner)
        elif isinstance(value, dict):
            identifier = value.get("id")
            if identifier is not None and (identifier in seen or not re.fullmatch(r"[^\W\d][\w.-]*", identifier)):
                raise Failure(f"the identifier {identifier} is not valid or is there twice")
            if identifier is not None:
                seen.add(identifier)
            for inner in value.values():
                visit(inner)

    visit(groups)


def build(name: str, facts: dict, folder: Path) -> dict:
    files = {path.name for path in folder.iterdir() if path.name != "source.json"}
    for file in sorted(files | set(facts["sha256"])):
        if file not in files:
            raise Failure(f"{file} is in source.json but not in sources/{name}")
        if file not in facts["sha256"]:
            raise Failure(f"{file} is in sources/{name} but not in source.json")
        verify(folder / file, facts["sha256"][file])
    # A page is Markdown, or MDX: Markdown with the tags of a site's components.
    suffixes = {re.sub(r"\.mdx?$", "", file): file for file in files if re.search(r"\.mdx?$", file)}
    pages = sorted(suffixes)
    order = facts.get("pages") or pages
    if sorted(order) != pages:
        raise Failure("the list of pages and the files differ")
    # utf-8-sig: a byte order mark at the start of a file says how it is encoded; it is not part of the text.
    groups = [
        convert_page(page, (folder / suffixes[page]).read_text(encoding="utf-8-sig"), facts["kind"], facts.get("links", {}).get(suffixes[page], ""))
        for page in order
    ]
    if "requirements.json" in files and facts["kind"] == "asvs":
        check_against_data(groups, (folder / "requirements.json").read_text(encoding="utf-8"))
    if "requirements.json" in files and facts["kind"] == "scvs":
        check_scvs_data(groups, (folder / "requirements.json").read_text(encoding="utf-8"))
    if facts["kind"] == "aisvs":
        check_aisvs_inventory(groups)
    if "specification.json" in files and facts["kind"] == "openfeature":
        check_openfeature_data(groups, (folder / "specification.json").read_text(encoding="utf-8"))
    check_identifiers(groups)
    return {
        "catalog": {
            "uuid": facts["uuid"],
            "metadata": {
                "title": facts["title"],
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [
                    {"name": "source-commit", "ns": NS, "value": facts["commit"]},
                    *({"name": "source-sha256", "ns": NS, "value": value, "remarks": file} for file, value in facts["sha256"].items()),
                ],
                "links": [{"href": facts["url"], "rel": "canonical"}, {"href": facts["licence"], "rel": "license"}],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Take the pages again from the commit that source.json names, and record their SHA-256."""
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", facts["repository"], work], check=True)
        subprocess.run(["git", "-C", work, "checkout", "--quiet", facts["commit"]], check=True)
        for file in facts["sha256"]:
            content = (Path(work) / facts["path"].get(file, f"{facts['folder']}/{file}")).read_bytes()
            (folder / file).write_bytes(content)
            facts["sha256"][file] = sha256(content)


def summary(catalog: dict) -> str:
    groups = catalog["catalog"]["groups"]
    if groups and groups[0].get("class") == "document":
        return f"documents {len(groups)}, sections {sum(len(group.get('controls', [])) for group in groups)}, word for word"
    if groups and groups[0].get("class") == "guide":
        sections = [group for chapter in groups[0]["groups"] for group in chapter.get("groups", [])]
        return f"guidelines {sum(len(group.get('controls', [])) for group in sections)}, sections {len(sections)}, word for word"
    if groups and groups[0].get("class") == "page":
        rules = openfeature_rules(groups)
        inner = sum(len(rule.get("controls", [])) for rule in rules)
        return f"requirements and conditions {len(rules) + inner}, pages {len(groups)}, word for word"
    if groups and groups[0].get("class") == "aip":
        return f"AIPs {len(groups)}, sections {sum(len(group.get('controls', [])) for group in groups)}, word for word"
    return f"requirements {sum(len(requirements_of(group)) for group in groups)}, pages {len(groups)}, word for word"


# ---- Official profiles: the levels that ASVS and SLSA give their requirements.

def leveled(groups: list[dict]) -> list[tuple[str, list[str]]]:
    """Each requirement and its levels, in the order of the text."""
    out = []
    for group in groups:
        for control in group.get("controls", []):
            levels = [prop["value"] for prop in control.get("props", []) if prop["name"] == "level"]
            if levels:
                out.append((control["id"], levels))
        out += leveled(group.get("groups", []))
    return out


def profile(name: str, facts: dict, level: str, title: str, ids: list[str], remarks: str) -> dict:
    return {
        "profile": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}/{level}")),
            "metadata": {
                "title": f"{title} — OSCAL Profile",
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "remarks": f"{remarks} Generated by tools/build.py.",
            },
            "imports": [{"href": f"../../catalogs/{name}/catalog.json", "include-controls": [{"with-ids": ids}]}],
        }
    }


def profiles(name: str, facts: dict, catalog: dict) -> dict[str, dict]:
    requirements = leveled(catalog["catalog"]["groups"])
    out = {}
    if facts["kind"] == "asvs":
        # "all of the L1 and L2 requirements ... in order to comply with L2": each level holds those below it.
        for level in ("1", "2", "3"):
            ids = [identifier for identifier, levels in requirements if int(levels[0]) <= int(level)]
            out[f"{name}-level-{level}"] = profile(
                name, facts, f"level-{level}", f"{facts['title']}, Level {level}", ids,
                f"The requirements of ASVS Level {level}: those of Level {level} and of the levels below it, as the chapter "
                "'Application Security Verification Levels' says.",
            )
    elif facts["kind"] == "aisvs":
        # "three ascending levels": each level adds to those below it. A requirement removed has no level.
        for level in ("1", "2", "3"):
            ids = [identifier for identifier, levels in requirements if int(levels[0]) <= int(level)]
            out[f"{name}-level-{level}"] = profile(
                name, facts, f"level-{level}", f"{facts['title']}, Level {level}", ids,
                f"The requirements of AISVS Level {level}: those of Level {level} and of the levels below it, as the "
                "chapter 'Using the AISVS' says: 'The AISVS defines three ascending levels of security verification. "
                "Each level adds depth and complexity'.",
            )
    elif facts["kind"] == "scvs":
        # Each requirement is marked under the levels that need it.
        for level in ("1", "2", "3"):
            ids = [identifier for identifier, levels in requirements if level in levels]
            out[f"{name}-level-{level}"] = profile(
                name, facts, f"level-{level}", f"{facts['title']}, Level {level}", ids,
                f"The requirements that the standard marks as needed for Level {level} (L{level}).",
            )
    elif facts["kind"] == "slsa":
        # Each requirement names the levels that need it.
        for level in dict.fromkeys(level for _, levels in requirements for level in levels):
            track, number = level.rsplit("-l", 1)
            ids = [identifier for identifier, levels in requirements if level in levels]
            out[f"{name}-{level}"] = profile(
                name, facts, level, f"{facts['title']}, {track.capitalize()} L{number}", ids,
                f"The requirements that the specification marks as needed for {track.capitalize()} L{number}.",
            )
    return out
