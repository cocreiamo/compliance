#!/usr/bin/env python3
"""Hold the counts of today that may only fall to the numbers of ceilings.yaml, or fail.

    python3 tools/ceilings.py check

Each count is a debt that the plan of #76 pays off, one adapter or one budget at a time:

    outside-touches   places outside adapters/ and tests/ that start a program or reach the network: an import of
                      subprocess, socket, urllib.request, http.client and the like, an import of download or
                      at_commit from common.py (the two doors of today), a call of os.system, os.popen, os.exec* or
                      os.spawn*
    bare-numbers      numbers of the environment written bare: a number given as timeout=, and a constant at the top
                      of a module whose name says a time, a size or a count of tries (TIME_LIMIT, WAIT_SECONDS ...)

A count above its ceiling fails with what to do and every place. A count below it fails too, asking for the lower
number in the same change, so that what was paid off cannot come back. It reads the code as Python reads it, with
ast, so a comment or a string is not counted. It stops a mistake, not somebody who hides a call from it: an import
by importlib is not seen.

No linter runs here, and a rule of one would count only imports: this reads the imports as the platform does.
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
from pathlib import Path

import yaml

from common import Failure

ROOT = Path(__file__).resolve().parents[1]
FILE = "ceilings.yaml"

COUNTED = {
    "outside-touches": (
        "places that start a program or reach the network outside adapters/",
        "use an adapter of adapters/<system>/, or start one there with its port, its fake and one suite of tests on both (#76)",
    ),
    "bare-numbers": (
        "numbers of the environment written bare (a number given as timeout=, a constant named for a time, a size or tries)",
        "reuse a number that exists. A new one becomes a budget with its measure (#76): until then, make room by taking one away",
    ),
}

# The modules that start a program or reach the network. A module counts with the modules inside it.
OUTSIDE = ("subprocess", "socket", "ssl", "urllib.request", "http.client", "http.server", "ftplib", "smtplib", "requests", "httpx", "urllib3", "aiohttp")
# What tools/common.py offers that reaches the network or starts git: a caller of it is a place too.
DOORS = {"common": {"download", "at_commit"}}
STARTS = re.compile(r"^(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*)$")
NAMED_FOR_THE_ENVIRONMENT = re.compile(r"^[A-Z][A-Z0-9_]*_(?:LIMIT|TIMEOUT|SECONDS|MINUTES|HOURS|DAYS|BYTES|SIZE|TRIES|RETRIES|ATTEMPTS)$")


def reaches_outside(module: str) -> bool:
    return any(module == name or module.startswith(f"{name}.") for name in OUTSIDE)


def is_number(node: ast.AST) -> bool:
    """A number, or arithmetic of numbers only: 300, 5 * 60."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (int, float)) and not isinstance(node.value, bool)
    if isinstance(node, ast.BinOp):
        return is_number(node.left) and is_number(node.right)
    return isinstance(node, ast.UnaryOp) and is_number(node.operand)


def outside_touches(path: str, text: str) -> list[str]:
    """The places of one module that start a program or reach the network, as path:line."""
    found = []
    for node in ast.walk(ast.parse(text, filename=path)):
        if isinstance(node, ast.Import):
            found += [node.lineno for alias in node.names if reaches_outside(alias.name)]
        elif isinstance(node, ast.ImportFrom) and node.module is not None and node.level == 0:
            if reaches_outside(node.module) or any(reaches_outside(f"{node.module}.{alias.name}") for alias in node.names):
                found.append(node.lineno)
            elif node.module in DOORS and any(alias.name in DOORS[node.module] for alias in node.names):
                found.append(node.lineno)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            if node.func.value.id == "os" and STARTS.match(node.func.attr):
                found.append(node.lineno)
    return [f"{path}:{line}" for line in sorted(found)]


def bare_numbers(path: str, text: str) -> list[str]:
    """The numbers of the environment that one module writes bare, as path:line and what."""
    tree = ast.parse(text, filename=path)
    found = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and is_number(node.value):
            found += [(node.lineno, target.id) for target in node.targets if isinstance(target, ast.Name) and NAMED_FOR_THE_ENVIRONMENT.match(target.id)]
        elif isinstance(node, ast.AnnAssign) and node.value is not None and is_number(node.value) and isinstance(node.target, ast.Name) and NAMED_FOR_THE_ENVIRONMENT.match(node.target.id):
            found.append((node.lineno, node.target.id))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            found += [(node.lineno, f"timeout={ast.unparse(keyword.value)}") for keyword in node.keywords if keyword.arg == "timeout" and is_number(keyword.value)]
    return [f"{path}:{line}: {what}" for line, what in sorted(found)]


def counted(files: dict[str, str]) -> dict[str, list[str]]:
    """Every place of each count, in the modules given by path; tests and adapters are not counted."""
    ours = {path: text for path, text in sorted(files.items()) if path.endswith(".py") and not path.startswith(("tests/", "adapters/")) and "/adapters/" not in path}
    return {
        "outside-touches": [place for path, text in ours.items() for place in outside_touches(path, text)],
        "bare-numbers": [place for path, text in ours.items() for place in bare_numbers(path, text)],
    }


def read_ceilings(text: str) -> dict[str, int]:
    """The numbers of ceilings.yaml; it fails when a name is missing or unknown, or a number is not a whole number."""
    read = yaml.safe_load(text)
    if not isinstance(read, dict):
        raise Failure(f"{FILE} is not a map of names to numbers")
    wrong = [f'{FILE} names "{name}", which nothing counts: the names are {", ".join(COUNTED)}' for name in read if name not in COUNTED]
    wrong += [f'{FILE} has no ceiling for "{name}": write the count of today' for name in COUNTED if name not in read]
    wrong += [f'{FILE} gives "{name}" a ceiling that is not a whole number' for name, value in read.items() if isinstance(value, bool) or not isinstance(value, int) or value < 0]
    if wrong:
        raise Failure("\n".join(wrong))
    return read


def against_ceilings(found: dict[str, list[str]], ceilings: dict[str, int]) -> list[str]:
    """Where a count is not its ceiling: above, what to do and every place; below, the line to write. Equal: nothing."""
    said = []
    for name, (what, instead) in COUNTED.items():
        count, ceiling = len(found[name]), ceilings[name]
        if count > ceiling:
            said += [f"{name}: {count} {what}, and the ceiling of {FILE} is {ceiling}: it does not rise. Instead, {instead}. The places:", *(f"  {place}" for place in found[name])]
        elif count < ceiling:
            said.append(f"{name}: {count}, below the ceiling of {ceiling}: write `{name}: {count}` in {FILE}, in this change, so that it cannot rise again")
    return said


def tracked(root: Path) -> dict[str, str]:
    """The Python files of the repository that git knows or would add, with their text."""
    listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "*.py"], cwd=root, capture_output=True, text=True, check=True).stdout
    files = {path: (root / path).read_text(encoding="utf-8") for path in listed.split("\0") if path and (root / path).is_file()}
    if not files:
        raise Failure("git lists no Python file: the counts of ceilings.yaml are not known")
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check"])
    parser.parse_args()
    try:
        said = against_ceilings(counted(tracked(ROOT)), read_ceilings((ROOT / FILE).read_text(encoding="utf-8")))
        if said:
            raise Failure("\n".join(said))
    except Failure as failure:
        raise SystemExit(f"FAIL: {failure}") from None


if __name__ == "__main__":
    main()
