"""Run: python3 -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import pdfclauses  # noqa: E402

# The layout text of a made-up standard, without its page frame: numbers with a dot after them, a contents whose leader
# pdftotext could not read, clauses and annex clauses that the contents leave out, and a table with list marks in it.
LINES = """Contents

1. Lamps����� 5
   1.1 Colour���� 5
Annex A (informative) Bulbs��� 7

1. Lamps
1.1 Colour
1.1.1 White
A lamp shall be white.

1.1.2 Yellow
A lamp may be yellow.

Table 1—Tests
Test                          Input        Output
a) Switch the lamp on.        Lamp         Light
b) Switch it off.
NOTE—A lamp is tested twice.

a) Write the test down.
Annex A (informative) Bulbs
A.1 Glass
Bulbs are of glass.
""".split("\n")


# Another made-up standard: a list of figures after the contents, a table that lists the clauses, a sentence that ends
# with a clause number, and a heading the contents leave out whose title starts with a quotation mark.
LISTED = """Contents

1. Scope\ufffd\ufffd\ufffd\ufffd 3
2. Light\ufffd\ufffd\ufffd\ufffd 3

List of Figures

Figure 1\u2014A lamp\ufffd\ufffd\ufffd 3

1. Scope
Lamps shall glow. The clauses are:
 1.                 Scope
 2.                 Light
More is in
2.

2. Light
2.1 \u2018Bright\u2019 glow
Some glow more.
""".split("\n")


class PdfClausesTest(unittest.TestCase):
    def read(self):
        entries, after = pdfclauses.contents(LINES, "Contents")
        return entries, pdfclauses.sections(LINES[after:], entries)

    def test_contents_with_unreadable_leaders_and_numbers_with_a_dot(self):
        entries, _ = self.read()
        self.assertEqual([(e["number"], e["text"]) for e in entries],
                         [("1", "1. Lamps"), ("1.1", "1.1 Colour"), ("Annex A", "Annex A (informative) Bulbs")])

    def test_clauses_left_out_of_the_contents(self):
        _, found = self.read()
        self.assertEqual([entry["number"] for entry, _ in found], ["1", "1.1", "1.1.1", "1.1.2", "Annex A", "A.1"])
        groups = pdfclauses.tree(found, "lamp")
        self.assertEqual([c["id"] for c in groups[0]["controls"][0]["controls"]], ["lamp-1.1.1", "lamp-1.1.2"])
        self.assertEqual([c["id"] for c in groups[1]["controls"]], ["lamp-A.1"])

    def test_a_table_is_kept_whole_with_its_list_marks(self):
        _, found = self.read()
        parts = pdfclauses.blocks(dict((e["number"], body) for e, body in found)["1.1.2"], "p")
        self.assertEqual([part["name"] for part in parts], ["paragraph", "table", "item"])
        self.assertIn("a) Switch the lamp on.        Lamp         Light\nb) Switch it off.\nNOTE", parts[1]["prose"])
        groups = pdfclauses.tree(found, "lamp")
        self.assertEqual(pdfclauses.said(groups), pdfclauses.words("\n".join(LINES[LINES.index("1. Lamps", 5):])))


    def test_lists_after_the_contents_tables_of_clauses_and_references_are_not_headings(self):
        entries, after = pdfclauses.contents(LISTED, "Contents")
        self.assertEqual([e["text"] for e in entries], ["1. Scope", "2. Light"])
        self.assertEqual(next(line for line in LISTED[after:] if line), "1. Scope")
        found = pdfclauses.sections(LISTED[after:], entries)
        self.assertEqual([e["text"] for e, _ in found], ["1. Scope", "2. Light", "2.1 \u2018Bright\u2019 glow"])
        self.assertEqual(found[0][1][-3:], ["More is in", "2.", ""])
        groups = pdfclauses.tree(found, "lamp")
        self.assertEqual(pdfclauses.said(groups), pdfclauses.words("\n".join(LISTED[after:])))


# A made-up standard whose contents write a heading in another case, and another in other words, than its text; whose
# annexes are named with a colon; whose clauses 2.1 and 2.2 are kinds of lamps, each a group of rules, and each rule
# refers to an entry of a register.
DIFFERENT = """Contents

1 Scope��� 1
2 Lamp kinds��� 1
2.1 Kind Desk��� 1
2.1.1 R-7 Bright enough��� 1
2.1.2 Dim lamps��� 2
2.2 Kind Floor��� 2
2.2.1 Stable��� 2
Annex A: Bulbs (Informative)��� 3

1 Scope
Lamps.

2 Lamp Kinds
2.1 Kind Desk
2.1.1 R-7 Bright enough
Register
https://register.example/entry/7
2.1.2 Dim lamps (Informative)
None.
2.2 Kind Floor
2.2.1 Stable
https://register.example/entry/R-9
Annex A: Bulbs (Informative)
Glass.
""".split("\n")


class DifferentContentsTest(unittest.TestCase):
    def test_case_other_words_groups_and_props(self):
        entries, after = pdfclauses.contents(DIFFERENT, "Contents")
        retitled = {"2.1.2 Dim lamps": "2.1.2 Dim lamps (Informative)"}
        entries = [{**e, "text": retitled.get(e["text"], e["text"])} for e in entries]
        with self.assertRaises(pdfclauses.Failure):
            pdfclauses.sections(DIFFERENT[after:], entries)
        found = pdfclauses.sections(DIFFERENT[after:], entries, case=True)
        rules = [{"name": "entry", "clauses": r"^2\.\d+\.\d+$", "pattern": r"register\.example/entry/(?:R-)?(\d+)", "value": r"R-\1"}]
        groups = pdfclauses.tree(found, "lamp", grouped=["2.1", "2.2"], props=rules)
        self.assertEqual([g["id"] for g in groups], ["lamp-1", "lamp-2", "lamp-annex-a"])
        self.assertEqual(groups[1]["title"], "2 Lamp Kinds")
        kinds = groups[1]["groups"]
        self.assertEqual([(g["id"], [c["id"] for c in g["controls"]]) for g in kinds],
                         [("lamp-2.1", ["lamp-2.1.1", "lamp-2.1.2"]), ("lamp-2.2", ["lamp-2.2.1"])])
        props = [[p["value"] for p in c["props"] if p["name"] == "entry"] for g in kinds for c in g["controls"]]
        self.assertEqual(props, [["R-7"], [], ["R-9"]])
        self.assertEqual(pdfclauses.said(groups), pdfclauses.words("\n".join(DIFFERENT[after:])))
        with self.assertRaises(pdfclauses.Failure):
            pdfclauses.tree(found, "lamp", grouped=["2.1.1"])


# A made-up text with no table of contents, laid out over two pages: headings that source.json names, numbered
# clauses found by patterns, lists inside lists, a numbered paragraph and a footnote at the foot of a page.
NAMED = """Cover of the lamp guide

Foreword
.01    This guide is about lamps. fn 1
fn 1
       Lamps give light.
\f
LAMPS
L1.0     Rules for Lamps
L1.1     A lamp is safe.
         Points to consider:

            •   Checks the Wire — The wire is whole:
                 — Its colour
                 — Its length
                     1.   Measured once
                     2.   Measured twice
                          a.   With a rule
            •   Checks the Bulb — The bulb is tight.
\f
L1.2     A lamp is clean.
""".split("\n")
RULES = [{"pattern": r"(?P<number>L\d+\.0)\s{2,}(?P<title>\S.*)$", "level": 2},
         {"pattern": r"(?P<number>L\d+\.[1-9]\d*)\s{2,}", "level": 3}]


class NamedHeadingsTest(unittest.TestCase):
    def read(self):
        entries, after = pdfclauses.named(NAMED, "Foreword", [{"text": "Foreword"}, {"text": "LAMPS"}])
        found = pdfclauses.sections(NAMED[after:], entries, clauses=RULES)
        return after, found, pdfclauses.tree(found, "lamp", "nested", r"fn \d+$")

    def test_headings_named_and_numbered(self):
        _, found, groups = self.read()
        self.assertEqual([entry["text"] for entry, _ in found], ["Foreword", "LAMPS", "L1.0 Rules for Lamps", "L1.1", "L1.2"])
        self.assertEqual([c["id"] for c in groups[1]["controls"][0]["controls"]], ["lamp-L1.1", "lamp-L1.2"])

    def test_lists_nest_by_their_kind_of_mark(self):
        _, _, groups = self.read()
        parts = groups[1]["controls"][0]["controls"][0]["parts"][0]["parts"]
        self.assertEqual([p["name"] for p in parts], ["paragraph", "item", "item"])
        self.assertEqual(parts[0]["prose"], "A lamp is safe. Points to consider:")
        wire = parts[1]
        self.assertEqual([p["prose"] for p in wire["parts"]], ["— Its colour", "— Its length"])
        self.assertEqual(wire["parts"][1]["parts"][1]["parts"][0]["prose"], "a. With a rule")
        self.assertEqual(wire["parts"][1]["parts"][1]["parts"][0]["id"], "lamp-L1.1_smt.2.2.2.1")

    def test_footnote_and_numbered_paragraph(self):
        after, _, groups = self.read()
        parts = groups[0]["parts"][0]["parts"]
        self.assertEqual([(p["name"], p["prose"]) for p in parts],
                         [("paragraph", ".01 This guide is about lamps. fn 1"), ("footnote", "fn 1 Lamps give light.")])
        self.assertEqual(pdfclauses.said(groups), pdfclauses.words("\n".join(NAMED[after:])))


# A made-up guide in chapters, as the Italian administration lays out its guidelines: each chapter opens with a word and
# its number, one chapter has its title on a line of its own in the contents, a heading stands a little in from the
# margin, clauses are marked with letters, and lists use round bullets, Roman numbers and a letter that is not a mark.
CHAPTERS = """Indice
Capitolo 1 Lampade                                     5
  1.1. Colore                                          5
Capitolo 2                                             6
Accensione                                             6
  2.1. Prove                                           6
       2.1.1. Prova soggettiva                         6
         a) Analisi                                    6
         b) Gruppo                                     7
  2.2. Esito                                           7

                                              Capitolo 1

                                                Lampade

1.1. Colore
La lampada è bianca:
    ● di giorno;
       ○ al sole
    ● di notte.
A tal proposito si veda il Testo unico
n. 445 del 2000.
                                              Capitolo 2

                                             Accensione
2.1. Prove
   2.1.1. Prova soggettiva
a) Analisi
L'esperto valuta:
   a) i casi:
         i. primo;
         ii. secondo;
   b) i risultati:
         I.   uno;
         II. due.
b) Gruppo
Il gruppo prova.
2.2. Esito
Fine.
""".split("\n")


class ChaptersTest(unittest.TestCase):
    def read(self):
        entries, after = pdfclauses.contents(CHAPTERS, "Indice")
        entries = pdfclauses.lettered(pdfclauses.chaptered(entries, "Capitolo"))
        found = pdfclauses.sections(CHAPTERS[after:], entries, margin=4)
        return after, entries, found, pdfclauses.tree(found, "guida", "nested")

    def test_chapters_and_lettered_clauses(self):
        _, entries, found, groups = self.read()
        self.assertEqual([(e["number"], e["text"]) for e in entries[:4]],
                         [("1", "Capitolo 1 Lampade"), ("1.1", "1.1. Colore"), ("2", "Capitolo 2 Accensione"), ("2.1", "2.1. Prove")])
        self.assertEqual([e["number"] for e, _ in found], ["1", "1.1", "2", "2.1", "2.1.1", "2.1.1.a", "2.1.1.b", "2.2"])
        analysis = groups[1]["controls"][0]["controls"][0]["controls"][0]
        self.assertEqual((analysis["id"], analysis["props"][0]["value"]), ("guida-2.1.1.a", "a)"))

    def test_round_bullets_roman_numbers_and_letters_that_are_text(self):
        after, _, _, groups = self.read()
        colour = groups[0]["controls"][0]["parts"][0]["parts"]
        self.assertEqual([p["name"] for p in colour], ["paragraph", "item", "item", "paragraph"])
        self.assertEqual(colour[1]["parts"][0]["prose"], "○ al sole")
        self.assertEqual(colour[3]["prose"], "A tal proposito si veda il Testo unico n. 445 del 2000.")
        cases = groups[1]["controls"][0]["controls"][0]["controls"][0]["parts"][0]["parts"]
        self.assertEqual([[q["prose"] for q in p.get("parts", [])] for p in cases[1:]],
                         [["i. primo;", "ii. secondo;"], ["I. uno;", "II. due."]])
        self.assertEqual(pdfclauses.said(groups), pdfclauses.words("\n".join(CHAPTERS[after:])))


class ListsAcrossPagesTest(unittest.TestCase):
    # A made-up text whose second page is laid out further in, then further out, than the first.
    BODY = """   The lamps are:

       i. white,
          for the day;

       ii. yellow;

       iii. red;

       iv. green;

       v. blue,
\f
                  vi. violet;

                  vii. grey.

   Each lamp:

                      •   Has a switch, which turns it on
                          and off.
\f
                 It turns easily.

                      •   Has a cord.
""".split("\n")

    def test_roman_numbers_stay_one_list_and_an_item_goes_on_across_a_page(self):
        parts = pdfclauses.nested(self.BODY, None)
        self.assertEqual([(p["name"], p["prose"].split()[0]) for p in parts],
                         [("paragraph", "The"), ("item", "i."), ("item", "ii."), ("item", "iii."), ("item", "iv."),
                          ("item", "v."), ("item", "vi."), ("item", "vii."), ("paragraph", "Each"), ("item", "•"),
                          ("item", "•")])
        self.assertTrue(all("parts" not in p for p in parts))
        self.assertEqual(parts[9]["prose"], "• Has a switch, which turns it on and off. It turns easily.")


# A made-up guide: contents with no numbers, whose levels are their indents; bullets drawn by a symbol font, which
# pdftotext gives as characters of the Private Use Area; and an appendix with code laid out further in than its text,
# with a list item, a table and a page of code whose frame stands at the margin.
GUIDE = """Contents
Lamps ........................ 1
  Colour ..................... 1
     White ................... 2
Appendix A: Example lamp ..... 3

Lamps
Lamps glow:
    \uf0b7 by day;
          \uf0a7 a little
    \uf0b7 by night.
Colour
White
A white lamp.
Appendix A: Example lamp
The lamp is set with:
   lamp:
     colour: white

     - on
   Some example text after
   the code.
Then:
    \uf0b7 Switch it on,
     then off.

  Field          Value
  colour         white
""".split("\n")


class GuideTest(unittest.TestCase):
    def read(self):
        entries, after = pdfclauses.contents(GUIDE, "Contents")
        entries = pdfclauses.levelled(entries)
        found = pdfclauses.sections(GUIDE[after:], entries)
        return after, entries, pdfclauses.tree(found, "lamp", "nested", code={"clauses": "^Appendix ", "indent": 3})

    def test_levels_of_contents_by_indent(self):
        _, entries, groups = self.read()
        self.assertEqual([e["level"] for e in entries], [1, 2, 3, 1])
        self.assertEqual(groups[0]["controls"][0]["controls"][0]["id"], "lamp-white")
        self.assertEqual(groups[1]["id"], "lamp-appendix-a")

    def test_bullets_of_a_symbol_font_nest(self):
        _, _, groups = self.read()
        parts = groups[0]["parts"][0]["parts"]
        self.assertEqual([p["name"] for p in parts], ["paragraph", "item", "item"])
        self.assertEqual(parts[1]["parts"][0]["prose"], "\uf0a7 a little")

    def test_code_is_kept_as_laid_out_and_lists_and_tables_are_not_code(self):
        after, _, groups = self.read()
        parts = groups[1]["parts"][0]["parts"]
        self.assertEqual([p["name"] for p in parts], ["paragraph", "code", "paragraph", "item", "table"])
        self.assertEqual(parts[1]["prose"], "```\nlamp:\n  colour: white\n\n  - on\nSome example text after\nthe code.\n```")
        self.assertEqual(parts[3]["prose"], "\uf0b7 Switch it on, then off.")
        self.assertEqual(pdfclauses.said(groups), pdfclauses.words("\n".join(GUIDE[after:])))
        with self.assertRaises(pdfclauses.Failure):
            pdfclauses.tree(pdfclauses.sections(GUIDE[after:], pdfclauses.contents(GUIDE, "Contents")[0]), "lamp",
                            code={"clauses": "^Appendix ", "indent": 3})

    def test_headings_before_the_contents_list_them(self):
        lines = ["Contents", "1 Lamps with a title so long that one dot is left. 1", "", "Foreword", "Made by us.", "1 Lamps with a title so long that one dot is left", "Lamps glow."]
        entries, after = pdfclauses.contents(lines, "Contents")
        found = pdfclauses.sections(lines[after:], pdfclauses.fronted(entries, ["Foreword"]))
        self.assertEqual([(e["text"], body) for e, body in found], [("Foreword", ["Made by us."]), ("1 Lamps with a title so long that one dot is left", ["Lamps glow."])])
        self.assertEqual(entries[0]["text"], "1 Lamps with a title so long that one dot is left")

    def test_links_to_the_clauses_an_amendment_changes(self):
        found = [({"number": "", "text": "Amendment", "level": 1}, []), ({"number": "4.1", "text": "4.1", "level": 2}, ["Add a sentence."])]
        rule = {"clauses": r"^4\.\d+$", "href": "base.json#lamp-\\g<0>", "rel": "amends", "text": "clause \\g<0>"}
        control = pdfclauses.tree(found, "amd", links=[rule])[0]["controls"][0]
        self.assertEqual(control["links"], [{"href": "base.json#lamp-4.1", "rel": "amends", "text": "clause 4.1"}])

    def test_the_margin_of_a_page_may_count_its_frame(self):
        text = "Text at the margin.\nFooter 1\f   code: on\nFooter 2"
        self.assertEqual(pdfclauses.lines_of(text, ["^Footer"]), ["Text at the margin.", "code: on"])
        self.assertEqual(pdfclauses.lines_of(text, ["^Footer"], framed=True), ["Text at the margin.", "   code: on"])


if __name__ == "__main__":
    unittest.main()
