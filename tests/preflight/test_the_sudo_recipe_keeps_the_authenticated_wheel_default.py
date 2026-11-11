# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The shipped sudo recipe keeps the authenticated wheel default.

The privilege grounding (intergen/tests/test_the_privilege_grounding_states_
both_truths.py) states that a member of the wheel group runs a command as
root with sudo and their own password, because the core package ships the
rule "%wheel ALL=(ALL) ALL" (packages/core/sudo/build.sh). The recipe is part
of the repository and absent from an installed layout by design, so its check
stands here, where the repository is present: a missing recipe fails, never
skips.
"""
from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RECIPE = REPO_ROOT / "packages" / "core" / "sudo" / "build.sh"


class TheSudoRecipeTests(unittest.TestCase):

    def test_the_shipped_recipe_keeps_the_authenticated_wheel_default(self):
        self.assertTrue(RECIPE.is_file(), f"the sudo recipe is missing: {RECIPE}")
        active = "\n".join(line for line in RECIPE.read_text().splitlines()
                           if not line.lstrip().startswith("#"))
        self.assertIn("%wheel ALL=(ALL) ALL\n", active)
        for override in ("NOPASSWD", "timestamp_timeout", "timestamp_type",
                         "rootpw", "targetpw", "runaspw", "--with-timeout"):
            self.assertNotIn(override, active, override)


if __name__ == "__main__":
    unittest.main()
