"""A specification published as a JSON Schema, such as CycloneDX: its words are the titles and descriptions of its fields.

A control for the document itself and one for each definition. Each field is a part with its title and description;
what the schema asks of it (type, format, pattern, the values it allows, default, limits, required, deprecated) are
properties, the description of each allowed value a part, each example a part, and a reference to a definition a link.
The build stops if the schema uses a keyword the reader does not know, and checks that every title, description and
comment of the schema is in the catalog.
"""

from __future__ import annotations

import json
import re
import subprocess
import uuid
from collections import Counter
from pathlib import Path

from common import NS, Failure, sha256, verify

READS = ("json-schema",)

KNOWN = {"$schema", "$id", "$comment", "$ref", "title", "description", "type", "format", "pattern", "enum", "meta:enum", "default",
         "examples", "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems", "uniqueItems", "required",
         "additionalProperties", "properties", "items", "oneOf", "anyOf", "allOf", "not", "if", "then", "else", "deprecated", "definitions", "const"}
CONSTRAINTS = ("format", "pattern", "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems", "uniqueItems")


def ident(text: str) -> str:
    return re.sub(r"[^\w.-]", "_", text)


def value(each) -> str:
    return each if isinstance(each, str) else json.dumps(each, ensure_ascii=False)


class Reader:
    def __init__(self, prefix: str):
        self.prefix = prefix

    def definition_id(self, name: str) -> str:
        return f"{self.prefix}-{ident(name)}"

    def describe(self, identifier: str, schema: dict, required: bool = False) -> tuple[list[dict], list[dict], list[dict], str]:
        """The properties, parts and links of a schema, and its description."""
        if unknown := set(schema) - KNOWN:
            raise Failure(f"{identifier}: keywords the reader does not know: {sorted(unknown)}")
        props, parts, links = [], [], []
        kind = schema.get("type")
        if kind:
            props.append({"name": "type", "ns": NS, "value": " | ".join(kind) if isinstance(kind, list) else kind})
        if required:
            props.append({"name": "required", "ns": NS, "value": "true"})
        if schema.get("deprecated"):
            props.append({"name": "deprecated", "ns": NS, "value": "true"})
        for key in CONSTRAINTS:
            if key in schema:
                props.append({"name": ident(key), "ns": NS, "value": value(schema[key])})
        if "default" in schema:
            props.append({"name": "default", "ns": NS, "value": value(schema["default"])})
        if "const" in schema:
            props.append({"name": "const", "ns": NS, "value": value(schema["const"])})
        if "additionalProperties" in schema and isinstance(schema["additionalProperties"], bool):
            props.append({"name": "additional-properties", "ns": NS, "value": value(schema["additionalProperties"])})
        meanings = schema.get("meta:enum", {})
        if extra := set(meanings) - set(schema.get("enum", [])):
            raise Failure(f"{identifier}: meta:enum describes values that enum does not allow: {sorted(extra)}")
        for index, allowed in enumerate(schema.get("enum", []), 1):
            if allowed in meanings:
                parts.append({"id": f"{identifier}.v{index}", "name": "allowed-value", "title": value(allowed), "prose": meanings[allowed]})
            else:
                props.append({"name": "allowed-value", "ns": NS, "value": value(allowed)})
        if "$ref" in schema:
            target = schema["$ref"]
            if not target.startswith("#/definitions/"):
                props.append({"name": "schema-reference", "ns": NS, "value": target})
            else:
                links.append({"href": f"#{self.definition_id(target.removeprefix('#/definitions/'))}", "rel": "reference"})
        if "$comment" in schema:
            parts.append({"id": f"{identifier}.comment", "name": "comment", "prose": schema["$comment"]})
        for index, example in enumerate(schema.get("examples", []), 1):
            parts.append({"id": f"{identifier}.ex{index}", "name": "example", "prose": value(example)})
        needed = set(schema.get("required", []))
        for name, inner in schema.get("properties", {}).items():
            parts.append(self.field(f"{identifier}.{ident(name)}", name, inner, name in needed))
        if extra := needed - set(schema.get("properties", {})):
            # A list of required fields that the schema does not define here, such as in a branch of oneOf.
            props += [{"name": "required-field", "ns": NS, "value": name} for name in sorted(extra)]
        if isinstance(schema.get("items"), dict):
            parts.append(self.field(f"{identifier}.items", "items", schema["items"], False, "items"))
        if isinstance(schema.get("additionalProperties"), dict):
            parts.append(self.field(f"{identifier}.additional", "additionalProperties", schema["additionalProperties"], False, "additional-properties"))
        for keyword in ("not", "if", "then", "else"):
            if isinstance(schema.get(keyword), dict):
                parts.append(self.field(f"{identifier}.{keyword}", keyword, schema[keyword], False, keyword))
        for keyword in ("oneOf", "anyOf", "allOf"):
            for index, inner in enumerate(schema.get(keyword, []), 1):
                parts.append(self.field(f"{identifier}.{keyword}{index}", f"{keyword} {index}", inner, False, ident(keyword).lower()))
        return props, parts, links, schema.get("description", "")

    def field(self, identifier: str, name: str, schema: dict, required: bool, part_name: str = "field") -> dict:
        props, parts, links, prose = self.describe(identifier, schema, required)
        out: dict = {"id": identifier, "name": part_name, "title": schema.get("title", name),
                     "props": [{"name": "label", "value": name}, *props]}
        if links:
            out["links"] = links
        if prose:
            out["prose"] = prose
        if parts:
            out["parts"] = parts
        return out

    def control(self, identifier: str, name: str, schema: dict, kind: str) -> dict:
        props, parts, links, prose = self.describe(identifier, schema)
        out: dict = {"id": identifier, "class": kind, "title": schema.get("title", name), "props": [{"name": "label", "value": name}, *props]}
        if links:
            out["links"] = links
        statement = [{"id": f"{identifier}_smt", "name": "statement", "prose": prose}] if prose else []
        if statement or parts:
            out["parts"] = statement + parts
        return out


def texts_of_schema(schema) -> Counter:
    found: Counter = Counter()
    if isinstance(schema, dict):
        for key, inner in schema.items():
            if key in ("title", "description", "$comment") and isinstance(inner, str):
                found[inner] += 1
            elif key == "meta:enum":
                found.update(inner.values())
            elif key not in ("properties", "definitions"):
                found += texts_of_schema(inner)
            if key in ("properties", "definitions"):
                for each in inner.values():
                    found += texts_of_schema(each)
    elif isinstance(schema, list):
        for inner in schema:
            found += texts_of_schema(inner)
    return found


def texts_of_catalog(value) -> Counter:
    found: Counter = Counter()
    if isinstance(value, dict):
        for key in ("title", "prose"):
            if isinstance(value.get(key), str):
                found[value[key]] += 1
        for inner in value.values():
            if isinstance(inner, (dict, list)):
                found += texts_of_catalog(inner)
    elif isinstance(value, list):
        for inner in value:
            found += texts_of_catalog(inner)
    return found


def build(name: str, facts: dict, folder: Path) -> dict:
    schema = json.loads(verify(folder / facts["file"], facts["sha256"][facts["file"]]))
    reader = Reader(facts["prefix"])
    document = {key: inner for key, inner in schema.items() if key != "definitions"}
    groups = [
        {"id": f"{facts['prefix']}-document", "class": "document", "title": "The document",
         "controls": [reader.control(f"{facts['prefix']}-document-root", facts["root"], document, "document")]},
        {"id": f"{facts['prefix']}-definitions", "class": "definitions", "title": "Definitions",
         "controls": [reader.control(reader.definition_id(key), key, inner, "definition") for key, inner in schema.get("definitions", {}).items()]},
    ]
    missing = texts_of_schema(schema) - texts_of_catalog(groups)
    del missing[""]  # an empty description has no words to keep
    if missing:
        raise Failure(f"texts of the schema not in the catalog: {list(missing)[:3]}")
    return {
        "catalog": {
            "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{NS}/{name}")),
            "metadata": {
                "title": f"{facts['title']} — OSCAL Catalog",
                "last-modified": f"{facts['modified']}T00:00:00Z",
                "version": facts["version"],
                "oscal-version": "1.1.2",
                "props": [
                    {"name": "source-commit", "ns": NS, "value": facts["commit"]},
                    *({"name": "source-sha256", "ns": NS, "value": digest, "remarks": file} for file, digest in facts["sha256"].items()),
                ],
                "links": [{"href": facts["url"], "rel": "canonical"}, {"href": facts["licence"], "rel": "license"}],
                "remarks": facts["remarks"],
            },
            "groups": groups,
        }
    }


def fetch(name: str, facts: dict, folder: Path) -> None:
    """Take the schema again from the commit that source.json names, and record its SHA-256."""
    url = f"https://raw.githubusercontent.com/{facts['repository_name']}/{facts['commit']}/{facts['path']}"
    content = subprocess.run(["curl", "-sSfL", "--max-time", "120", url], check=True, capture_output=True).stdout
    (folder / facts["file"]).write_bytes(content)
    facts["sha256"][facts["file"]] = sha256(content)


def summary(catalog: dict) -> str:
    groups = catalog["catalog"]["groups"]

    def fields(parts: list[dict]) -> int:
        return sum((part["name"] == "field") + fields(part.get("parts", [])) for part in parts)

    count = sum(fields(control.get("parts", [])) for group in groups for control in group["controls"])
    return f"definitions {len(groups[1]['controls'])}, fields {count}, word for word"
