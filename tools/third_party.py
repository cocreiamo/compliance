"""Copies of OSCAL that others publish, kept in third_party/ as they are.

  python3 tools/third_party.py update   copy again with Copybara, at the commits that third_party/copy.bara.sky pins
  python3 tools/third_party.py check    copy into a temporary folder and fail if anything differs from third_party/
  python3 tools/third_party.py validate fail if a catalog or a profile is not valid OSCAL, as tools/oscal.py checks it
  python3 tools/third_party.py profiles fail if a profile selects a control its catalog does not have

nist-ssdf, nist-csf, nist-ai-rmf: NIST publishes SP 800-218, the CSF 2.0 and the Core of the AI RMF 1.0 as OSCAL; Copybara copies the catalog and the licence.
nist-sp800-53: NIST publishes SP 800-53 Rev. 5 as an OSCAL catalog and its baselines as OSCAL profiles; Copybara copies
them at the paths they have, since a profile names its catalog by a relative path, and the licence.
nist-sp800-63-4-conformance: NIST publishes the conformance criteria of SP 800-63-4 as an OSCAL catalog.
osps-baseline: the OpenSSF publishes the OSPS Baseline as YAML and a command that writes it as OSCAL; Copybara copies the
YAML and the licence into upstream/, and catalog.json is what that command, at the same commit, writes from them. The
command gives the catalog a new last-modified time and new UUIDs each time it runs, so check compares all the rest.
oscal: NIST publishes the JSON Schemas of OSCAL as files of each release of usnistgov/OSCAL, in no branch that Copybara
could copy. They are downloaded, each pinned by its SHA-256, for every version of OSCAL that a catalog or profile
declares, here or in a repository that uses these tools; check compares the kept files with those SHA-256 and
downloads nothing.

Needs Java 25 or later and Go. The Copybara release is pinned by its SHA-256; COPYBARA_JAR may name a copy of it.
"""

from __future__ import annotations

import filecmp
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "third_party"
CONFIG = FOLDER / "copy.bara.sky"
COPYBARA = "v20261214"
COPYBARA_URL = f"https://github.com/google/copybara/releases/download/{COPYBARA}/copybara_deploy.jar"
COPYBARA_SHA256 = "422baf6aa14bfe1196e3ba6d66a01c9a0f4f9e9a7a2fd6b2027f46cee9e10b9a"
# Where Copybara writes each workflow, inside third_party/.
WORKFLOWS = {
    "nist-ssdf": "nist-ssdf",
    "nist-sp800-53": "nist-sp800-53",
    "nist-csf": "nist-csf",
    "nist-ai-rmf": "nist-ai-rmf",
    "nist-sp800-63-4-conformance": "nist-sp800-63-4-conformance",
    "osps-baseline": "osps-baseline/upstream",
}
# The JSON Schemas of OSCAL: the files of each release, and the licence of the repository at the commit of the latest.
OSCAL = "https://github.com/usnistgov/OSCAL/releases/download/v{version}/{name}"
OSCAL_LICENCE = "https://raw.githubusercontent.com/usnistgov/OSCAL/e061961c7702afeabffdf5e59894d35e748dade1/LICENSE.md"  # v1.2.3
SCHEMAS = {
    "LICENSE.md": "63407ac41abc46911bc9759fc0c19fd0ba7f66c59bb6746e51d85e2f2f3244b1",
    "1.0.1/oscal_catalog_schema.json": "622b96ca950656d56ea184b080929a6a079d49db50011d7f2c362b268b962d42",
    "1.0.1/oscal_profile_schema.json": "4efd7cc88e8eb77896574dc23404df20ae623b8c2c0b11927559f707fe0ca33a",
    "1.1.1/oscal_catalog_schema.json": "90fb059843026fcc99d38dfd1102ea4bc12d0f43a443ba79aa7d6ce3df6a9100",
    "1.1.1/oscal_profile_schema.json": "067c7da65da2a90017d9f42a81d4a9d73d1dba56990e2a0bf86c438dc167e241",
    "1.1.2/oscal_catalog_schema.json": "5b069afa4f4ecc38d59914dab56098566d4247d3578a2123c030c80d36fc5104",
    "1.1.2/oscal_profile_schema.json": "c910ea1a852e9d4ccfb7f6a8d0898b0cd4f137e48f88886412a083c8d87d540a",
    "1.1.3/oscal_catalog_schema.json": "5e120afbd14c480a9498ab6388857ef32b3b880e458525e966ff7c7f59333d90",
    "1.1.3/oscal_profile_schema.json": "d14c99b4bc48cb1ef370cd27a78c23e04bab847e737e11f478b37714db30851b",
    "1.2.2/oscal_catalog_schema.json": "fdc559f5dff6848b1ebbe1898a69cc08263479f7c796e2f056412059e7489d0c",
    "1.2.2/oscal_profile_schema.json": "04329bd68032f48825f712f79576b3fd00e129e59d3597beb56ed72c17277f66",
    "1.2.3/oscal_catalog_schema.json": "ab95836e9e8dfeb6fde80007f6cc76fa3192f595d427c751a3f3923c3f474fc2",
    "1.2.3/oscal_profile_schema.json": "7c5ff5a92683b6a80ce6a3474dea04e0ea8680a4ecb60702ffa08ebfc677e6cb",
}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class Failure(Exception):
    pass


def jar() -> Path:
    given = os.environ.get("COPYBARA_JAR")
    path = Path(given) if given else Path(tempfile.gettempdir()) / f"copybara-{COPYBARA}.jar"
    if not path.exists():
        with urllib.request.urlopen(COPYBARA_URL, timeout=300) as response:
            path.write_bytes(response.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != COPYBARA_SHA256:
        raise Failure(f"{path} is not Copybara {COPYBARA}: its SHA-256 differs")
    return path


def origins() -> dict[str, tuple[str, str]]:
    """The repository and commit of each workflow, as copy.bara.sky names them."""
    text = CONFIG.read_text(encoding="utf-8")
    found = dict(
        (name, (url, ref))
        for name, url, ref in re.findall(r'name = "([^"]+)",.*?git\.origin\(url = "([^"]+)", ref = "([0-9a-f]{40})"\)', text, re.S)
    )
    if set(found) != set(WORKFLOWS):
        raise Failure(f"copy.bara.sky and this tool name different workflows: {sorted(found)} and {sorted(WORKFLOWS)}")
    return found


def elsewhere() -> dict[str, str]:
    """The environment without what ties git to one repository. A git hook, such as the check before a push, sets
    GIT_DIR, and with it git would fetch and check out in this repository instead of the folder it is given."""
    local = subprocess.run(["git", "rev-parse", "--local-env-vars"], check=True, capture_output=True, text=True).stdout.split()
    return {name: value for name, value in os.environ.items() if name not in local}


def copy(workflow: str, target: Path) -> None:
    subprocess.run(
        [os.environ.get("JAVA", "java"), "-jar", str(jar()), "migrate", str(CONFIG), workflow, "--folder-dir", str(target), "--force"],
        check=True, capture_output=True, cwd=tempfile.gettempdir(), env=elsewhere(),
    )


def osps_catalog(upstream: Path, url: str, ref: str) -> str:
    """What the OSPS Baseline's own command writes as OSCAL from the copied YAML, with its code at the same commit."""
    env = elsewhere()
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["git", "init", "--quiet", work], check=True, env=env)
        subprocess.run(["git", "-C", work, "fetch", "--quiet", "--depth", "1", url, ref], check=True, env=env)
        subprocess.run(["git", "-C", work, "checkout", "--quiet", "FETCH_HEAD"], check=True, env=env)
        result = subprocess.run(
            [os.environ.get("GO", "go"), "run", ".", "oscal", "-b", str((upstream / "baseline").resolve())],
            check=True, capture_output=True, text=True, cwd=Path(work) / "cmd", env={**env, "TZ": "UTC"},
        )
    return result.stdout


def comparable(text: str) -> str:
    """The catalog without what changes each time the command runs: its last-modified time and the values of its UUIDs."""
    catalog = json.loads(text)
    catalog["catalog"]["metadata"].pop("last-modified", None)
    seen: dict[str, str] = {}
    flat = json.dumps(catalog, sort_keys=True, indent=1)
    return UUID.sub(lambda match: seen.setdefault(match[0], f"uuid-{len(seen) + 1}"), flat)


def same_tree(left: Path, right: Path) -> list[str]:
    files = lambda root: sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())  # noqa: E731
    ours, theirs = files(left), files(right)
    different = sorted(set(ours) ^ set(theirs))
    different += [f for f in set(ours) & set(theirs) if not filecmp.cmp(left / f, right / f, shallow=False)]
    return different


def schema_url(name: str) -> str:
    version, _, file = name.partition("/")
    return OSCAL.format(version=version, name=file) if file else OSCAL_LICENCE


def fetch_schemas() -> None:
    """Download each file of third_party/oscal/ and keep it only if it has the SHA-256 pinned here."""
    for name, sha256 in SCHEMAS.items():
        with urllib.request.urlopen(schema_url(name), timeout=300) as response:
            content = response.read()
        if hashlib.sha256(content).hexdigest() != sha256:
            raise Failure(f"oscal: {schema_url(name)} does not have the SHA-256 that SCHEMAS pins for {name}")
        (FOLDER / "oscal" / name).parent.mkdir(parents=True, exist_ok=True)
        (FOLDER / "oscal" / name).write_bytes(content)


def changed_schemas(folder: Path) -> list[str]:
    """The files of a folder of schemas that are not what SCHEMAS pins: missing, added or with another SHA-256."""
    kept = {str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file()}
    different = kept ^ set(SCHEMAS)
    different |= {name for name in kept & set(SCHEMAS) if hashlib.sha256((folder / name).read_bytes()).hexdigest() != SCHEMAS[name]}
    return sorted(different)


# The profiles in third_party/, and how many controls each one selects.
PROFILES = {
    "nist-sp800-53/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_LOW-baseline_profile.json": 149,
    "nist-sp800-53/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_MODERATE-baseline_profile.json": 287,
    "nist-sp800-53/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_HIGH-baseline_profile.json": 370,
    "nist-sp800-53/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_PRIVACY-baseline_profile.json": 96,
}


def copied() -> list[Path]:
    """Every catalog and profile in third_party/: the JSON files of its folders, but the schemas. What stands in
    third_party/ itself is ours and no copy: rights.json, which says the licence of each folder."""
    return sorted(path for path in FOLDER.rglob("*.json") if FOLDER / "oscal" not in path.parents and path.parent != FOLDER)


def validate() -> None:
    import oscal  # only this command needs jsonschema

    paths = copied()
    if found := oscal.check(paths, ROOT):
        raise Failure("\n".join(found))
    print(f"third_party: {len(paths)} catalogs and profiles are valid OSCAL")


def control_ids(node: dict) -> list[str]:
    """The id of every control of a catalog or a group, with the controls inside controls."""
    inside = [*node.get("groups", []), *node.get("controls", [])]
    return [control["id"] for control in node.get("controls", [])] + [found for child in inside for found in control_ids(child)]


def imported(profile: Path, document: dict, href: str) -> Path:
    """The catalog an import names: a path relative to the profile, or a resource of its back matter that gives one."""
    if href.startswith("#"):
        resources = [resource for resource in document.get("back-matter", {}).get("resources", []) if resource["uuid"] == href[1:]]
        links = [link["href"] for resource in resources for link in resource.get("rlinks", []) if link.get("media-type") == "application/oscal.catalog+json"]
        if len(links) != 1:
            raise Failure(f"{profile.name}: the import {href} is not one resource of the back matter with one catalog in JSON")
        href = links[0]
    catalog = profile.parent / href
    if not catalog.is_file():
        raise Failure(f"{profile.name}: imports {href}, and there is no such file")
    return catalog


def selected(profile: Path) -> set[str]:
    """The controls a profile selects. It reads the one form the profiles here have: each import names a catalog in a
    file and lists its controls by id, and the profile changes nothing in them. Any other profile is refused, not guessed."""
    document = json.loads(profile.read_text(encoding="utf-8"))["profile"]
    if "modify" in document:
        raise Failure(f"{profile.name}: changes the controls it selects (modify), which this tool does not resolve")
    found: set[str] = set()
    for one in document["imports"]:
        selections = one.get("include-controls", [])
        if set(one) != {"href", "include-controls"} or any(set(selection) != {"with-ids"} for selection in selections):
            raise Failure(f"{profile.name}: an import does more than list controls by id (include-controls, with-ids), which this tool does not resolve")
        wanted = {control for selection in selections for control in selection["with-ids"]}
        catalog = imported(profile, document, one["href"])
        if missing := wanted - set(control_ids(json.loads(catalog.read_text(encoding="utf-8"))["catalog"])):
            raise Failure(f"{profile.name}: selects controls that {catalog.name} does not have: {', '.join(sorted(missing))}")
        found |= wanted
    return found


def profiles() -> None:
    """Each profile selects only controls that its catalog has, and as many as its publisher says."""
    kept = {str(path.relative_to(FOLDER)) for path in copied() if "profile" in json.loads(path.read_text(encoding="utf-8"))}
    if kept != set(PROFILES):
        raise Failure(f"third_party/ and PROFILES in this tool name different profiles: {sorted(kept ^ set(PROFILES))}")
    problems = []
    for path, expected in PROFILES.items():
        found = len(selected(FOLDER / path))
        if found != expected:
            problems.append(f"{path}: selects {found} controls, not {expected}")
        else:
            print(f"{path}: selects {found} controls, all in its catalog")
    if problems:
        raise Failure("\n".join(problems))


def update() -> None:
    pins = origins()
    for workflow, folder in WORKFLOWS.items():
        copy(workflow, FOLDER / folder)
    url, ref = pins["osps-baseline"]
    (FOLDER / "osps-baseline" / "catalog.json").write_text(osps_catalog(FOLDER / "osps-baseline" / "upstream", url, ref), encoding="utf-8")
    fetch_schemas()


def check() -> None:
    pins = origins()
    problems = []
    with tempfile.TemporaryDirectory() as work:
        for workflow, folder in WORKFLOWS.items():
            copy(workflow, Path(work) / workflow)
            if different := same_tree(FOLDER / folder, Path(work) / workflow):
                problems.append(f"{workflow}: differs from the copy at its pinned commit: {different[:5]}")
        url, ref = pins["osps-baseline"]
        made = osps_catalog(Path(work) / "osps-baseline", url, ref)
        kept = (FOLDER / "osps-baseline" / "catalog.json").read_text(encoding="utf-8")
        if comparable(made) != comparable(kept):
            problems.append("osps-baseline: catalog.json is not what the OSPS command writes from the copied YAML")
    if different := changed_schemas(FOLDER / "oscal"):
        problems.append(f"oscal: not the files that SCHEMAS pins, run update: {different[:5]}")
    if problems:
        raise Failure("\n".join(problems))
    print("third_party: the same as its sources")


if __name__ == "__main__":
    try:
        {"update": update, "check": check, "validate": validate, "profiles": profiles}[sys.argv[1] if len(sys.argv) > 1 else ""]()
    except (KeyError, IndexError):
        sys.exit(__doc__)
    except (Failure, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", "") or ""
        sys.exit(f"FAIL: {error}\n{detail if isinstance(detail, str) else detail.decode('utf-8', 'replace')}"[:4000])
