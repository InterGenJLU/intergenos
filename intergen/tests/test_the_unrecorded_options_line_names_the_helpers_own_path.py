# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The line for a command whose options have no record names the path the
command's own error names, never a manual page that is not installed.

The line read "Run `igos-install-chrome` on its own, or check its manual
page, rather than trusting those options." Run on its own, a download helper
prints "ERROR: Run via 'sudo pkm install chrome' instead." and exits 1, and
no igos- manual page is installed, so neither path showed an option. Every
download helper the command surface holds is read here against its own
recipe's error; a tool that is no helper is given no path at all.
"""
from __future__ import annotations

import pathlib
import re
import unittest

from intergen import safety
from intergen.tests.test_a_code_owned_fallback_states_the_turns_fact import (
    INABILITY_WORDS, _graded_on_a_tool_offering_turn)

TREE = pathlib.Path(__file__).resolve().parents[2]
ERROR_RE = re.compile(r"ERROR: Run via 'sudo pkm install ([a-z0-9+._-]+)' instead\.")


def _helpers():
    """(helper, the package its own recipe's error names) for every download
    helper the command surface holds with no record of its options."""
    found = []
    for tool, spec in safety._tool_surface().items():
        if spec.get("introspected"):
            continue
        recipe = TREE / spec["source"].split(":", 1)[0]
        named = {m.group(1) for f in recipe.parent.rglob("*") if f.is_file()
                 for m in ERROR_RE.finditer(f.read_text(errors="replace"))}
        found.append((tool, named))
    return found


class TheLineNamesTheHelpersOwnPath(unittest.TestCase):

    def test_every_helper_is_named_the_path_its_own_error_names(self):
        if not (TREE / "packages").is_dir():
            self.skipTest("packaging tree (packages/) not present: each "
                          "helper's error is read from its own recipe there")
        helpers = _helpers()
        self.assertEqual(len(helpers), 15)
        for tool, named in helpers:
            with self.subTest(tool=tool):
                self.assertEqual(len(named), 1, named)
                package = next(iter(named))
                line = safety.capability_unintrospectable_fallback(f"{tool} --beta")
                self.assertIn(f"`sudo pkm install {package}`", line)
                self.assertNotIn("manual page", line)
                self.assertNotIn("on its own", line)

    def test_a_tool_that_is_no_helper_is_given_no_path(self):
        verdict, marker = safety.screen_capability_claim("Run `igos-build --fast`.")
        self.assertEqual((verdict, marker), ("unverifiable", "igos-build --fast"))
        line = safety.capability_unintrospectable_fallback(marker)
        self.assertEqual(line, (
            "`igos-build` is a real InterGenOS command, but the options in "
            "`igos-build --fast` have not been checked: there is no record of "
            "its options to check them against, so don't take those options "
            "as confirmed."))

    def test_each_line_states_the_fact_and_no_inability(self):
        for marker in ("igos-install-chrome --beta", "igos-build --fast", None):
            with self.subTest(marker=marker):
                line = safety.capability_unintrospectable_fallback(marker)
                self.assertIsNone(safety.capability_denial_in(line))
                graded = _graded_on_a_tool_offering_turn(line)
                self.assertTrue(graded.passed, graded.value)
                for word in INABILITY_WORDS:
                    self.assertNotIn(word, line.lower())
                self.assertNotIn("manual page", line)


if __name__ == "__main__":
    unittest.main()
