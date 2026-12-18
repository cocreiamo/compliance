# third_party

Catalogs that their authors already publish as OSCAL, or as data from which their own tool writes OSCAL. They are
kept here as they are, not converted by this repository; the catalogs in `catalogs/` are the ones it converts.

| Folder | What | From |
| --- | --- | --- |
| `nist-ssdf/` | NIST SP 800-218, Secure Software Development Framework (SSDF) 1.1, as OSCAL | `nist.gov/SP800-218/ver1/json/NIST_SP800-218_ver1_catalog.json` and `LICENSE.md` of [usnistgov/oscal-content](https://github.com/usnistgov/oscal-content), release v1.6.0 |
| `osps-baseline/upstream/` | The OpenSSF Open Source Project Security (OSPS) Baseline, as YAML | `baseline/` and `LICENSE` of [ossf/security-baseline](https://github.com/ossf/security-baseline), release v2026.08.28 |
| `osps-baseline/catalog.json` | The OSPS Baseline as OSCAL | written by the project's own command, `go run . oscal` in `cmd/` at the same commit, from the YAML in `upstream/` |

[Copybara](https://github.com/google/copybara) makes the copies, at the commits that [`copy.bara.sky`](copy.bara.sky)
pins. To update, change a commit there and run `python3 tools/third_party.py update`; CI runs
`python3 tools/third_party.py check`, which copies and writes again and fails if anything differs. It needs Java 25
and Go.

The OSPS command gives the catalog the time it runs as `last-modified` and new UUIDs each time, so the check compares
all the rest. It writes `devel` as the version even at a release: that is what the command does.

NIST's material is in the public domain in the United States and dedicated to it elsewhere under CC0 1.0; the OSPS
Baseline is under the Apache License 2.0.
