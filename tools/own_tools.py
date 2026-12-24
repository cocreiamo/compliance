"""Run the tools of this repository for the catalogs of any project, with what the locks of this repository pin.

A project is cocreiamo/compliance itself, or a repository that includes mise-tasks/ of this one at a pinned commit
(README, "Catalogs kept elsewhere"). mise fetches this whole repository with the tasks, so mise.toml, mise.lock and
uv.lock are always beside this folder. Python, uv and pdftotext are installed from mise.lock here, each with its
checksum, and the Python packages from uv.lock here, each with its hashes: the project names none of them, and its own
mise.lock holds none. The platform finds and installs the three: its command `tool`, which every project inherits,
does for this repository what it does for the tools of the inherited commands.

The tasks start this file with whatever `python3` the computer has, so it uses only the standard library, as 3.9 has it.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]


class Failure(Exception):
    """Something the reader must correct, not a bug."""


def project() -> Path:
    """The project whose catalogs a task works on: the one `mise run` was started in."""
    return Path(os.environ.get("MISE_PROJECT_ROOT") or Path.cwd()).resolve()


def tool(program: str, source: str | None = None) -> str:
    """The path of a program of this repository, at the version its mise.lock records; installed first when it is not
    there yet. `source` is the tool that brings the program, as mise.toml here names it, when the two differ.

    The platform does it, with its command `tool`, which every project inherits: one mechanism for the tools of every
    repository that offers commands (cocreiamo/platform, inherited/README.md)."""
    command = ["mise", "run", "tool", str(TOOLS), program, *([source] if source else [])]
    try:
        # Its errors are shown as they come: they say what mise could not do, and where.
        asked = subprocess.run(command, cwd=project(), stdout=subprocess.PIPE, text=True)
    except FileNotFoundError:
        raise Failure("mise is not here: https://mise.jdx.dev/installing-mise.html") from None
    if asked.returncode != 0:
        raise Failure(f"{source or program}, a tool of cocreiamo/compliance in {TOOLS}, is not here: the reason is above")
    return asked.stdout.strip()


def needs_pdftotext(root: Path) -> bool:
    """Whether a catalog of the project is made from PDF: its source.json then names the version of pdftotext that read it."""
    return any("pdftotext" in json.loads(path.read_text(encoding="utf-8")) for path in sorted(root.glob("sources/*/source.json")))


def run(root: Path, script: str, *arguments: str) -> int:
    """Run a script of tools/ for the sources/ and catalogs/ of `root`, and return how it ended."""
    programs = [tool("python"), tool("uv")] + ([tool("pdftotext", "conda:poppler")] if needs_pdftotext(root) else [])
    python, uv = programs[0], programs[1]
    environment = {
        **os.environ,
        # The readers start pdftotext by its name.
        "PATH": os.pathsep.join([*(str(Path(program).parent) for program in programs), os.environ.get("PATH", "")]),
        # uv runs the Python that mise.lock pins, never one of its own or of the computer.
        "UV_PYTHON": python,
        "UV_PYTHON_PREFERENCE": "only-system",
        "UV_PYTHON_DOWNLOADS": "never",
    }
    # --locked: the packages of uv.lock, each with the hash of its file, and a failure when uv.lock is behind pyproject.toml.
    command = [uv, "run", "--project", str(TOOLS), "--locked", "python", str(TOOLS / "tools" / script), "--root", str(root), *arguments]
    return subprocess.run(command, cwd=root, env=environment).returncode
