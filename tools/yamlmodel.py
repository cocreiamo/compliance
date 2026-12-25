"""Standards that publish themselves as YAML data: OWASP MASVS and SAMM, the checks of OpenSSF Scorecard, and MITRE ATLAS.

Every value is read as the text it is (YAML would turn an answer "No" into false). Each text the publisher writes
for a reader is in the catalog, as it is; the build stops if a file has a field it does not know, so that nothing is
left out without a decision. Identifiers, colours, logos and order are structure, not text.

MASVS: a group for each control group, a control for each control, with its description.
SAMM: a group for each business function, practice and stream; a control for each activity, with its maturity level,
benefit, description and the question and quality criteria that assess it.
Scorecard: a control for each check, with its risk, tags and platforms as properties, its short text as statement,
its description as guidance and its remediation steps as items.
ATLAS: a group for each tactic, in the order of the matrix; a control for each technique, in the group of the first
tactic it achieves, with every tactic as a property, and its sub-techniques inside it; a group of mitigations, a control
for each, with a part for each technique it mitigates, which links to it. References are resources of the back matter.
Case studies, entities and software are not controls, and are left out.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import uuid
from pathlib import Path

import yaml

from common import NS, Failure, sha256, verify

READS = ("masvs", "samm", "scorecard", "atlas")


def load(content: bytes) -> dict:
    return yaml.load(content.decode("utf-8"), Loader=yaml.BaseLoader)


def known(name: str, value: dict, fields: set[str]) -> None:
    if extra := set(value) - fields:
        raise Failure(f"{name}: fields the reader does not know: {sorted(extra)}")


def part(identifier: str, name: str, prose: str, title: str = "") -> dict:
    out: dict = {"id": identifier, "name": name}
    if title:
        out["title"] = title
    out["prose"] = prose.strip()
    return out


def text(value) -> str:
    """A field that may be empty: YAML gives an empty string, or the word null."""
    return "" if value in (None, "", "null", "~") else str(value)


# ---- MASVS

def masvs(facts: dict, folder: Path) -> list[dict]:
    data = load(verify(folder / facts["file"], facts["sha256"][facts["file"]]))
    known("MASVS", data, {"metadata", "groups"})
    if data["metadata"].get("version") != facts["version"]:
        raise Failure(f"the data says version {data['metadata'].get('version')}, source.json {facts['version']}")
    groups = []
    for group in data["groups"]:
        known(group["id"], group, {"id", "index", "title", "description", "controls"})
        identifier = group["id"].lower()
        controls = []
        for control in group["controls"]:
            known(control["id"], control, {"id", "statement", "description"})
            cid = control["id"].lower()
            controls.append({
                "id": cid, "class": "control", "title": control["id"],
                "props": [{"name": "label", "value": control["id"]}],
                "parts": [part(f"{cid}_smt", "statement", control["statement"]), part(f"{cid}_gdn", "guidance", control["description"])],
            })
        groups.append({
            "id": identifier, "class": "group", "title": f"{group['id']}: {group['title']}",
            "parts": [part(f"{identifier}_ovw", "overview", group["description"])], "controls": controls,
        })
    return groups


# ---- OpenSSF Scorecard

def scorecard(facts: dict, folder: Path) -> list[dict]:
    data = load(verify(folder / facts["file"], facts["sha256"][facts["file"]]))
    known("checks.yaml", data, {"checks"})
    controls = []
    for name, check in data["checks"].items():
        known(name, check, {"risk", "tags", "repos", "short", "description", "remediation"})
        cid = f"scorecard-{name.lower()}"
        controls.append({
            "id": cid, "class": "check", "title": name,
            "props": [{"name": "label", "value": name}, {"name": "risk", "ns": NS, "value": check["risk"]},
                      {"name": "tags", "ns": NS, "value": check["tags"]}, {"name": "repos", "ns": NS, "value": check["repos"]}],
            "parts": [
                part(f"{cid}_smt", "statement", check["short"]),
                part(f"{cid}_gdn", "guidance", check["description"]),
                {"id": f"{cid}_rem", "name": "remediation", "parts": [
                    part(f"{cid}_rem.{index}", "item", step) for index, step in enumerate(check["remediation"], 1)]},
            ],
        })
    return [{"id": "scorecard-checks", "class": "group", "title": "Checks", "controls": controls}]


# ---- MITRE ATLAS

ATLAS_FIELDS = {
    "tactics": {"name", "description", "references", "created-date", "modified-date", "id", "uuid", "object-type", "attack-reference"},
    "techniques": {"name", "description", "references", "created-date", "modified-date", "platforms", "attack-reference", "id", "maturity",
                   "uuid", "object-type"},
    "mitigations": {"name", "description", "references", "created-date", "modified-date", "lifecycle-phases", "categories", "id", "uuid",
                    "object-type", "attack-reference"},
}
# Relationships of tactics, techniques and mitigations; the others are those of case studies, entities and software.
ATLAS_RELATIONSHIPS = {"achieves", "specializes", "mitigates", "sequences"}
ATLAS_LEFT_OUT = {"employs", "uses", "attributed-to", "reported-by", "implements"}


def atlas_id(identifier: str) -> str:
    return identifier.lower()  # AML.T0000.001 -> aml.t0000.001


def atlas_reference(reference: dict) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/atlas-reference/{reference['url']}#{reference['title']}"))


def atlas_common(value: dict, cid: str, resources: dict) -> tuple[list[dict], list[dict]]:
    """The label, the ATT&CK reference and the references of a tactic, technique or mitigation."""
    props = [{"name": "label", "value": value["id"]}]
    links = []
    if "attack-reference" in value:
        known(value["id"], value["attack-reference"], {"id", "url"})
        props.append({"name": "attack-reference", "ns": NS, "value": value["attack-reference"]["id"]})
        links.append({"href": value["attack-reference"]["url"], "rel": "related"})
    for reference in value["references"]:
        known(value["id"], reference, {"id", "title", "url"})
        resource = atlas_reference(reference)
        resources.setdefault(resource, {"uuid": resource, "title": reference["title"].strip(), "rlinks": [{"href": reference["url"]}]})
        links.append({"href": f"#{resource}", "rel": "reference", "text": reference["id"]})
    return props, links


def atlas(facts: dict, folder: Path) -> tuple[list[dict], list[dict]]:
    data = load(verify(folder / facts["file"], facts["sha256"][facts["file"]]))
    known(facts["file"], data, {"format-version", "collection", "matrix", "tactics", "techniques", "mitigations", "case-studies", "entities",
                                "software", "relationships"})
    if data["format-version"] != facts["format-version"] or data["collection"]["version"] != facts["version"]:
        raise Failure(f"the data says format {data['format-version']}, version {data['collection']['version']}; "
                      f"source.json {facts['format-version']}, {facts['version']}")
    for kind, fields in ATLAS_FIELDS.items():
        for identifier, value in data[kind].items():
            known(identifier, value, fields)
    relations: dict[str, dict[str, list[dict]]] = {}
    for source, kinds in data["relationships"].items():
        if extra := set(kinds) - ATLAS_RELATIONSHIPS - ATLAS_LEFT_OUT:
            raise Failure(f"{source}: relationships the reader does not know: {sorted(extra)}")
        relations[source] = kinds
    tactics = [each["target"] for each in sorted(relations[data["matrix"]["id"]]["sequences"], key=lambda each: int(each["position"]))]
    if set(tactics) != set(data["tactics"]):
        raise Failure("the matrix does not sequence every tactic")
    achieves = {name: [each["target"] for each in relations.get(name, {}).get("achieves", [])] for name in data["techniques"]}
    parent = {name: relations[name]["specializes"][0]["target"] for name in data["techniques"] if "specializes" in relations.get(name, {})}
    resources: dict[str, dict] = {}

    def technique(name: str) -> dict:
        value = data["techniques"][name]
        cid = atlas_id(name)
        if not achieves[name]:
            raise Failure(f"{name}: achieves no tactic")
        props, links = atlas_common(value, cid, resources)
        props += [{"name": "tactic", "ns": NS, "value": tactic} for tactic in sorted(achieves[name], key=tactics.index)]
        props.append({"name": "maturity", "ns": NS, "value": value["maturity"]})
        props += [{"name": "platform", "ns": NS, "value": platform} for platform in value["platforms"]]
        out = {"id": cid, "class": "sub-technique" if name in parent else "technique", "title": value["name"].strip(), "props": props}
        if links:
            out["links"] = links
        out["parts"] = [part(f"{cid}_smt", "statement", value["description"])]
        if children := [child for child in data["techniques"] if parent.get(child) == name]:
            out["controls"] = [technique(child) for child in children]
        return out

    placed: dict[str, list[dict]] = {tactic: [] for tactic in tactics}
    for name in data["techniques"]:
        if name not in parent:
            placed[min(achieves[name], key=tactics.index)].append(technique(name))
    groups = []
    for tactic in tactics:
        value = data["tactics"][tactic]
        gid = atlas_id(tactic)
        props, links = atlas_common(value, gid, resources)
        group = {"id": gid, "class": "tactic", "title": value["name"].strip(), "props": props}
        if links:
            group["links"] = links
        group["parts"] = [part(f"{gid}_ovw", "overview", value["description"])]
        group["controls"] = placed[tactic]
        groups.append(group)
    mitigations = []
    for name, value in data["mitigations"].items():
        cid = atlas_id(name)
        props, links = atlas_common(value, cid, resources)
        props += [{"name": "category", "ns": NS, "value": category} for category in value["categories"]]
        props += [{"name": "lifecycle-phase", "ns": NS, "value": phase} for phase in value["lifecycle-phases"]]
        parts = [part(f"{cid}_smt", "statement", value["description"])]
        for each in relations.get(name, {}).get("mitigates", []):
            known(name, each, {"source", "target", "relationship-type", "description"})
            if each["target"] not in data["techniques"]:
                raise Failure(f"{name}: mitigates {each['target']}, which is not a technique")
            target = atlas_id(each["target"])
            parts.append({**part(f"{cid}_mit.{target}", "mitigates", each["description"]), "links": [{"href": f"#{target}", "rel": "mitigates"}]})
        mitigation = {"id": cid, "class": "mitigation", "title": value["name"].strip(), "props": props}
        if links:
            mitigation["links"] = links
        mitigation["parts"] = parts
        mitigations.append(mitigation)
    groups.append({"id": "atlas-mitigations", "class": "mitigations", "title": "Mitigations", "controls": mitigations})
    return groups, list(resources.values())


def atlas_check(facts: dict, folder: Path, groups: list[dict], resources: list[dict]) -> None:
    """Every name, description and reference title of a tactic, technique and mitigation, and every description of
    what a mitigation does for a technique, is in the catalog as it is, and each as many times."""
    data = load((folder / facts["file"]).read_bytes())
    official = []
    for kind in ATLAS_FIELDS:
        for value in data[kind].values():
            official += [value["name"].strip(), value["description"].strip()]
    for kinds in data["relationships"].values():
        official += [each["description"].strip() for each in kinds.get("mitigates", [])]
    ours = []

    def visit(value) -> None:
        if isinstance(value, dict):
            ours.extend(value[key] for key in ("title", "prose") if key in value and value.get("class") != "mitigations")
            for inner in value.get("parts", []) + value.get("controls", []):
                visit(inner)
        else:
            for inner in value:
                visit(inner)

    visit(groups)
    if sorted(official) != sorted(ours):
        missing = sorted(set(official) - set(ours))[:3] or sorted(set(ours) - set(official))[:3]
        raise Failure(f"{facts['file']}: the texts of the catalog are not those of the source: {missing}")
    titles = {reference["title"].strip() for kind in ATLAS_FIELDS for value in data[kind].values() for reference in value["references"]}
    if titles != {resource["title"] for resource in resources}:
        raise Failure(f"{facts['file']}: the references of the catalog are not those of the source")


# ---- SAMM

SAMM_FIELDS = {
    "business_functions": {"model", "id", "name", "description", "color", "logo", "order", "type"},
    "security_practices": {"function", "id", "name", "shortName", "shortDescription", "longDescription", "order", "assignee", "progress", "type"},
    "streams": {"practice", "id", "name", "letter", "description", "order", "type"},
    "activities": {"stream", "level", "id", "title", "benefit", "shortDescription", "longDescription", "results", "metrics", "costs",
                   "personnel", "notes", "relatedActivities", "type"},
    "practice_levels": {"practice", "maturityLevel", "id", "objective", "type"},
    "questions": {"activity", "answerSet", "id", "text", "order", "quality", "type"},
    "answer_sets": {"id", "values", "type"},
    "maturity_levels": {"id", "number", "description", "type"},
}
# Fields an activity has that hold text when they are not empty, and the name of their part.
SAMM_OPTIONAL = {"results": "results", "metrics": "metrics", "costs": "costs", "personnel": "personnel", "notes": "notes"}


def samm(facts: dict, folder: Path) -> list[dict]:
    model: dict[str, dict[str, dict]] = {kind: {} for kind in SAMM_FIELDS}
    for file, digest in facts["sha256"].items():
        kind, name = file.split("/", 1) if "/" in file else ("", file)
        if kind not in model:
            raise Failure(f"{file}: not a file of the model")
        value = load(verify(folder / file, digest))
        known(file, value, SAMM_FIELDS[kind])
        model[kind][name.removesuffix(".yml")] = value
    by_id = {kind: {value["id"]: (name, value) for name, value in files.items()} for kind, files in model.items()}
    levels = {value["id"]: value["number"] for value in model["maturity_levels"].values()}
    questions = {value["activity"]: value for value in model["questions"].values()}
    groups = [{
        "id": "samm-maturity-levels", "class": "maturity-levels", "title": "Maturity levels",
        "parts": [{**part(f"samm-maturity-level-{value['number']}", "overview", value["description"], f"Maturity level {value['number']}"),
                   "props": [{"name": "maturity-level", "ns": NS, "value": value["number"]}]}
                  for value in sorted(model["maturity_levels"].values(), key=lambda value: int(value["number"]))],
    }]
    for _, function in sorted(model["business_functions"].items(), key=lambda item: int(item[1]["order"])):
        fid = f"samm-{function['name'].lower()}"
        practices = []
        for pname, practice in sorted(((n, p) for n, p in model["security_practices"].items() if p["function"] == function["id"]),
                                      key=lambda item: int(item[1]["order"])):
            code = "-".join(pname.split("-")[:1] + [practice["shortName"]])  # D-SA
            pid = f"samm-{code.lower()}"
            parts = [part(f"{pid}_smt", "overview", practice["shortDescription"]), part(f"{pid}_dsc", "description", practice["longDescription"])]
            for _, level in sorted(((n, v) for n, v in model["practice_levels"].items() if v["practice"] == practice["id"]),
                                   key=lambda item: levels[item[1]["maturityLevel"]]):
                number = levels[level["maturityLevel"]]
                parts.append({**part(f"{pid}_obj{number}", "objective", level["objective"]), "props": [{"name": "maturity-level", "ns": NS, "value": number}]})
            streams = []
            for sname, stream in sorted(((n, s) for n, s in model["streams"].items() if s["practice"] == practice["id"]),
                                        key=lambda item: int(item[1]["order"])):
                sid = f"samm-{sname.lower()}"
                controls = []
                for aname, activity in sorted(((n, a) for n, a in model["activities"].items() if a["stream"] == stream["id"]),
                                              key=lambda item: item[0]):
                    controls.append(samm_activity(aname, activity, by_id, questions.get(activity["id"])))
                streams.append({
                    "id": sid, "class": "stream", "title": f"{stream['letter']}: {stream['name']}",
                    "props": [{"name": "label", "value": sname}],
                    "parts": [part(f"{sid}_ovw", "overview", stream["description"])], "controls": controls,
                })
            practices.append({"id": pid, "class": "practice", "title": practice["name"], "props": [{"name": "label", "value": code}],
                              "parts": parts, "groups": streams})
        groups.append({"id": fid, "class": "business-function", "title": function["name"],
                       "parts": [part(f"{fid}_ovw", "overview", function["description"])], "groups": practices})
    used = {question["id"] for question in questions.values()}
    if len(used) != len(model["questions"]) or len(questions) != len(model["activities"]):
        raise Failure("each activity must have one question, and each question one activity")
    return groups


def samm_activity(name: str, activity: dict, by_id: dict, question: dict | None) -> dict:
    aid = f"samm-{name.lower()}"
    level_name, level = by_id["practice_levels"][activity["level"]]
    number = by_id["maturity_levels"][level["maturityLevel"]][1]["number"]
    parts = [
        part(f"{aid}_smt", "statement", activity["shortDescription"]),
        part(f"{aid}_ben", "benefit", activity["benefit"]),
        part(f"{aid}_gdn", "guidance", activity["longDescription"]),
    ]
    for field, part_name in SAMM_OPTIONAL.items():
        value = activity.get(field)
        if isinstance(value, list):
            parts.append({"id": f"{aid}_{field}", "name": part_name, "parts": [
                {"id": f"{aid}_{field}.{index}", "name": "item", "prose": str(each).strip()} for index, each in enumerate(value, 1)]})
        elif text(value):
            parts.append(part(f"{aid}_{field}", part_name, text(value)))
    links = []
    related = activity.get("relatedActivities")
    for guid in related if isinstance(related, list) else []:
        if guid not in by_id["activities"]:
            raise Failure(f"{name}: a related activity that is not in the model: {guid}")
        links.append({"href": f"#samm-{by_id['activities'][guid][0].lower()}", "rel": "related"})
    if question is None:
        raise Failure(f"{name}: no question")
    answers = by_id["answer_sets"][question["answerSet"]][1]["values"]
    assessment = {
        "id": f"{aid}_asm", "name": "assessment-objective", "prose": question["text"].strip(),
        "parts": [
            *({"id": f"{aid}_asm.q{index}", "name": "quality-criterion", "prose": criterion.strip()} for index, criterion in enumerate(question["quality"], 1)),
            *({"id": f"{aid}_asm.a{index}", "name": "answer", "props": [{"name": "value", "ns": NS, "value": answer["value"]}],
               "prose": answer["text"].strip()} for index, answer in enumerate(answers, 1)),
        ],
    }
    parts.append(assessment)
    out = {
        "id": aid, "class": "activity", "title": activity["title"].strip(),
        "props": [{"name": "label", "value": name}, {"name": "maturity-level", "ns": NS, "value": number}],
    }
    if links:
        out["links"] = links
    out["parts"] = parts
    return out


# Fields that are structure, not text for a reader: identifiers, links between files, order, colours, logos, the
# owner and progress of the project's own work.
STRUCTURE = {"id", "index", "model", "color", "logo", "order", "type", "function", "practice", "stream", "level", "maturityLevel",
             "answerSet", "activity", "assignee", "progress", "number", "weight", "value", "version", "relatedActivities"}


def texts(value, key: str = "") -> list[str]:
    if isinstance(value, dict):
        return [each for inner_key, inner in value.items() for each in texts(inner, inner_key)]
    if isinstance(value, list):
        return [each for inner in value for each in texts(inner, key)]
    if key in STRUCTURE or key == "metadata" or not text(value):
        return []
    return [text(value).strip()]


def check(facts: dict, folder: Path, groups: list[dict]) -> None:
    """Every text of the source is in the catalog as it is."""
    ours = set()

    def visit(value) -> None:
        if isinstance(value, dict):
            for key, inner in value.items():
                if key in ("title", "prose") or (key == "value" and isinstance(inner, str)):
                    ours.add(inner)
                visit(inner)
        elif isinstance(value, list):
            for inner in value:
                visit(inner)

    visit(groups)
    for file in facts["sha256"]:
        data = load((folder / file).read_bytes())
        if facts["kind"] == "masvs":
            data = data["groups"]
        elif facts["kind"] == "scorecard":
            data = data["checks"]
        missing = [each for each in texts(data) if each not in ours and not any(each in title for title in ours)]
        if missing:
            raise Failure(f"{file}: text not in the catalog: {missing[:3]}")


def build(name: str, facts: dict, folder: Path) -> dict:
    resources = []
    if facts["kind"] == "atlas":
        groups, resources = atlas(facts, folder)
        atlas_check(facts, folder, groups, resources)
    else:
        groups = {"masvs": masvs, "samm": samm, "scorecard": scorecard}[facts["kind"]](facts, folder)
        check(facts, folder, groups)
    catalog = {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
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
    if resources:
        catalog["catalog"]["back-matter"] = {"resources": resources}
    return catalog


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Take the files again from the release or commit that source.json names, and record their SHA-256."""
    if facts["kind"] in ("masvs", "scorecard", "atlas"):
        content = subprocess.run(["curl", "-sSL", "--max-time", "120", facts["download"]], check=True, capture_output=True).stdout
        (folder / facts["file"]).write_bytes(content)
        facts["sha256"][facts["file"]] = sha256(content)
        return
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", facts["repository"], work], check=True)
        subprocess.run(["git", "-C", work, "checkout", "--quiet", facts["commit"]], check=True)
        for file in facts["sha256"]:
            content = (Path(work) / facts["folder"] / file).read_bytes()
            (folder / file).parent.mkdir(parents=True, exist_ok=True)
            (folder / file).write_bytes(content)
            facts["sha256"][file] = sha256(content)


def every(groups: list[dict]) -> list[dict]:
    out = []
    for group in groups:
        out += group.get("controls", [])
        out += every(group.get("groups", []))
    return out


def summary(catalog: dict) -> str:
    controls = every(catalog["catalog"]["groups"])
    if any(control["class"] == "technique" for control in controls):
        count = {kind: 0 for kind in ("technique", "sub-technique", "mitigation")}
        for control in controls:
            count[control["class"]] += 1
            for inner in control.get("controls", []):
                count[inner["class"]] += 1
        tactics = sum(group["class"] == "tactic" for group in catalog["catalog"]["groups"])
        return (f"tactics {tactics}, techniques {count['technique']}, sub-techniques {count['sub-technique']}, "
                f"mitigations {count['mitigation']}, word for word")
    kind = {"control": "controls", "check": "checks"}.get(controls[0]["class"] if controls else "", "activities")
    return f"{kind} {len(controls)}, word for word"
