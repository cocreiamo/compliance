"""The SEI CERT coding standards, word for word from the Markdown pages that the SEI publishes on GitHub.

Each folder of a standard is a group, named by its index page; each rule and recommendation is a control named after
its identifier, `str31-c`, with its identifier as label and its title; the text under its title is its statement, and
each section a part: its noncompliant code examples and compliant solutions, its risk assessment and the rest, nested
as the headings nest. The cells of the row of its risk assessment table (severity, likelihood, remediation cost or
whether it is detectable and repairable, priority and level) are also properties, and so are the tags of the page.
The other pages (front matter, back matter) are controls of the class `page`. Every word of a page is in its control
or group, in the same order.

The official profiles are the conformance levels the standards define: L1 conforming (every L1 rule), L2 conforming
and fully conforming (every rule). Recommendations are not needed for conformance.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from common import NS, Failure, difference, sha256, verify
from markdown import sections_of

READS = ("sei-cert",)

RULE = re.compile(r"^([A-Z]{3}\d{2}-(?:C|CPP|J))\.? +(.+)$")
WORDS = re.compile(r"[^\W_]+")
SECTIONS = {
    "noncompliant code example": "noncompliant-code-example",
    "compliant solution": "compliant-solution",
    "risk assessment": "risk-assessment",
    "exceptions": "exceptions",
    "automated detection": "automated-detection",
    "related vulnerabilities": "related-vulnerabilities",
    "related guidelines": "related-guidelines",
    "bibliography": "bibliography",
}


def order(path: Path) -> tuple[int, str]:
    """The pages are numbered in the order of the site: `03.rules`, `10.str`."""
    number = re.match(r"(\d+)\.", path.name)
    return (int(number[1]) if number else 1 << 30, path.name)


def bare(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"^\d+\.", "", name.removesuffix(".md")).lower()).strip("-")


def split_front(name: str, text: str) -> tuple[list[str], str]:
    """The tags of the page, and the page without them. The front matter holds nothing but tags."""
    if not text.startswith("---\n"):
        return [], text
    end = text.find("\n---\n", 3)
    if end < 0:
        raise Failure(f"{name}: the front matter does not end")
    head, body = text[4:end].split("\n"), text[end + 5:]
    if not head or head[0].strip() != "tags:" or any(not re.match(r"\s+- ", line) for line in head[1:]):
        raise Failure(f"{name}: the front matter holds something other than tags")
    return [line.strip()[2:].strip() for line in head[1:] if line.strip()[2:].strip()], body


def prose_of(lines: list[str]) -> str:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return "\n".join(lines)


def cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def clean(cell: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>|\*", "", cell)).strip()


def rows(text: str) -> list[list[str]]:
    """The rows of the tables of a page, Markdown and HTML, as plain cells."""
    found = [[clean(cell) for cell in cells(line)] for line in text.split("\n") if line.lstrip().startswith("|")]
    for row in re.findall(r"<tr\b.*?</tr>", text, re.S):
        found.append([clean(cell) for cell in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", row, re.S)])
    return found


def risk(identifier: str, text: str) -> list[dict]:
    """The row of the rule in its risk assessment table, as properties named after the headings of the columns.
    The headings may be the first row of the table or a row under an empty one."""
    head: list[str] = []
    for row in rows(text):
        if "Severity" in row:
            head = row
        elif head and row and row[0] == identifier and len(row) == len(head):
            return [{"name": re.sub(r"[^a-z]+", "-", name.lower()).strip("-"), "ns": NS, "value": value}
                    for name, value in zip(head[1:], row[1:]) if value]
    return []


class Reader:
    def __init__(self, facts: dict, folder: Path):
        self.facts, self.folder = facts, folder
        self.prefix = facts["prefix"]
        self.used: set[str] = set()
        self.rules: list[dict] = []

    def unique(self, identifier: str, where: str) -> str:
        if identifier in self.used:
            raise Failure(f"{where}: the identifier {identifier} is used twice")
        self.used.add(identifier)
        return identifier

    def page_id(self, path: Path) -> str:
        """Named after its path; two pages of the same name in a folder, such as two `2013`, are `…-2013` and `…-2013-2`."""
        parts = [bare(part) for part in path.relative_to(self.folder).parts]
        name = "-".join([self.prefix, *(part for part in parts if part)])
        again = 1
        while (f"{name}-{again}" if again > 1 else name) in self.used:
            again += 1
        return f"{name}-{again}" if again > 1 else name

    def parts(self, owner: str, sections: list[dict], first: str) -> list[dict]:
        """The text under the title as one part, each section after it as a part, nested as the headings nest."""
        made: dict[str, int] = {}
        out: list[dict] = []
        stack: list[tuple[int, dict]] = []
        intro = prose_of(sections[0]["lines"])
        if intro:
            out.append({"id": f"{owner}_{'smt' if first == 'statement' else 'ovw'}", "name": first, "prose": intro})
        for section in sections[1:]:
            title = re.sub(r"\s+", " ", section["title"]).strip()
            kind = next((value for key, value in SECTIONS.items() if title.lower().startswith(key)), "section")
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].strip("-") or "section"
            made[slug] = made.get(slug, 0) + 1
            part = {"id": f"{owner}_{slug}" + (f"-{made[slug]}" if made[slug] > 1 else ""), "name": kind, "ns": NS}
            if title:
                part["title"] = title
            if prose := prose_of(section["lines"]):
                part["prose"] = prose
            while stack and stack[-1][0] >= section["depth"]:
                stack.pop()
            (stack[-1][1].setdefault("parts", []) if stack else out).append(part)
            stack.append((section["depth"], part))
        return out

    def read(self, path: Path) -> tuple[list[str], str, list[dict]]:
        where = str(path.relative_to(self.folder))
        tags, body = split_front(where, path.read_text(encoding="utf-8"))
        sections = sections_of(body)
        if prose_of(sections[0]["lines"]) or len(sections) < 2 or sections[1]["depth"] != 1:
            raise Failure(f"{where}: the page does not start with its title")
        return tags, body, sections[1:]

    def risk(self, identifier: str, body: str, children: list[Path]) -> list[dict]:
        """A rule with pages under it may have its risk assessment on one of them."""
        return risk(identifier, body) or next(
            (found for child in children if child.is_file() and (found := risk(identifier, self.read(child)[1]))), [])

    def page(self, path: Path, kind: str, children: list[Path] = ()) -> dict:
        """A control: a rule or recommendation, or another page."""
        where = str(path.relative_to(self.folder))
        tags, body, sections = self.read(path)
        heading = re.sub(r"\s+", " ", sections[0]["title"]).strip()
        rule = RULE.match(heading)
        if rule:
            identifier = self.unique(rule[1].lower(), where)
            control = {"id": identifier, "class": kind, "title": rule[2],
                       "props": [{"name": "label", "value": rule[1]}, *self.risk(rule[1], body, children)]}
        else:
            identifier = self.unique(self.page_id(path.parent if path.name.endswith("index.md") and children else path), where)
            control = {"id": identifier, "class": "page", "title": heading, "props": []}
        control["props"] += [{"name": "tag", "ns": NS, "value": tag} for tag in tags]
        if not control["props"]:
            del control["props"]
        if parts := self.parts(identifier, sections, "statement" if rule else "overview"):
            control["parts"] = parts
        self.check(where, body, control)
        if rule and kind == "rule":
            self.rules.append(control)
        if children:
            control["controls"] = [self.node(child, kind)[0] for child in children]
        return control

    def group(self, folder: Path, kind: str) -> dict:
        where = str(folder.relative_to(self.folder))
        index = [path for path in folder.iterdir() if path.name.endswith("index.md")]
        if len(index) != 1:
            raise Failure(f"{where}: a folder needs one index page")
        tags, body, sections = self.read(index[0])
        identifier = self.unique(self.page_id(folder), where)
        group = {"id": identifier, "class": {"rule": "rules", "recommendation": "recommendations"}.get(kind, "section"),
                 "title": re.sub(r"\s+", " ", sections[0]["title"]).strip()}
        if tags:
            group["props"] = [{"name": "tag", "ns": NS, "value": tag} for tag in tags]
        if parts := self.parts(identifier, sections, "overview"):
            group["parts"] = parts
        self.check(str(index[0].relative_to(self.folder)), body, group)
        groups, controls = [], []
        for child in sorted((path for path in folder.iterdir() if path != index[0]), key=order):
            made, is_group = self.node(child, kind)
            (groups if is_group else controls).append(made)
        if groups and controls:
            raise Failure(f"{where}: rules and folders or pages side by side, which an OSCAL group cannot hold")
        if groups:
            group["groups"] = groups
        if controls:
            group["controls"] = controls
        return group

    def node(self, path: Path, kind: str) -> tuple[dict, bool]:
        """A page is a control, and so is a rule with pages under it; another folder is a group."""
        if path.is_file():
            made = self.page(path, kind)
            # OSCAL lets a group hold groups or controls, not both: a page that is no rule is a group of its own.
            return made, made["class"] == "page"
        index = [child for child in path.iterdir() if child.name.endswith("index.md")]
        if len(index) == 1 and RULE.match(re.sub(r"\s+", " ", self.read(index[0])[2][0]["title"]).strip()):
            # A rule whose page has pages under it.
            return self.page(index[0], kind, sorted((child for child in path.iterdir() if child != index[0]), key=order)), False
        return self.group(path, kind), True

    @staticmethod
    def check(where: str, body: str, made: dict) -> None:
        """Every word of the page is in what was made of it, in the same order."""
        words: list[str] = []

        def walk(value: dict) -> None:
            for prop in value.get("props", []):
                if prop["name"] == "label":
                    words.extend(WORDS.findall(prop["value"]))
            words.extend(WORDS.findall(value.get("title", "")))
            words.extend(WORDS.findall(value.get("prose", "")))
            for part in value.get("parts", []):
                walk(part)

        walk(made)
        official = WORDS.findall(body)
        if official != words:
            raise Failure(f"{where}: the words differ: {difference(official, words)}")


def files_of(folder: Path) -> list[str]:
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file() and path.name != "source.json")


def build(name: str, facts: dict, folder: Path) -> dict:
    files = files_of(folder)
    if files != sorted(facts["sha256"]):
        raise Failure(f"the files of sources/{name} and of source.json differ: {sorted(set(files) ^ set(facts['sha256']))[:5]}")
    for file in files:
        verify(folder / file, facts["sha256"][file])
    reader = Reader(facts, folder)
    controls, groups = [], []
    for child in sorted((path for path in folder.iterdir() if path.name != "source.json"), key=order):
        kind = "rule" if re.search(r"(^|\.)rules$", child.name) else "recommendation" if re.search(r"(^|\.)recommendations$", child.name) else "page"
        made, is_group = reader.node(child, kind)
        (groups if is_group else controls).append(made)
    if not reader.rules:
        raise Failure("no rule was found")
    catalog = {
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
    }
    if controls:
        catalog["controls"] = controls
    catalog["groups"] = groups
    return {"catalog": catalog}


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Take the pages of the standard again from the commit that source.json names, and record their SHA-256."""
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", facts["repository"], work], check=True)
        subprocess.run(["git", "-C", work, "checkout", "--quiet", facts["commit"]], check=True)
        top = Path(work) / facts["folder"]
        for old in folder.iterdir():
            if old.name != "source.json":
                shutil.rmtree(old) if old.is_dir() else old.unlink()
        facts["sha256"] = {}
        for path in sorted(top.rglob("*.md")):
            relative = path.relative_to(top)
            if relative.parts[0] in facts.get("leave-out", []):
                continue
            (folder / relative).parent.mkdir(parents=True, exist_ok=True)
            content = path.read_bytes()
            (folder / relative).write_bytes(content)
            facts["sha256"][str(relative)] = sha256(content)


def every(value: dict, kind: str):
    for child in [*value.get("controls", []), *value.get("groups", [])]:
        if child.get("class") == kind:
            yield child
        yield from every(child, kind)


def level_of(control: dict) -> str:
    return next((prop["value"] for prop in control.get("props", []) if prop["name"] == "level"), "")


def deprecated(control: dict) -> bool:
    """A guideline that "becomes obsolete" is marked deprecated, and the label "deprecated" is added to the page."""
    return any(prop["name"] == "tag" and prop["value"] == "deprecated" for prop in control.get("props", []))


def summary(catalog: dict) -> str:
    rules = list(every(catalog["catalog"], "rule"))
    recommendations = list(every(catalog["catalog"], "recommendation"))
    pages = list(every(catalog["catalog"], "page"))
    levels = {level: sum(level_of(rule) == level for rule in rules) for level in ("L1", "L2", "L3")}
    return (f"rules {len(rules)} ({', '.join(f'{key} {value}' for key, value in levels.items())}, no level {len(rules) - sum(levels.values())}), "
            f"recommendations {len(recommendations)}, other pages {len(pages)}, word for word")


def profiles(name: str, facts: dict, catalog: dict) -> dict[str, dict]:
    """The conformance levels: "Software systems that have been validated as complying with all Level 1 rules are
    considered to be L1 conforming. Software systems can be assessed as L1, L2, or fully conforming"."""
    rules = list(every(catalog["catalog"], "rule"))
    wanted = {
        "l1-conforming": ("L1 conforming", "every rule of Level 1 (L1)", {"L1"}),
        "l2-conforming": ("L2 conforming", "every rule of Level 1 (L1) and Level 2 (L2)", {"L1", "L2"}),
        "fully-conforming": ("fully conforming", "every rule, of any level or none", None),
    }
    out = {}
    for key, (title, what, levels) in wanted.items():
        ids = [rule["id"] for rule in rules if (levels is None or level_of(rule) in levels) and not deprecated(rule)]
        out[f"{name}-{key}"] = {
            "profile": {
                "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}/{key}")),
                "metadata": {
                    "title": f"{facts['title']}, {title} — OSCAL Profile",
                    "last-modified": f"{facts['modified']}T00:00:00Z",
                    "version": facts["version"],
                    "oscal-version": "1.1.2",
                    "remarks": (f"The rules a system must comply with to be {title}: {what}, as the section Conformance Testing of the "
                                "standard says (\"Software systems can be assessed as L1, L2, or fully conforming\"); an L2 conforming "
                                "system also complies with the rules of L1, as the standard orders the levels by priority (\"implementing all "
                                "rules at a particular level before proceeding to the lower priority rules\"). Recommendations are not needed for conformance; rules marked deprecated, which the standard keeps only until they are moved out, are left out. Generated by tools/build.py."),
                },
                "imports": [{"href": f"../../catalogs/{name}/catalog.json", "include-controls": [{"with-ids": ids}]}],
            }
        }
    return out
