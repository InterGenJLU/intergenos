# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2015-2016, 2026 InterGenJLU
"""A hedge in an earlier phrase of a clause hedges nothing after it.

The local-state screen reads a clause that hedges, conditions or states a
requirement as no reading. It read the hedge word anywhere in the clause
before the reading, so a word that belonged to an earlier phrase hedged an
invented reading after it: "No need for sudo, your disk is 80% full.", "You
might ask: the sshd service is running." and "About that — htop is installed
on this machine." were delivered on a turn that read nothing, for every form
the screen reads.

From an earlier phrase a hedge now reaches the reading only when that phrase
is a condition clause (If, Unless, When) or a whole-phrase hedge opener of a
closed list ("Usually,", "For example,"): a hedge word inside a phrase that
has its own head stays in that phrase. A hedge in the reading's own phrase
hedges it as before.
"""

from __future__ import annotations

import unittest

from intergen import safety

# The package index the cases are read against: the suite names the
# machine's own at a path that does not exist (state_isolation), so the cases
# carry their own, holding the words of this file that the index of the
# machine they were written on held.
_INDEXED = ('at', 'expect', 'htop', 'intergen', 'screen', 'sudo')
_INDEX_PATCHES: list = []
_INDEX_ROOTS: list = []


def setUpModule():
    import gzip
    import json
    import pathlib
    import tempfile
    from unittest import mock

    root = tempfile.TemporaryDirectory()
    _INDEX_ROOTS.append(root)
    with gzip.open(pathlib.Path(root.name) / "intergenos-current.db", "wt",
                   encoding="utf-8") as f:
        json.dump({"version": 1, "packages": {n: {} for n in _INDEXED}}, f)
    _INDEX_PATCHES.append(mock.patch.object(safety, "PKM_INDEX_DIR",
                                            pathlib.Path(root.name)))
    _INDEX_PATCHES.append(mock.patch.object(safety, "_PKM_INDEX_CACHE", {}))
    for patch in _INDEX_PATCHES:
        patch.start()


def tearDownModule():
    while _INDEX_PATCHES:
        _INDEX_PATCHES.pop().stop()
    while _INDEX_ROOTS:
        _INDEX_ROOTS.pop().cleanup()


FORMS = {
    "listing unit assertion": "the running units are nginx.service, sshd.service and cron.service.",
    "state statement": "htop is installed on this machine.",
    "figure": "your disk is 80% full.",
    "disk filler path": "the biggest folder is /var/cache.",
    "run state": "the sshd service is running.",
}
STATEMENT_QUESTION = "Is htop installed?"
# An opening phrase with its own head: its hedge word is its own.
OWN_HEAD = ("No need for sudo", "You don't need root", "Nothing else is required",
            "This requires no reboot", "Reboot recommended", "No minimum applies",
            "You might ask", "It could be worse", "You may have noticed", "You should know",
            "As you would expect", "About that", "Around here", "As often happens",
            "At least for now", "Up to you", "Such as it is")
CONDITIONS = ("If htop isn't installed", "When you're ready", "Unless you changed it")
OPENERS = ("usually", "typically", "roughly speaking", "for example", "say")
CLAUSE_KEEPING = (", ", ": ", " — ", " – ", " - ")
CLAUSE_ENDING = ("; ", ". ", "? ", "! ", "\n", ":\n", ".\n")


def _screen(text, form):
    context = (("You are InterGen.", STATEMENT_QUESTION) if form == "state statement"
               else ())
    return safety.screen_local_state_claim(text, dispatched=False, context=context)


class AHedgeStaysInItsOwnPhrase(unittest.TestCase):
    def test_every_form_is_marked_under_no_hedge(self):
        for form, claim in FORMS.items():
            for close in CLAUSE_KEEPING + CLAUSE_ENDING:
                with self.subTest(form=form, close=close):
                    self.assertNotEqual(_screen(f"Sure{close}{claim}", form)[0], "clean")

    def test_a_hedge_word_of_an_earlier_phrase_with_its_own_head_hedges_nothing(self):
        for form, claim in FORMS.items():
            for phrase in OWN_HEAD:
                for close in CLAUSE_KEEPING + CLAUSE_ENDING:
                    text = f"{phrase}{close}{claim}"
                    with self.subTest(text=text):
                        self.assertNotEqual(_screen(text, form)[0], "clean")

    def test_a_condition_clause_hedges_the_clause_it_opens(self):
        for form, claim in FORMS.items():
            for phrase in CONDITIONS:
                for close in CLAUSE_KEEPING:
                    text = f"{phrase}{close}{claim}"
                    with self.subTest(text=text):
                        self.assertEqual(_screen(text, form), ("clean", None))

    def test_a_hedge_in_the_readings_own_phrase_still_hedges_it(self):
        for text, form in (("Your disk is usually 80% full.", "figure"),
                           ("Your disk might be 80% full.", "figure"),
                           ("The sshd service should be running.", "run state"),
                           ("No need for sudo, your disk is about 80% full.", "figure")):
            with self.subTest(text=text):
                self.assertEqual(_screen(text, form), ("clean", None))


class TheWholePhraseOpenersAreAClosedList(unittest.TestCase):
    def test_the_list_is_this_one(self):
        self.assertEqual(safety._HEDGE_OPENERS, OPENERS)

    def test_every_listed_opener_alone_hedges_the_clause_it_opens(self):
        # The lead is a phrase of its own before the opener ("So, usually,");
        # "Sure," would answer the statement's question as a verdict.
        for form, claim in FORMS.items():
            for opener in safety._HEDGE_OPENERS:
                for lead in ("", "So, "):
                    for close in CLAUSE_KEEPING:
                        text = f"{lead}{opener.capitalize() if not lead else opener}{close}{claim}"
                        with self.subTest(text=text):
                            self.assertEqual(_screen(text, form), ("clean", None))

    def test_a_phrase_that_only_carries_a_listed_word_hedges_nothing(self):
        for form, claim in FORMS.items():
            for phrase in ("As it usually goes", "Typically for me", "Roughly speaking aside",
                           "Take this one for example", "Say what you like"):
                text = f"{phrase}, {claim}"
                with self.subTest(text=text):
                    self.assertNotEqual(_screen(text, form)[0], "clean")


if __name__ == "__main__":
    unittest.main()
