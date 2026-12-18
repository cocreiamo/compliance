"""Run: python3 -m unittest discover tests"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import wstg as tool  # noqa: E402
from common import Failure  # noqa: E402

TOC = """# Table of Contents

## 4. [Web Application Security Testing](4-Web/)

### 4.1 [Gathering](4-Web/01-Gathering/README.md)

#### 4.1.1 [Find Servers](4-Web/01-Gathering/01-Find_Servers.md)

##### 4.1.1.1 [Find Old Servers](4-Web/01-Gathering/01.1-Find_Old_Servers.md)

## Appendix A. [Tools](6-Appendix/A-Tools.md)
"""

PAGES = {
    "document/4-Web/README.md": "# Web Application Security Testing\n\nAll the tests.\n",
    "document/4-Web/01-Gathering/README.md": "# 4.1 Gathering\n\n4.1.1 [Find Servers](01-Find_Servers.md)\n",
    "document/4-Web/01-Gathering/01-Find_Servers.md": "# Find Servers\n\n|ID          |\n|------------|\n|WSTG-INFO-01|\n\n"
    "## Summary\n\nServers leak.\n\n## Test Objectives\n\n- Find the servers.\n\n## How to Test\n\nAsk them.\n\n"
    "### Banner Grabbing\n\n```http\n# not a heading\nServer: x\n```\n\n## Remediation\n\nHide them.\n",
    "document/4-Web/01-Gathering/01.1-Find_Old_Servers.md": "# Find Old Servers\n\n## Summary\n\nOld ones too.\n",
    "document/6-Appendix/README.md": "# Appendix\n\nAppendix A. [Tools](A-Tools.md)\n",
    "document/6-Appendix/A-Tools.md": "# Tools\n\n## Proxies\n\nSome proxies.\n",
}
CHECKLIST = json.dumps({"categories": {"Gathering": {"id": "WSTG-INFO", "tests": [
    {"id": "WSTG-INFO-01", "name": "Find Servers", "objectives": ["Find the servers."]},
    {"id": "WSTG-INFO-02", "name": "Lost Page", "objectives": [""]},
]}}})


def pages():
    found = tool.contents(TOC)
    return [*found[:-1], ("document/6-Appendix/README.md", "6"), found[-1]]


class Wstg(unittest.TestCase):
    def test_the_table_of_contents_gives_the_pages_and_their_numbers(self):
        self.assertEqual(tool.contents(TOC)[:2], [("document/4-Web/README.md", "4"), ("document/4-Web/01-Gathering/README.md", "4.1")])
        self.assertEqual(tool.contents(TOC)[-1], ("document/6-Appendix/A-Tools.md", "Appendix A"))

    def test_a_test_case_is_a_control_with_its_sections_as_parts(self):
        chapter, appendix = tool.convert(pages(), PAGES.get)
        category = chapter["groups"][0]
        self.assertEqual((chapter["id"], category["id"], category["class"]), ("wstg-ch4", "wstg-4.1", "category"))
        test = category["controls"][0]
        self.assertEqual((test["id"], test["props"][0]["value"], test["title"]), ("wstg-info-01", "WSTG-INFO-01", "Find Servers"))
        self.assertEqual([part["name"] for part in test["parts"]], ["summary", "test-objectives", "how-to-test", "remediation"])
        inner = test["parts"][2]["parts"][0]
        self.assertEqual((inner["name"], inner["title"]), ("subsection", "Banner Grabbing"))
        self.assertIn("# not a heading", inner["prose"])
        self.assertEqual(test["controls"][0]["id"], "wstg-info-01.1")
        self.assertEqual(test["controls"][0]["props"][0]["value"], "4.1.1.1")
        self.assertEqual([group["id"] for group in appendix["groups"]], ["wstg-appendix-a"])

    def test_the_checklist_must_agree_with_the_test_cases(self):
        groups = tool.convert(pages(), PAGES.get)
        tool.check_checklist(groups, CHECKLIST, ["Lost Page"])
        with self.assertRaisesRegex(Failure, "WSTG-INFO-02"):
            tool.check_checklist(groups, CHECKLIST, [])
        with self.assertRaisesRegex(Failure, "objectives differ"):
            tool.check_checklist(groups, CHECKLIST.replace("Find the servers.", "Find the clients."), ["Lost Page"])

    def test_a_lost_or_changed_word_stops_the_conversion(self):
        groups = tool.convert(pages(), PAGES.get)
        test = groups[0]["groups"][0]["controls"][0]
        source = tool.source_text(PAGES["document/4-Web/01-Gathering/01-Find_Servers.md"])[0]
        with self.assertRaises(Failure):
            tool.check_words("page", source.replace("Hide them.", "Hide them well."), tool.texts_of(tool.own(test)), [])
        with self.assertRaisesRegex(Failure, "not in the source"):
            tool.check_words("page", source.replace("Servers leak.", "Servers do leak."), [], tool.texts_of(tool.own(test)))

    def test_a_page_with_no_identifier_under_no_test_case_stops_the_conversion(self):
        moved = dict(PAGES)
        moved["document/4-Web/01-Gathering/01-Find_Servers.md"] = "# Find Servers\n\n## Summary\n\nServers leak.\n"
        with self.assertRaisesRegex(Failure, "belongs to no test case"):
            tool.convert(pages(), moved.get)


if __name__ == "__main__":
    unittest.main()
