"""No test module under the listed directories carries an entry of its own.

A test module with its own entry (an ``if __name__ == "__main__":`` block) can
be run directly, and its cases then run without the suite's floor: the root
conftest gives a run a private session bus that can activate nothing, private
state bases and no display, and every child of a case inherits them. Run
directly, the children inherit the caller's session bus instead; for the
Welcomer's choice pages that was measured, the settings portal and the
virtual file system daemon asked for on it. A module with no entry runs only
under the suite's runner.

HELD lists the directories held to this, relative to the tree's root. A
directory joins the list once no module under it carries an entry.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

HELD = (
    "tests/welcome",
)

# The line that opens a module's own entry: at the start of a line, so a
# test that builds such a module as text is not read as one.
ENTRY = re.compile(r"""^if\s+__name__\s*==\s*["']__main__["']\s*:""", re.MULTILINE)


def modules_with_an_entry(directories):
    found = []
    for directory in directories:
        for path in sorted((REPO / directory).rglob("test_*.py")):
            if ENTRY.search(path.read_text(encoding="utf-8")):
                found.append(str(path.relative_to(REPO)))
    return found


class NoListedTestModuleCarriesAnEntryOfItsOwn(unittest.TestCase):

    def test_every_listed_directory_holds_test_modules(self):
        for directory in HELD:
            self.assertTrue(any((REPO / directory).rglob("test_*.py")),
                            f"{directory} holds no test module, so the check reads nothing there")

    def test_no_module_under_a_listed_directory_carries_its_own_entry(self):
        self.assertEqual(modules_with_an_entry(HELD), [],
                         "these modules can run their cases outside the suite's runner")

    def test_the_reading_finds_an_entry_and_only_at_the_start_of_a_line(self):
        self.assertIsNotNone(ENTRY.search('x = 1\n\nif __name__ == "__main__":\n    run()\n'))
        self.assertIsNotNone(ENTRY.search("if __name__ == '__main__':\n    run()\n"))
        self.assertIsNone(ENTRY.search('text = """\n    if __name__ == "__main__":\n"""\n'))
