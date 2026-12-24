"""Copies of OSCAL that others publish, kept in third_party/ as they are.

  python3 tools/third_party.py update   copy again with Copybara, at the commits that third_party/copy.bara.sky pins
  python3 tools/third_party.py check    copy into a temporary folder and fail if anything differs from third_party/
  python3 tools/third_party.py validate validate every catalog and profile with compliance-trestle
  python3 tools/third_party.py profiles resolve each profile with compliance-trestle, and fail if one does not resolve

nist-ssdf, nist-csf, nist-ai-rmf: NIST publishes SP 800-218, the CSF 2.0 and the Core of the AI RMF 1.0 as OSCAL; Copybara copies the catalog and the licence.
nist-sp800-53: NIST publishes SP 800-53 Rev. 5 as an OSCAL catalog and its baselines as OSCAL profiles; Copybara copies
them at the paths they have, since a profile names its catalog by a relative path, and the licence.
nist-sp800-63-4-conformance: NIST publishes the conformance criteria of SP 800-63-4 as an OSCAL catalog.
osps-baseline: the OpenSSF publishes the OSPS Baseline as YAML and a command that writes it as OSCAL; Copybara copies the
YAML and the licence into upstream/, and catalog.json is what that command, at the same commit, writes from them. The
command gives the catalog a new last-modified time and new UUIDs each time it runs, so check compares all the rest.

Needs Java 25 or later and Go. The Copybara release is pinned by its SHA-256; COPYBARA_JAR may name a copy of it.
"""

from __future__ import annotations

import filecmp
import hashlib
import json
import os
import re
import shutil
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


# The profiles in third_party/, and how many controls each one selects once resolved.
PROFILES = {
    "nist-sp800-53/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_LOW-baseline_profile.json": 149,
    "nist-sp800-53/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_MODERATE-baseline_profile.json": 287,
    "nist-sp800-53/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_HIGH-baseline_profile.json": 370,
    "nist-sp800-53/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_PRIVACY-baseline_profile.json": 96,
}


REV5 = "nist-sp800-53/nist.gov/SP800-53/rev5/json"
# The catalogs in third_party/, under the names they get in the workspace of trestle.
CATALOGS = {
    **{name: f"{name}/catalog.json" for name in ("nist-ssdf", "nist-csf", "nist-ai-rmf", "nist-sp800-63-4-conformance", "osps-baseline")},
    "nist-sp800-53": f"{REV5}/NIST_SP-800-53_rev5_catalog.json",
}


def validate() -> None:
    """trestle validates catalogs and profiles inside a workspace of its own, where each has the folder trestle expects."""
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["trestle", "init"], check=True, capture_output=True, cwd=work)
        for name, path in CATALOGS.items():
            (Path(work) / "catalogs" / name).mkdir()
            shutil.copy(FOLDER / path, Path(work) / "catalogs" / name / "catalog.json")
        for path in PROFILES:
            name = "nist-sp800-53-" + re.search(r"rev5_([A-Z]+)-baseline", path)[1].lower()
            (Path(work) / "profiles" / name).mkdir()
            shutil.copy(FOLDER / path, Path(work) / "profiles" / name / "profile.json")
        subprocess.run(["trestle", "validate", "--all"], check=True, cwd=work)


def profiles() -> None:
    """Resolve each profile with compliance-trestle. A profile names its catalog by a path relative to its own folder,
    which trestle reads from the folder it runs in."""
    from trestle.core.profile_resolver import ProfileResolver  # only this command needs trestle

    def count(controls) -> int:
        return sum(1 + count(control.controls or []) for control in controls)

    problems = []
    for path, expected in PROFILES.items():
        profile = FOLDER / path
        here = os.getcwd()
        try:
            os.chdir(profile.parent)
            catalog = ProfileResolver.get_resolved_profile_catalog(ROOT, profile)
        finally:
            os.chdir(here)
        found = count(catalog.controls or []) + sum(count(group.controls or []) for group in catalog.groups or [])
        if found != expected:
            problems.append(f"{path}: {found} controls once resolved, not {expected}")
        else:
            print(f"{path}: resolves to {found} controls")
    if problems:
        raise Failure("\n".join(problems))


def update() -> None:
    pins = origins()
    for workflow, folder in WORKFLOWS.items():
        copy(workflow, FOLDER / folder)
    url, ref = pins["osps-baseline"]
    (FOLDER / "osps-baseline" / "catalog.json").write_text(osps_catalog(FOLDER / "osps-baseline" / "upstream", url, ref), encoding="utf-8")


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
