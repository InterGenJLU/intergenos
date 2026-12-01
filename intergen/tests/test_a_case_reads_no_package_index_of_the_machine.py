# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A case reads no package index of the machine it runs on.

The package manager's synced index (/var/cache/pkm/db) is the machine's own
record, and the screens read it: a case that read it would take its verdict
from the machine it runs on, and a gate's result would change with the box.
The suite's floor (state_isolation) names the index at a path that does not
exist, by the variable the product already reads, so a case sees no index
unless it builds one of its own and patches safety.PKM_INDEX_DIR to it.
"""
from __future__ import annotations

import os
from pathlib import Path
import unittest

from intergen import safety
from intergen.tests import state_isolation


class ACaseReadsNoPackageIndexOfTheMachine(unittest.TestCase):

    def test_the_unpatched_reader_reads_no_index(self):
        self.assertEqual(os.environ.get("IGOS_PKM_INDEX_DIR"),
                         str(state_isolation.ROOT / "no-package-index"))
        self.assertEqual(safety.PKM_INDEX_DIR, Path(os.environ["IGOS_PKM_INDEX_DIR"]))
        self.assertFalse(safety.PKM_INDEX_DIR.exists())
        self.assertIsNone(safety._indexed_packages())


if __name__ == "__main__":
    unittest.main()
