# Compliance catalogs

Laws and standards as [OSCAL](https://pages.nist.gov/OSCAL/) catalogs, **word for word** from their official texts.
The catalogs are generated: the official texts are in `sources/`, and a changed text gives a changed catalog.

[`catalogs/`](catalogs/README.md) lists the catalogs made here, each with its text and its official source: European
and Italian laws, RFCs, W3C and OASIS specifications, and standards of OWASP, NIST, the OpenSSF and others.

## Rules

- **Word for word.** A catalog holds the text and nothing else: not to whom a rule applies, how it is verified or
  what it means for a product. Those are decisions of whoever adopts the catalog, in their own repository.
- **Official profiles only.** `profiles/` holds only the profiles that the text itself defines, such as conformance
  levels. An adopter who leaves something out writes their own profile, or states it in their system security plan.
- **Adopt, then fork, then ours.** A catalog published by others that follows these rules is adopted as it is; one
  that needs a correction is used with our patch until its authors take it; only otherwise do we make our own.
  Catalogs of others live in [`third_party/`](third_party/README.md): NIST SP 800-53 Rev. 5 with its official
  baselines (LOW, MODERATE, HIGH, PRIVACY) as profiles, the NIST CSF 2.0, NIST SSDF (SP 800-218), the Core of the NIST
  AI RMF 1.0 (AI 100-1), the conformance
  criteria of NIST SP 800-63-4 and the OpenSSF OSPS Baseline, copied by [Copybara](https://github.com/google/copybara)
  at pinned commits; `mise run check:third-party` fails if they differ from their sources.

## How it works

    mise install                                       # the tools, each at the version mise.lock holds
    uv run --locked python tools/build.py fetch gdpr   # download the official texts of a catalog
    uv run --locked python tools/build.py build        # generate every catalog
    mise run ci                                        # everything a pull request must pass

`mise run ci` is all that the workflow starts, so the same checks run on your computer:

| Command | What it checks |
| --- | --- |
| `mise run test` | the tests of the readers |
| `mise run check:catalogs` | no source or catalog was changed alone (`tools/build.py check`), and every catalog and profile is valid OSCAL (`tools/oscal.py`) |
| `mise run check:derived` | `REUSE.toml` and the table in `catalogs/README.md` are what the `source.json` of each catalog gives (`tools/derived.py check`); `mise run write-derived` writes them |
| `mise run check:third-party` | `third_party/` is what its sources publish at the pinned commits, it is valid OSCAL, and each profile selects controls that its catalog has |

Valid OSCAL means: the file passes the JSON Schema that NIST publishes for the version of OSCAL it declares in
`oscal-version`, kept in [`third_party/oscal/`](third_party/README.md), and four rules that a schema cannot state: no
`uuid` is used twice, no parameter `id` twice in a catalog, no parameter is set twice in a profile, and each `role-id`
of `responsible-parties` is a role of the document. It does not mean that every link reaches something, or that the
ids of controls differ: no check here looks at those.

The other commands are [inherited from the platform](https://github.com/cocreiamo/platform/blob/main/inherited/README.md).
[mise](https://mise.jdx.dev) brings every tool at the version and checksum `mise.lock` holds: Python, uv, Java and Go
for Copybara and the OSPS command, and `pdftotext` (poppler, from conda-forge), at the version the `source.json` of a
catalog made from PDF names. The Python packages, PyYAML and [jsonschema](https://github.com/python-jsonschema/jsonschema),
are in `pyproject.toml`, and `uv.lock` pins each with the checksums of its files; `uv run --locked` runs a command with them.

### Catalogs kept elsewhere

A catalog whose text may not be published has its `sources/` and `catalogs/` in a repository of its own, and is
checked by the same command. That repository adds this folder of tasks to its `mise.toml`, at the commit of a
[release](#releases) with the release after it, below the tasks of the platform, and nothing else:

```toml
[task_config]
includes = [
  "mise-tasks",
  "git::https://github.com/cocreiamo/platform.git//inherited/tasks?ref=<version>",
  "git::https://github.com/cocreiamo/compliance.git//mise-tasks?ref=<commit>", # <version>
]

[tools]
node = "24"
```

It then has two commands more:

| Command | What it does |
| --- | --- |
| `mise run check:catalogs` | the check above, for its own catalogs; `mise run check` and `mise run ci` run it with the others, so it needs no workflow of its own |
| `mise run catalog fetch <id>`, `mise run catalog build [<id>]` | `tools/build.py` for its own `sources/` and `catalogs/` |

Both run with the tools, the Python packages and the OSCAL schemas of that release, and the repository names none of
them: mise fetches this whole repository with the tasks, and a command installs Python, uv and `pdftotext` from the
`mise.lock` here, each with its checksum, and the packages from the `uv.lock` here, each with its hashes, the first
time it runs. The platform does that for the commands of any repository, with its inherited command `tool`
([a repository that offers commands to others](https://github.com/cocreiamo/platform/blob/main/inherited/README.md));
[`tools/own_tools.py`](tools/own_tools.py) only asks it.
So the `mise.lock` of that repository holds Node and nothing of Python, a download that changes no longer installs,
and a new version of a tool here reaches it as one changed line: the commit it follows, with its release. The weekly
update of the dependencies reads that line and proposes the next release, as the platform
[asks of a repository that offers commands to others](https://github.com/cocreiamo/platform/blob/main/inherited/README.md). The commands are started by
the `python3` of the computer, which only finds the tools: 3.9 or later, with nothing installed in it.

Each catalog has a folder in `sources/`: the official files and `source.json`, which says what kind of text it is and
holds the SHA-256 of each file. Each catalog repeats them, so it always says which texts it comes from. The kind chooses
the reader in `tools/`: a reader names the kinds it reads in its `READS`, and `tools/build.py` finds it there. The same
`source.json` holds the row of the catalog in [`catalogs/README.md`](catalogs/README.md) (`readme`) and the licence and
copyright of its sources and of its catalog, with the reason for them (`rights`): `mise run write-derived` writes the
table and `REUSE.toml` from them, so a new catalog is a folder in `sources/` and changes no list by hand.
[`tools/derived.py`](tools/derived.py) says what the two keys hold. The build stops if one word is lost, added or moved. The readers need only the Python that `pyproject.toml` asks for, with PyYAML, `pdftotext` for the PDFs, and git to fetch the Markdown standards.

| Kind | Reader | Controls |
|---|---|---|
| `acn-misure` | `tools/acn.py` | the basic security measures of the Italian ACN, through `pdftotext -layout`: a group for each function and category, `acn-essenziali-gv.oc`; a control for each measure, named after its code, `acn-essenziali-gv.po-01`, with its description as statement, an item for each requirement, `…_smt.1`, and point, `…_smt.1.a`; the tables of the Appendix as the PDF lays them out, and the footnotes in a group of their own |
| `eur-lex` | `tools/eurlex.py` | one for each paragraph, with its points as parts: `gdpr-17.2`, `ai-act-4a.1`, `cra-annex-i`; recitals have the class `recital`, such as `gdpr-recital-26`. An act with no consolidated text is read as the Official Journal printed it (`"format": "oj"`). An annex named in `"annexes-by-point"` that numbers its points 1., 1.1., 1.1.1. has a group for each numbered heading and a control for each point, `nis2-implementing-2024-2690-annex-1-6.2.2`, with its lettered points as parts. The recitals of an older act that EUR-Lex has only as plain HTML are read from that page, without the numbers of its footnotes |
| `normattiva` | `tools/normattiva.py` | Italian laws: a group for each capo, titolo or sezione that Normattiva marks, a control for each article, `it-codice-privacy-art-2-ter`, with a part for each comma, `…_smt.1-bis`, and an item for each lettera inside it, `…_smt.4.a`; each annex a control of the group `allegati`. The notes on how a change applies ("AGGIORNAMENTO") are a part of their own, `aggiornamento`. `build.py fetch` asks Normattiva for the text in force on the date `vigenza` of `source.json` |
| `gazzetta` | `tools/gazzetta.py` | acts of the Gazzetta Ufficiale that Normattiva does not carry, such as the guidelines of an authority, from the text the Gazzetta serves for the act: a group for the preamble, one for the premises with a control for each numbered paragraph, `garante-cookie-7.1`, one for the decision with its date and signatures, and one for the footnotes; annexes published as PDFs are read as `pdf-clauses` reads them. The Gazzetta writes an accented final vowel with an apostrophe ("e'"), and so does the catalog |
| `rfc` | `tools/rfc.py` | one for each paragraph of the body, named after its official anchor: `rfc9205-4.1-4` is Section 4.1, paragraph 4; the words are also compared with the official plain text, where `broken` in `source.json` names the words it breaks across lines (`Aut\|hors`); tables and figures are `rfc9110-table-1`, `rfc9110-figure-1` |
| `rfc-text` | `tools/rfctext.py` | for RFCs older than their XML: one for each block of the official plain text, named by section and place, `rfc8594-3-2`, counted here since there is no official anchor; a paragraph cut by a page break is joined again |
| `wcag` | `tools/wcag.py` | one for each success criterion, `wcag-1.4.3`, with its `level` and a group for each principle and guideline; each section of Conformance, `wcag-5.2.1`, each term of the Glossary, `wcag-term-web-page-s`, and the Input Purposes, `wcag-7`; criteria and terms are also compared with the `wcag.json` of the W3C. The profiles `wcag22-level-a`, `-aa` and `-aaa` are the conformance levels of section 5.2.1 |
| `bikeshed` | `tools/bikeshed.py` | a group for each chapter, `csp3-framework`; a control for each section, `csp3-should-block-request`, nested as the headings nest, with its number as `label`; the steps of an algorithm are items with their `marker`. Sections marked `informative` or `non-normative` are read like the others: their text says so. Left out: abstract, status, indexes, references, tests and browser support |
| `respec` | `tools/respec.py` | W3C specifications made with ReSpec: a group for each chapter that `source.json` names, `roles`; a control for each section, nested as the sections nest, named after its anchor, `alert`, `aria-checked`, with its number as `label`; a role, state or property has that `class`, a deprecated one the `status` `deprecated`, and each section the RFC 2119 `keyword`s the page marks in it. Notes, examples, lists, definitions, code and the rows of tables (a role's characteristics) are parts in the order of the page; a section or heading inside the text of another is read as part of that text. Left out: abstract, status, table of contents, acknowledgements, references and the panels of definitions |
| `oasis-word` | `tools/oasis.py` | one for each paragraph, list, block of code or table of the numbered sections, `odata-13.2.1-2`, counted here; list numbers are labels; the words are also compared with the authoritative .docx. The profiles, `odata-v4.01-protocol-4.01-minimal` and the others, are the conformance levels: each holds the text of its section and of each level it says a service MUST conform to |
| `asvs` | `tools/markdown.py` | one for each requirement, such as `v15.2.4`, with its `level`; a group for each chapter and section; the requirements are also compared with the JSON that OWASP publishes |
| `scvs` | `tools/markdown.py` | one for each requirement, `scvs-4.5`, with each `level` it is marked for; a group for each chapter; the requirements are also compared with the JSON that OWASP publishes. The profiles `owasp-scvs-level-1`, `-2`, `-3` hold what each level marks |
| `aisvs` | `tools/markdown.py` | one for each requirement, named as Appendix B names it, `aisvs-c2.1.1` (C2.1.1) and `aisvs-ac.1.1` in Appendix C, with its `level`; a requirement the text marks as removed has the status `withdrawn`; a group for each chapter and section; the requirements of the chapters are also compared with those that Appendix B lists. The profiles `owasp-aisvs-level-1`, `-2`, `-3` hold the requirements of each level and of the levels below it, the "three ascending levels" of the standard |
| `masvs`, `samm`, `scorecard`, `atlas` | `tools/yamlmodel.py` | MASVS: one for each control, `masvs-storage-1`, its description as guidance. SAMM: one for each activity, `samm-d-sa-1-a`, with its `maturity-level`, benefit, guidance, related activities as links, and its question, quality criteria and answers as the assessment objective; groups for business functions, practices and streams. Scorecard: one for each check, `scorecard-pinned-dependencies`, with its `risk`, `tags` and `repos`, its short text as statement, description as guidance and remediation steps as items. ATLAS: a group for each tactic, `aml.ta0002`, in the order of the matrix; a control for each technique, `aml.t0000`, in the group of the first tactic it achieves, with each `tactic`, its `maturity` and `platform`s as properties and its sub-techniques inside it, `aml.t0000.001`; a group of mitigations, `aml.m0000`, with a part for each technique a mitigation mitigates, linked to it; references in the back matter. Case studies, entities and software are left out |
| `spdx-model` | `tools/spdxmodel.py` | one for each class, property, vocabulary, datatype and individual, `spdx-core-class-element`: summary as statement, description as guidance, Metadata as properties, other sections as parts; a group for each profile |
| `json-schema` | `tools/jsonspec.py` | one for the document and one for each definition, `cdx-hash`; each field a part with title, description, type, constraints, allowed values and examples; references to definitions are links |
| `opengroup` | `tools/opengroup.py` | The Open Group's HTML pages, such as a chapter of POSIX: the text between the page's `top` anchor and its link back, read as a Bikeshed page; a control for each section, numbered items and labelled terms as parts |
| `openchain` | `tools/openchain.py` | a group for each clause with clauses inside it, a control for each one without: a requirement, `openchain-5230-3.1.1`, with its statement, its verification materials as items labelled with their numbers, and its rationale as guidance; or a term, `openchain-18974-3.12`. The numbers give the structure, not the depth of the headings; the Contents is left out |
| `pdf-clauses` | `tools/pdfclauses.py` | standards published only as PDF, through `pdftotext -layout` at the version `source.json` names: the headings of the table of contents found in order, and the numbered headings and terms it leaves out, in clauses and annexes; the rows of the tables that `source.json` names as tables of clauses (`tables`), read column by column, and its `subheads` as paragraphs of their own; paragraphs, notes, list items, and tables as the PDF lays them out; where the PDF spaces out the letters of words (`joins` in `source.json`), they are joined again by the gaps that `pdftotext -bbox-layout` gives, and the letters are checked. A PDF with no contents names its headings in `source.json`, with patterns for its numbered ones; lists may nest, and footnotes be parts of their own; a table whose rows are the entries of a standard (`entry-tables` in `source.json`, read by `tools/pdftable.py`) is read by the place of its words into groups and controls, such as `nist-pf-ID.IM-P1`, and its words are checked to be the same, as many times each. A text in chapters (`chapters`, such as "Capitolo 1") has a group for each, with clauses marked by letters (`lettered`) as `agid-acc-3.2.2.1.a`; annexes published as PDFs of their own (`annexes`) are groups after the clauses Where the contents give a heading in another case or other words than the text, `source.json` says so (`contents-case`, `retitled`); it may name clauses below the first level that are groups too (`groups`), and give clauses a property found in their title or text (`props`). Contents with no numbers may give each entry the level of its indent (`contents-levels`); the clauses that `code` names keep the lines indented further than their text as blocks of code (`code`), as the PDF lays them out; headings before the contents' first entry that they do not list, such as a foreword, are named in `front` |
| `nist-pages` | `tools/nistpages.py` | NIST publications that NIST also serves as HTML on pages.nist.gov: a group for each chapter, a control for each section, numbered as the PDF numbers them, `sp800-63b-3.1.1`, with each `keyword` its text sets in bold capitals (**SHALL**, **SHOULD NOT**, **MAY**); lists, tables, definitions and footnotes as parts. Left out: the build date and the instructions to LaTeX |
| `nist-ai-pdf` | `tools/nistai.py` | NIST AI publications laid out as the Generative AI Profile, through `pdftotext -bbox-layout` at the version `source.json` names: a group for each section, a control for each risk, `gai-2.1`, with its Trustworthy AI Characteristics; in section 3 a group for each function, a control for each subcategory, `gai-gv-1.1`, with its AI Actor Tasks, and inside it one for each suggested action, `gai-gv-1.1-001`, with its `gai-risks`; each table cell goes to the row of the Action ID nearest to it; Appendix A by its headings. Left out: the cover, the table of contents, page numbers, footnotes and their marks, the header rows of the tables and Appendix B, the references; the ligatures (ﬁ) are written as letters |
| `sei-cert` | `tools/seicert.py` | the SEI CERT coding standards: a group for each folder of pages, `c-rules-characters-and-strings-str`; a control for each rule and recommendation, named after its identifier, `str31-c`, with its title, the text under it as statement and each section as a part, nested as the headings nest: its noncompliant code examples (`noncompliant-code-example`), compliant solutions (`compliant-solution`), exceptions, risk assessment and the rest. The cells of its row of the risk assessment table are properties (`severity`, `likelihood`, `detectable`, `repairable` or `remediation-cost`, `priority`, `level`), and so are the tags of the page; the other pages are groups of the class `page`. The profiles `-l1-conforming`, `-l2-conforming` and `-fully-conforming` are the conformance levels of the section Conformance Testing. Left out: the folder of the project's own to-do lists |
| `aip` | `tools/markdown.py` | a group for each AIP, `aip-131`, with its `state`, dates and `category`; a control for each section, `aip-131.guidance`, with each `keyword` it sets in bold (**must**, **should not**) |
| `cloudevents`, `spec-markdown` | `tools/markdown.py` | a group for each document, a control for each section, `spec.id`, `http-protocol-binding.311-…`, named after its anchor on GitHub, with its BCP 14 `keyword`s; a page in MDX, as the Model Context Protocol has, takes its title from its front matter and keeps the tags of its components |
| `slsa` | `tools/markdown.py` | one for each requirement, such as `build-requirements.hosted`, with each `level` that needs it, such as `build-l2`, and its BCP 14 keywords; a group for each page |
| `clig` | `tools/markdown.py` | a group for each chapter and for each section of Guidelines, `clig-output`; a control for each guideline that opens in bold, `clig-output.use-color-with-intention`, and for each principle of Philosophy, `clig-empathy` |
| `openfeature` | `tools/markdown.py` | one for each requirement and condition, `requirement-1.1.1`, `condition-1.1.8`, with its conditional requirements inside it, `conditional-requirement-1.1.8.1`: the quoted text as statement, what follows as guidance, its BCP 14 `keyword`s and its `status` when it is not stable; a group for each page and heading, `section-1.1`; the rules are also compared with the `specification.json` of OpenFeature |
| `zalando` | `tools/zalando.py` | one for each numbered rule, `zalando-104`, labelled `#104`, with its `keyword` (MUST, SHOULD, MAY); one for each other section, `zalando-status-code-205`, nested as the page nests them; a group for each chapter, and one for the footnotes |
| `oscal-archive` | `tools/oscalarchive.py` | a catalog its authors publish as OSCAL only inside an archive they serve for download, not in a repository Copybara could copy: taken out of the archive (`member` in `source.json`, a path through archives inside archives) and kept as it is, with nothing added or taken away |
| `wstg` | `tools/wstg.py` | the OWASP Web Security Testing Guide: the pages its table of contents links, in its order; a group for each chapter, `wstg-ch4`, category of tests, `wstg-4.1`, appendix, `wstg-appendix-a`, and page of chapter 3; a control for each test case, named after its identifier, `wstg-info-02` (WSTG-INFO-02), with a part for each section (`summary`, `test-objectives`, `how-to-test`, `remediation`, `tools`, `references`) and the headings inside them as parts of those; a page numbered under a test case with no identifier of its own, such as 4.7.5.1, is a control inside it, `wstg-inpv-05.1`, and the introduction of a category, 4.10.0, a part of it; the identifiers, titles and objectives are also compared with the checklist the project ships |

Left out of laws: footnotes, and the opening and closing formulas; of Italian laws also the notes the administration
writes to help the reading ("N O T E") and the brackets (( )) with which Normattiva marks changed words. Left out of RFCs: the front matter, the references,
the index and the authors' addresses. Left out of WCAG: the informative introduction, summaries and appendices, and the
links to the Understanding documents. Left out of OASIS specifications: the front matter but its Notices, the table
of contents and the appendices.

This is not legal advice. Only the Official Journal of the European Union is authentic for the European laws, and only
the Gazzetta Ufficiale for the Italian ones. None of the
publishers has any part in this project, nor endorses it.

## Releases

A release is for the repositories that keep their catalogs elsewhere. What they follow is `mise-tasks/` and what
stands behind it: `tools/`, `mise.lock`, `uv.lock` and the schemas in `third_party/oscal/`. The catalogs here are not
what a release counts: each says its own version.

A release is a tag `v1.2.3` on a commit of `main`, and its number says what it does to a repository that follows it:

| The number that grows | What changed | What a follower does |
|---|---|---|
| the first, `v2.0.0` | a reader gives another catalog from the same sources; a key of `source.json` is now needed, or means something else; a command has another name | builds its catalogs again and reads the notes of the release, which say what to change |
| the second, `v1.3.0` | a new reader, kind, key or command; every catalog that passed is still, byte for byte, what its sources give | nothing |
| the third, `v1.2.4` | a correction, or a newer version of a tool, that changes no catalog that passed | nothing |

`mise run check:catalogs` proves the second and the third only for the kinds that a catalog here uses. A reader that
only catalogs kept elsewhere use, such as `opengroup` or `oscal-archive`, has its tests and nothing more here: a
release that touches one goes to one such repository before the others.

To release, a person with the right to push a tag writes the notes as its message and pushes it:

    git tag -a v1.2.3 -m "<what changes for a repository that follows>" <commit of main> && git push origin v1.2.3

`lifecycle.yml` sees the tag and publishes the release on GitHub: the source at the tag, its SBOM and their signed
provenance, with the message first in its notes. A tag never moves and is never deleted: a rule of this repository
refuses both.

## Licences

Our tools and tests: © Cocreiamo di Bilotta Francesco, all rights reserved. Each text keeps its own licence, and so
does a catalog that quotes it: `REUSE.toml` says which licence each file has, written from the `rights` of each
`source.json`, and `LICENSES/` holds their texts. The
catalogs of WCAG keep the notice that the W3C Document License asks for, that of WAI-ARIA the notice of the W3C Software and Document License, and those of OASIS their Notices. The
catalogs of ASVS, AISVS and WSTG (CC BY-SA 4.0), SLSA (Community Specification License 1.0), the AIPs and OpenChain (CC BY 4.0, AIP code samples
Apache 2.0), CloudEvents, OpenSSF Scorecard, MITRE ATLAS and OpenFeature (Apache 2.0), the Model Context Protocol (Apache 2.0, and MIT for the contributions not yet relicensed) are under the licence of their standard. Works of NIST are not subject to copyright in the United States; NIST says that what it publishes is public
information and may be distributed or copied. The Kubernetes Hardening Guide of NSA and CISA is a work of the United States government, not subject to
copyright there; its examples are based on the Kubernetes Documentation, under CC BY 4.0, and so is the catalog.

The catalogs and profiles of the SEI CERT coding standards are under the licences of the standards: CC BY 4.0 for the
text and MIT for the code examples.
