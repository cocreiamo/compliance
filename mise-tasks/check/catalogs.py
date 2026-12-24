#!/usr/bin/env python3
#MISE description="Every catalog is what its sources give, word for word, and valid OSCAL by the schemas of NIST"
"""Checks the sources/ and catalogs/ of the project it runs in, with the tools of the repository this file is in:
cocreiamo/compliance itself, or another repository that includes this folder of tasks at a pinned commit (README,
"Catalogs kept elsewhere"). The Python packages are those of uv.lock here and the OSCAL schemas those of third_party/oscal/
here, whichever project is checked.

It is in Python, not in TypeScript as the tasks of the platform: CodeQL starts a job for each language it finds.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2]
PROJECT = Path(os.environ.get("MISE_PROJECT_ROOT") or Path.cwd())


def fail(message: str) -> None:
    """End the task with one line that says what to correct, which GitHub shows on the run."""
    sys.exit(f"::error::{message}" if os.environ.get("GITHUB_ACTIONS") else message)


def locked(what: str, *command: str) -> None:
    """Run a command with the Python packages that uv.lock pins, in the project."""
    try:
        status = subprocess.run(["uv", "run", "--project", str(TOOLS), "--locked", *command], cwd=PROJECT).returncode
    except FileNotFoundError:
        fail("uv is not here: `mise install` brings it")
    if status != 0:
        fail(f"check:catalogs: {what} failed, see above")


# A reader of PDF stops when pdftotext is not the version its source.json names; without pdftotext it could not say so.
versions = {json.loads(path.read_text(encoding="utf-8")).get("pdftotext") for path in PROJECT.glob("sources/*/source.json")} - {None}
if versions and not shutil.which("pdftotext"):
    fail(f"pdftotext is not here, and catalogs made from PDF need its version {', '.join(sorted(versions))}: "
         '`mise install` brings it where mise.toml has "conda:poppler"')

locked("tools/build.py check", "python", str(TOOLS / "tools/build.py"), "--root", str(PROJECT), "check")
locked("tools/oscal.py", "python", str(TOOLS / "tools/oscal.py"), "--root", str(PROJECT))
