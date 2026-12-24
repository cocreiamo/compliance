#!/usr/bin/env python3
#MISE description="Fetch the official texts of a catalog, or generate catalogs from them: mise run catalog fetch <id>, mise run catalog build [<id>]"
"""Passes its words to tools/build.py for the sources/ and catalogs/ of the project it runs in, with the tools that
this repository pins, as check:catalogs does. So a repository that keeps its catalogs elsewhere builds them with the
same tools that check them.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import own_tools  # noqa: E402


def main() -> None:
    try:
        sys.exit(own_tools.run(own_tools.project(), "build.py", *sys.argv[1:]))
    except own_tools.Failure as failure:
        sys.exit(str(failure))


if __name__ == "__main__":
    main()
