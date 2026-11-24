#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The Enable InterGen AI switch says what its ON does.

The switch's subtitle said "Starts the local AI assistant service. Setup
downloads a ~4-5 GB language model on first enable." The ON now unmasks and
enables the unit as well as starting it, so it holds at every login, and the
download is sized by the hardware tier: setup prints that size and asks before
it downloads. The subtitle is read from the application's source by its syntax
tree.
"""

import ast
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOGGLE = REPO_ROOT / "packages/desktop/intergen-toggle/assets/intergen-toggle.py"


def _switch_subtitles():
    tree = ast.parse(TOGGLE.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "set_subtitle"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "toggle_row"):
            [arg] = node.args
            found.append(ast.literal_eval(arg))
    return found


class TheSwitchSaysWhatItsOnDoes(unittest.TestCase):

    def setUp(self):
        subtitles = _switch_subtitles()
        self.assertEqual(len(subtitles), 1, subtitles)
        self.subtitle = subtitles[0]

    def test_it_says_the_on_holds_at_every_login(self):
        self.assertIn("every login", self.subtitle)

    def test_it_states_no_fixed_download_size(self):
        self.assertIsNone(re.search(r"\d\s*GB", self.subtitle), self.subtitle)

    def test_it_says_setup_asks_before_it_downloads(self):
        self.assertIn("asks before it downloads", self.subtitle)


if __name__ == "__main__":
    unittest.main()
