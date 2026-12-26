# third_party

Catalogs that their authors already publish as OSCAL, or as data from which their own tool writes OSCAL, and the JSON
Schemas of OSCAL itself. They are kept here as they are, not converted by this repository; the catalogs in `catalogs/`
are the ones it converts.

| Folder | What | From |
| --- | --- | --- |
| `nist-ssdf/` | NIST SP 800-218, Secure Software Development Framework (SSDF) 1.1, as OSCAL | `nist.gov/SP800-218/ver1/json/NIST_SP800-218_ver1_catalog.json` and `LICENSE.md` of [usnistgov/oscal-content](https://github.com/usnistgov/oscal-content), release v1.6.0 |
| `nist-sp800-53/` | NIST SP 800-53 Rev. 5.2.0, Security and Privacy Controls, with the assessment procedures of SP 800-53A Rev. 5.2.0 in the same catalog; and the baselines of SP 800-53B, LOW, MODERATE, HIGH and PRIVACY, as profiles | `nist.gov/SP800-53/rev5/json/`: the catalog, the four `*-baseline_profile.json`, and `LICENSE.md` of [usnistgov/oscal-content](https://github.com/usnistgov/oscal-content), release v1.6.0, at the same paths, since each profile names the catalog by a relative path |
| `nist-csf/` | The NIST Cybersecurity Framework (CSF) 2.0, as OSCAL | `nist.gov/CSF/v2.0/json/NIST_CSF_v2.0_catalog.json` and `LICENSE.md` of [usnistgov/oscal-content](https://github.com/usnistgov/oscal-content), release v1.6.0 |
| `nist-ai-rmf/` | NIST AI 100-1, Artificial Intelligence Risk Management Framework (AI RMF 1.0): its Core, the functions, categories and subcategories, as OSCAL | `nist.gov/AI100-1/ver1/json/NIST_AI-RMF_v1_catalog.json` and `LICENSE.md` of [usnistgov/oscal-content](https://github.com/usnistgov/oscal-content), release v1.6.0 |
| `nist-sp800-63-4-conformance/` | The conformance criteria of NIST SP 800-63-4, Digital Identity Guidelines, version 0.1: the SHALL statements of its four volumes (SP 800-63, 63A, 63B, 63C), each with an objective and assessment methods, as OSCAL. NIST says some statements are reworded slightly to stand alone | `source/_static/downloads/sp800-63-4-conformance-criteria-v0.1-oscal.json` of [usnistgov/800-63-4-Implementation-Resources](https://github.com/usnistgov/800-63-4-Implementation-Resources), at the commit that publishes version 0.1, as [the conformance criteria page](https://pages.nist.gov/800-63-4-Implementation-Resources/conformance/criteria.html) offers it |
| `osps-baseline/upstream/` | The OpenSSF Open Source Project Security (OSPS) Baseline, as YAML | `baseline/` and `LICENSE` of [ossf/security-baseline](https://github.com/ossf/security-baseline), release v2026.08.28 |
| `osps-baseline/catalog.json` | The OSPS Baseline as OSCAL | written by the project's own command, `go run . oscal` in `cmd/` at the same commit, from the YAML in `upstream/` |
| `oscal/` | The JSON Schemas of OSCAL for catalogs and profiles, a folder for each version that a catalog or profile declares, here (1.1.1, 1.1.2, 1.1.3, 1.2.2, 1.2.3) or in a repository that uses these tools (1.0.1): what `tools/oscal.py` checks them against | `oscal_catalog_schema.json` and `oscal_profile_schema.json`, files of each release of [usnistgov/OSCAL](https://github.com/usnistgov/OSCAL/releases), and its `LICENSE.md` at release v1.2.3 |

[Copybara](https://github.com/google/copybara) makes the copies, at the commits that [`copy.bara.sky`](copy.bara.sky)
pins. To update, change a commit there and run `uv run --locked python tools/third_party.py update`;
`mise run check:third-party`, which CI runs too, starts `tools/third_party.py check` the same way, which copies and
writes again and fails if anything differs. It needs Java 25 and Go, which mise brings.

NIST attaches the schemas to its releases and keeps them in no branch, so Copybara cannot copy them:
`tools/third_party.py` downloads them and pins each file by its SHA-256 (`SCHEMAS`). `check` compares the files kept
here with those SHA-256 and downloads nothing. For a new version of OSCAL, add its two files and their SHA-256 to
`SCHEMAS` and run `update`.

The OSPS command gives the catalog the time it runs as `last-modified` and new UUIDs each time, so the check compares
all the rest. It writes `devel` as the version even at a release: that is what the command does.

`tools/third_party.py validate` checks every catalog and profile here as `tools/oscal.py` checks ours.
`tools/third_party.py profiles` fails if a profile selects a control that the catalog it imports does not have,
or a different number of controls (LOW 149, MODERATE 287, HIGH 370, PRIVACY 96). It reads profiles that list their
controls by id and change nothing in them, as these do, and refuses any other.

NIST's material is in the public domain in the United States; oscal-content also dedicates it to the public domain
elsewhere under CC0 1.0. The conformance criteria come with no licence of their own: NIST says that what it presents is
public information and may be distributed or copied. The OSPS Baseline is under the Apache License 2.0.
[`rights.json`](rights.json) says the licence and the copyright of each folder here, with the reason: `mise run
write-derived` writes `REUSE.toml` from it, and a folder that it does not name is refused.
