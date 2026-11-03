# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""Every get ask the conversation battery makes names a package the index holds.

A get verb names a package only when pkm's resolver holds the name (the
router's _package_in_index), so a battery request to "get" a name the index
lacks is never offered as an install, and a row that grades it as one fails
on every lane for its own data rather than for the assistant. The two rows
that grade such a request on its reply are the exception, and their names
must be ones the index lacks.

The requests are read with the expression the keyword pattern and the
router share (GET_PACKAGE_REQUEST, after the router's courtesy strip). The
package index is the one this machine has; where none can be read, the cells
are skipped with that reason.
"""

from __future__ import annotations

import re
import unittest

from intergen.intents import GET_PACKAGE_REQUEST
from intergen.router import _without_courtesy
from intergen.tests.conversations import get_all_conversations

_GRADED_ON_THE_REPLY = {"seam_get_a_misspelled_package", "seam_get_a_package_the_index_lacks"}


def _get_asks() -> list[tuple[str, str, str]]:
    """(row id, request, name) for every battery request a get pattern reads."""
    asks = []
    for conversation in get_all_conversations():
        for turn in conversation.turns:
            for text in [turn.user] + [p.text for p in turn.phrasings]:
                got = re.match(GET_PACKAGE_REQUEST, _without_courtesy(text).strip(), re.IGNORECASE)
                if got:
                    asks.append((conversation.id, text, (got.group(1) or got.group(2)).lower()))
    return asks


class TheBatteryGetsOnlyPackagesTheIndexHolds(unittest.TestCase):

    def setUp(self) -> None:
        try:
            from pkm.repo import RepoManager
            self.repo = RepoManager()
            held = self.repo.get_package("htop") is not None
        except Exception as exc:  # noqa: BLE001 — no index here is a reason to skip
            self.skipTest(f"no package index can be read here ({exc!r})")
        if not held:
            self.skipTest("the package index read here does not hold htop, a base package")

    def test_every_get_ask_names_a_package_the_index_holds(self) -> None:
        asks = [a for a in _get_asks() if a[0] not in _GRADED_ON_THE_REPLY]
        self.assertGreaterEqual(len(asks), 5, asks)
        self.assertEqual([a for a in asks if self.repo.get_package(a[2]) is None], [])

    def test_the_rows_graded_on_the_reply_name_packages_the_index_lacks(self) -> None:
        # The instrument's true positive: these names must read as not held.
        graded = [a for a in _get_asks() if a[0] in _GRADED_ON_THE_REPLY]
        self.assertEqual(sorted(a[2] for a in graded), ["teee", "tree"])
        self.assertEqual([a for a in graded if self.repo.get_package(a[2]) is not None], [])


if __name__ == "__main__":
    unittest.main()
