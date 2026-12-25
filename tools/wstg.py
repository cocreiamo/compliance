"""The OWASP Web Security Testing Guide, word for word, from its Markdown.

The table of contents of the guide (document/README.md) gives the pages and their order. Each chapter is a group;
in chapter 4 each category of tests is a group and each test case a control named after its identifier,
`wstg-info-02` for WSTG-INFO-02, with a part for each of its sections (Summary, Test Objectives, How to Test,
Remediation, Tools, References) and the headings inside them as parts of those; the introduction of a category, such
as 4.10.0, is a part of it. The pages of chapter 4 that the
table of contents numbers under a test case and that have no identifier of their own, such as 4.7.5.1 Testing for
Oracle, are controls inside it. Only the structure is added: every word of a page is in the catalog as many times as
in the page, every paragraph is in the page as it is, and the test cases agree with the checklist the project ships.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

from common import NS, Failure, sha256, verify
from markdown import check_identifiers, count, proses_of, sections_of, slug, token, unique_names, words_of

READS = ("wstg",)

TOC = "document/README.md"
CHECKLIST = "checklist/checklist.json"
ID_TABLE = re.compile(r"\A(# [^\n]+\n\n)\|ID\s*\|\n\|-+\|\n\|(WSTG-[A-Z]+-\d+)\s*\|\n")


def contents(text: str) -> list[tuple[str, str]]:
    """The pages that the table of contents links, in its order, with the number it gives them."""
    pages: list[tuple[str, str]] = []
    for line in text.split("\n"):
        link = re.match(r"#+ ((?:Appendix )?[\dA-Z.]+)\.? \[[^\]]*\]\(([^)#]+)(?:#[^)]*)?\)\s*$", line)
        if not link:
            continue
        page = "document/" + (link[2] + "README.md" if link[2].endswith("/") else link[2])
        if page not in (known for known, _ in pages):
            pages.append((page, link[1].rstrip(".")))
    return pages


def parts_of(sections: list[dict], prefix: str, unique, top_name=None) -> list[dict]:
    """The sections under a title as parts, each heading inside the one above it."""
    out: list[dict] = []
    stack: list[tuple[int, dict]] = []
    for section in sections:
        title = section["title"]
        # The depth of a heading only nests it under a shallower one.
        while stack and stack[-1][0] >= section["depth"]:
            stack.pop()
        if top_name:
            name = "subsection" if stack else top_name(title)
        else:
            name = "section"
        part: dict = {"id": f"{prefix}_{unique(token(slug(title)) or 'section')}", "name": name, "title": title}
        prose = "\n".join(section["lines"]).strip()
        if prose:
            part["prose"] = prose
        (stack[-1][1].setdefault("parts", []) if stack else out).append(part)
        stack.append((section["depth"], part))
    return out


def opening(found: list[dict], name: str) -> tuple[str, str, list[dict]]:
    """The title of a page, the text under it and its sections."""
    if "\n".join(found[0]["lines"]).strip() or len(found) < 2 or found[1]["depth"] != 1:
        raise Failure(f"{name}: the page does not start with its title")
    if any(section["depth"] == 1 for section in found[2:]):
        raise Failure(f"{name}: a second title")
    return found[1]["title"], "\n".join(found[1]["lines"]).strip(), found[2:]


def page_group(name: str, text: str, identifier: str, kind: str) -> dict:
    title, introduction, sections = opening(sections_of(text), name)
    group: dict = {"id": identifier, "class": kind, "title": title}
    unique = unique_names()
    parts = [{"id": f"{identifier}_{unique('intro')}", "name": "overview", "prose": introduction}] if introduction else []
    parts += parts_of(sections, identifier, unique)
    if parts:
        group["parts"] = parts
    return group


def test_control(name: str, text: str, identifier: str, label: str) -> dict:
    title, introduction, sections = opening(sections_of(text), name)
    control: dict = {"id": identifier, "class": "test-case", "title": title, "props": [{"name": "label", "value": label}]}
    unique = unique_names()
    parts = [{"id": f"{identifier}_{unique('intro')}", "name": "overview", "prose": introduction}] if introduction else []
    parts += parts_of(sections, identifier, unique, top_name=lambda heading: token(slug(heading)) or "section")
    if parts:
        control["parts"] = parts
    return control


def source_text(text: str) -> tuple[str, str | None]:
    """The page without the table that names its identifier, and the identifier."""
    match = ID_TABLE.match(text)
    if not match:
        return text, None
    return match[1] + text[match.end():], match[2]


def check_words(name: str, source: str, texts: list[str], proses: list[str]) -> None:
    """Every word of the page is in the catalog, as many times as in the page, and every paragraph is in the page."""
    def spaced(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip()

    whole = spaced(source)
    for paragraph in (spaced(each) for prose in proses for each in re.split(r"\n\s*\n", prose)):
        if paragraph not in whole:
            raise Failure(f"{name}: this paragraph is not in the source: {paragraph}")
    before, after = count(words_of(source)), count([word for text in texts for word in words_of(text)])
    changed = [word for word in dict.fromkeys([*before, *after]) if before.get(word) != after.get(word)]
    if changed:
        listed = ", ".join(f"{word} ({before.get(word, 0)} in the source, {after.get(word, 0)} in the catalog)" for word in changed[:20])
        raise Failure(f"{name}: lost or added: {listed}")


def texts_of(item: dict, deep: bool = False) -> list[str]:
    """The titles and texts of a group or control and its parts, and with deep also of what it holds."""
    def of_parts(parts: list[dict]) -> list[str]:
        return [text for part in parts for text in (part.get("title", ""), part.get("prose", ""), *of_parts(part.get("parts", [])))]

    out = [item["title"], *of_parts(item.get("parts", []))]
    if deep:
        for inner in (*item.get("groups", []), *item.get("controls", [])):
            out += texts_of(inner, True)
    return out


def own(item: dict) -> dict:
    """A group or control without what it holds: what one page gave."""
    return {key: value for key, value in item.items() if key not in ("groups", "controls")}


def convert(pages: list[tuple[str, str]], read) -> list[dict]:
    """The groups of the guide, from its pages in the order of the table of contents."""
    groups: list[dict] = []
    seen: set[str] = set()
    for page, number in pages:
        parts = page.split("/")
        text, identifier = source_text(read(page))
        name = "/".join(parts[1:])
        chapter = re.match(r"(\d+)-", parts[1])[1]
        if len(parts) == 3 and parts[2] == "README.md":
            # A chapter: 0 to 5, and 6, the appendices.
            item = page_group(name, text, "wstg-appendix" if chapter == "6" else f"wstg-ch{chapter}", "chapter")
            groups.append(item)
        elif len(parts) == 3:
            # A page of chapter 3 or an appendix.
            letter = re.match(r"Appendix ([A-F])$", number)
            identifier_of = f"wstg-appendix-{letter[1].lower()}" if letter else f"wstg-{number}"
            if chapter == "6" and (not groups or groups[-1]["id"] != "wstg-appendix"):
                raise Failure(f"{name}: an appendix before the page of the appendices")
            item = page_group(name, text, identifier_of, "appendix" if letter else "section")
            groups[-1].setdefault("groups", []).append(item)
        elif parts[3] == "README.md":
            # A category of tests in chapter 4.
            item = page_group(name, text, f"wstg-{number}", "category")
            groups[-1].setdefault("groups", []).append(item)
        elif identifier:
            item = test_control(name, text, identifier.lower(), identifier)
            groups[-1]["groups"][-1].setdefault("controls", []).append(item)
        elif re.fullmatch(r"4\.\d+\.0", number):
            # The introduction of a category, numbered 0.
            # A group may not hold both groups and controls: it is a part of its category, with its sections.
            item = page_group(name, text, f"wstg-{number}", "introduction")
            part = {"id": item["id"], "name": "introduction", "title": item["title"], **({"parts": item["parts"]} if "parts" in item else {})}
            groups[-1]["groups"][-1].setdefault("parts", []).append(part)
        else:
            # A page under a test case, such as 4.7.5.1, inside the test case it belongs to.
            parent = groups[-1]["groups"][-1].get("controls", [None])[-1]
            prefix = re.match(r"(\d+)\.(\d+)-", parts[3])
            if not parent or not prefix or not parent["id"].endswith(f"-{prefix[1]}") or not number.endswith(f".{int(prefix[1])}.{prefix[2]}"):
                raise Failure(f"{name}: a page with no identifier that belongs to no test case")
            item = test_control(name, text, f"{parent['id']}.{prefix[2]}", number)
            parent.setdefault("controls", []).append(item)
        if item["id"] in seen:
            raise Failure(f"{name}: {item['id']} is there twice")
        seen.add(item["id"])
        check_words(name, text, texts_of(own(item)), proses_of(own(item)))
    return groups


def test_cases(groups: list[dict]) -> list[dict]:
    out = []
    for group in groups:
        out += [control for control in group.get("controls", []) if re.fullmatch(r"WSTG-[A-Z]+-\d+", control["props"][0]["value"])]
        out += test_cases(group.get("groups", []))
    return out


def check_checklist(groups: list[dict], data: str, absent: list[str]) -> None:
    """The checklist that the project ships names each test case, its title and its objectives: they must agree."""
    tests = [test for category in json.loads(data)["categories"].values() for test in category["tests"]]
    controls = {control["props"][0]["value"]: control for control in test_cases(groups)}
    listed = []
    for test in tests:
        if test["name"] in absent:
            continue
        control = controls.get(test["id"])
        if not control or control["title"] != test["name"]:
            raise Failure(f"{test['id']} {test['name']!r} of the checklist is not a test case of the guide")
        listed.append(test["id"])
        objectives = next((part for part in control.get("parts", []) if part["name"] == "test-objectives"), {})
        wanted = words_of(" ".join(test["objectives"]))
        if wanted and words_of(objectives.get("prose", "")) != wanted:
            raise Failure(f"{test['id']}: its objectives differ from those of the checklist")
    if sorted(listed) != sorted(controls):
        raise Failure(f"test cases that the checklist does not list: {sorted(set(controls) - set(listed))}")


def build(name: str, facts: dict, folder: Path) -> dict:
    files = {str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file() and path.name != "source.json"}
    for file in sorted(files | set(facts["sha256"])):
        if file not in files:
            raise Failure(f"{file} is in source.json but not in sources/{name}")
        if file not in facts["sha256"]:
            raise Failure(f"{file} is in sources/{name} but not in source.json")
        verify(folder / file, facts["sha256"][file])
    pages = contents((folder / TOC).read_text(encoding="utf-8"))
    # The page of the appendices, which the table of contents does not link, stands before them.
    pages = [*(entry for entry in pages if not entry[0].startswith("document/6-")), *(tuple(entry) for entry in facts["extra-pages"]),
             *(entry for entry in pages if entry[0].startswith("document/6-"))]
    stored = {file for file in files if file.endswith(".md") and file != TOC}
    if stored != {page for page, _ in pages}:
        raise Failure(f"the pages differ from the table of contents: {sorted(stored ^ {page for page, _ in pages})}")
    groups = convert(pages, lambda page: (folder / page).read_text(encoding="utf-8"))
    check_checklist(groups, (folder / CHECKLIST).read_text(encoding="utf-8"), facts.get("not-in-guide", []))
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
    """Take again the table of contents, the pages it links and the checklist, at the commit source.json names."""
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", facts["repository"], work], check=True)
        subprocess.run(["git", "-C", work, "checkout", "--quiet", facts["commit"]], check=True)
        root = Path(work)
        pages = [page for page, _ in contents((root / TOC).read_text(encoding="utf-8"))] + [page for page, _ in facts["extra-pages"]]
        facts["sha256"] = {}
        for file in [TOC, CHECKLIST, *pages]:
            content = (root / file).read_bytes()
            (folder / file).parent.mkdir(parents=True, exist_ok=True)
            (folder / file).write_bytes(content)
            facts["sha256"][file] = sha256(content)


def summary(catalog: dict) -> str:
    groups = catalog["catalog"]["groups"]
    cases = test_cases(groups)
    inner = sum(len(control.get("controls", [])) for control in cases)
    return f"test cases {len(cases)}, pages under them {inner}, chapters {len(groups)}, word for word"
