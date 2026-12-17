# Compliance catalogs

Laws and standards as [OSCAL](https://pages.nist.gov/OSCAL/) catalogs, **word for word** from their official texts.
The catalogs are generated: the official texts are in `sources/`, and a changed text gives a changed catalog.

| Catalog | Text | Official source |
|---|---|---|
| `gdpr` | General Data Protection Regulation, [Regulation (EU) 2016/679](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng) | consolidated text CELEX 02016R0679-20160504 |
| `ai-act` | Artificial Intelligence Act, [Regulation (EU) 2024/1689](https://eur-lex.europa.eu/eli/reg/2024/1689/oj/eng), with the changes of Regulation (EU) 2026/1744 | consolidated text CELEX 02024R1689-20260727 |
| `cra` | Cyber Resilience Act, [Regulation (EU) 2024/2847](https://eur-lex.europa.eu/eli/reg/2024/2847/oj/eng) | consolidated text CELEX 02024R2847-20241120 |
| `rfc9205` | [RFC 9205](https://www.rfc-editor.org/rfc/rfc9205), Building Protocols with HTTP (BCP 56) | XML and plain text of the RFC Editor |

## Rules

- **Word for word.** A catalog holds the text and nothing else: not to whom a rule applies, how it is verified or
  what it means for a product. Those are decisions of whoever adopts the catalog, in their own repository.
- **Official profiles only.** `profiles/` holds only the profiles that the text itself defines, such as conformance
  levels. An adopter who leaves something out writes their own profile, or states it in their system security plan.
- **Adopt, then fork, then ours.** A catalog published by others that follows these rules is adopted as it is; one
  that needs a correction is used with our patch until its authors take it; only otherwise do we make our own.
  Catalogs of others will live in `third_party/`.

## How it works

    python3 tools/build.py fetch gdpr   # download the official texts of a catalog
    python3 tools/build.py build        # generate every catalog
    python3 tools/build.py check        # fail if a source or a catalog was changed alone
    python3 -m unittest discover tests

Each catalog has a folder in `sources/`: the official files and `source.json`, which says what kind of text it is and
holds the SHA-256 of each file. Each catalog repeats them, so it always says which texts it comes from. The kind chooses
the reader in `tools/`. The build stops if one word is lost, added or moved. Only Python 3.11 or later is needed.

| Kind | Reader | Controls |
|---|---|---|
| `eur-lex` | `tools/eurlex.py` | one for each paragraph, with its points as parts: `gdpr-17.2`, `ai-act-4a.1`, `cra-annex-i`; recitals have the class `recital`, such as `gdpr-recital-26` |
| `rfc` | `tools/rfc.py` | one for each paragraph of the body, named after its official anchor: `rfc9205-4.1-4` is Section 4.1, paragraph 4; the words are also compared with the official plain text |

Left out of laws: footnotes, and the opening and closing formulas. Left out of RFCs: the front matter, the references,
the index and the authors' addresses.

This is not legal advice. Only the Official Journal of the European Union is authentic for the laws. Neither the
European Union nor the IETF has any part in this project.

Our work: © Cocreiamo di Bilotta Francesco. All rights reserved. The texts: see [LICENSE](LICENSE).
