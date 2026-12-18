#!/usr/bin/env python3
"""Turn official texts into OSCAL catalogs, word for word.

    python3 tools/build.py fetch gdpr     # download the official texts of a catalog into its sources/
    python3 tools/build.py build          # generate every catalog from its sources/
    python3 tools/build.py check          # fail if a source or a catalog was changed alone
    python3 tools/build.py --root ../other build   # the same for the sources/ and catalogs/ of another folder

Each catalog has a folder in sources/ whose source.json says what kind of text it is, which official files
it uses and their SHA-256. The kind chooses the reader: eurlex.py for European laws, acn.py for the basic security measures of the Italian ACN, normattiva.py for Italian laws, gazzetta.py for acts of the Gazzetta Ufficiale that Normattiva does not carry, rfc.py for RFCs, rfctext.py for RFCs older than their XML, markdown.py for ASVS, SCVS, AISVS, SLSA, AIP, CloudEvents, OpenFeature, other specifications in Markdown and the CLI Guidelines, wcag.py for WCAG, bikeshed.py for W3C specifications made with Bikeshed, respec.py for those made with ReSpec, zalando.py for the Zalando API guidelines, oasis.py for OASIS specifications made in Word, yamlmodel.py for MASVS, SAMM, the OpenSSF Scorecard checks and MITRE ATLAS, spdxmodel.py for the SPDX 3 model, jsonspec.py for specifications published as a JSON Schema (CycloneDX), opengroup.py for The Open Group's HTML pages, openchain.py for the OpenChain specifications, pdfclauses.py for standards published only as PDF, with numbered clauses, nistpages.py for NIST publications on pages.nist.gov, nistai.py for NIST AI publications in PDF laid out as the Generative AI Profile, wstg.py for the OWASP Web Security Testing Guide, oscalarchive.py for catalogs their authors publish as OSCAL inside an archive.
A reader that has profiles() also gives the official profiles, written to profiles/<id>/profile.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import acn
import bikeshed
import eurlex
import gazzetta
import markdown
import nistai
import nistpages
import normattiva
import oasis
import rfc
import respec
import rfctext
import seicert
import wcag
import jsonspec
import openchain
import oscalarchive
import opengroup
import pdfclauses
import spdxmodel
import yamlmodel
import wstg
import zalando
from common import Failure, write

ROOT = Path(__file__).resolve().parents[1]
READERS = {"wstg": wstg, "acn-misure": acn, "eur-lex": eurlex, "normattiva": normattiva, "gazzetta": gazzetta, "rfc": rfc, "rfc-text": rfctext, "asvs": markdown, "slsa": markdown, "aip": markdown, "cloudevents": markdown, "spec-markdown": markdown, "clig": markdown, "openfeature": markdown, "scvs": markdown, "aisvs": markdown, "oasis-word": oasis, "wcag": wcag, "zalando": zalando, "bikeshed": bikeshed, "respec": respec, "masvs": yamlmodel, "samm": yamlmodel, "scorecard": yamlmodel, "atlas": yamlmodel, "spdx-model": spdxmodel, "json-schema": jsonspec, "opengroup": opengroup, "pdf-clauses": pdfclauses, "openchain": openchain, "nist-pages": nistpages, "nist-ai-pdf": nistai, "oscal-archive": oscalarchive, "sei-cert": seicert}


def catalogs(root: Path) -> dict[str, Path]:
    return {path.parent.name: path for path in sorted((root / "sources").glob("*/source.json"))}


def run(root: Path, command: str, wanted: list[str]) -> list[str]:
    """Do one command for the wanted catalogs, or for all of them. Returns one line for each catalog."""
    known = catalogs(root)
    if unknown := set(wanted) - set(known):
        raise Failure(f"no such catalog: {', '.join(sorted(unknown))}")
    report = []
    for name in wanted or known:
        register = known[name]
        facts = json.loads(register.read_text(encoding="utf-8"))
        if facts.get("kind") not in READERS:
            raise Failure(f"{name}: unknown kind {facts.get('kind')!r} in source.json")
        reader = READERS[facts["kind"]]
        target = root / "catalogs" / name / "catalog.json"
        if command == "fetch":
            reader.fetch(name, facts, register.parent)
            register.write_text(write(facts), encoding="utf-8")
            report.append(f"{name}: saved, now run build")
            continue
        try:
            catalog = reader.build(name, facts, register.parent)
        except Failure as failure:
            raise Failure(f"{name}: {failure}") from None
        outputs = {target: catalog}
        if hasattr(reader, "profiles"):
            for profile, content in reader.profiles(name, facts, catalog).items():
                outputs[root / "profiles" / profile / "profile.json"] = content
        for path, content in outputs.items():
            if command == "build":
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(write(content), encoding="utf-8")
            elif not path.exists() or path.read_text(encoding="utf-8") != write(content):
                what = "the catalog" if path == target else f"the profile {path.parent.name}"
                raise Failure(f"{name}: {what} is not what the source gives, run build")
        report.append(f"{name}: {reader.summary(catalog)}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["fetch", "build", "check"])
    parser.add_argument("catalog", nargs="*", help="folders of sources/; all of them if none is given")
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="the folder that holds sources/ and catalogs/: by default this repository; another one may use these tools too")
    arguments = parser.parse_args()
    try:
        print("\n".join(run(arguments.root.resolve(), arguments.command, arguments.catalog)))
    except Failure as failure:
        raise SystemExit(f"FAIL: {failure}") from None


if __name__ == "__main__":
    main()
