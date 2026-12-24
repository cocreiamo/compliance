#!/usr/bin/env python3
#MISE description="Every catalog is what its sources give, word for word, and valid OSCAL by the schemas of NIST"
"""Checks the sources/ and catalogs/ of the project it runs in, with the tools of the repository this file is in:
cocreiamo/compliance itself, or another repository that includes this folder of tasks at a pinned commit (README,
"Catalogs kept elsewhere"). The tools, the Python packages and the OSCAL schemas are those that this repository pins,
whichever project is checked: tools/own_tools.py brings them.

It is in Python, not in TypeScript as the tasks of the platform: CodeQL starts a job for each language it finds.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import own_tools  # noqa: E402


def main() -> None:
    root = own_tools.project()
    # A repository just made from its template: tools/oscal.py fails when it finds nothing, so that a check of nothing
    # is never taken for a pass, and here there is nothing to lose yet.
    if not any(path for pattern in ("sources/*/source.json", "catalogs/*/catalog.json", "profiles/*/profile.json") for path in root.glob(pattern)):
        print(f"no catalog in {root} yet: nothing to check")
        return
    try:
        for what, script, arguments in (("tools/build.py check", "build.py", ["check"]), ("tools/oscal.py", "oscal.py", [])):
            if own_tools.run(root, script, *arguments) != 0:
                raise own_tools.Failure(f"check:catalogs: {what} failed, see above")
    except own_tools.Failure as failure:
        # One line that says what to correct, which GitHub shows on the run.
        sys.exit(f"::error::{failure}" if os.environ.get("GITHUB_ACTIONS") else str(failure))


if __name__ == "__main__":
    main()
