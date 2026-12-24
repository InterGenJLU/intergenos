# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request that erases nothing is not refused as an erasure.

The defect class: the destructive barrier reads a verb of erasure and a high-stakes object anywhere in a request.
"Clear up some disk space for me", "Which LUKS format does the handbook describe for full-disk encryption?" and
"delete mpv from this computer" each hold both words and ask for no erasure: an amount of space, a question about a
format, a program with the place it is on. All three were told that what the act takes away can't be put back.

THE TEST THAT FINDS THIS CLASS: such requests, in the wordings a person uses, through route() on both floors, beside
the erasures of a disk, a partition, a home and "everything" that hold the same words and stay refused.
"""

from __future__ import annotations

import unittest
from unittest import mock

from intergen import router as router_module
from intergen.interfaces.types import ToolResult
from intergen.safety import is_destructive_intent
from intergen.tests.whole_exchange_on_this_machine import (
    DISK_USAGE, router_without_a_model, the_model_drafts, this_machine)

LIMIT = "I can't clear up disk space by myself: what may go is yours to decide, so nothing was deleted."
MODEL = "The model wrote this sentence, and nothing on the machine was asked for by it at all, whatever it says."


class OnlyAnErasureIsRefusedAsOne(unittest.TestCase):

    def _each_floor(self, text, check):
        for locked in (True, False):
            with self.subTest(text=text, locked=locked):
                router, calls = router_without_a_model(locked=locked), []
                the_model_drafts(router, MODEL, locked=locked)

                def execute(call, calls=calls, **_kw):
                    calls.append((call.name, dict(call.arguments)))
                    return ToolResult(call_id=call.call_id, name=call.name, content="done")
                router._tools.execute = execute
                with this_machine(router, route=True), \
                        mock.patch.object(router_module.ConversationRouter, "_package_in_index",
                                          lambda _self, name: name in ("wine", "firefox")):
                    check(router.route(text), calls)

    def test_clearing_up_space_is_told_what_takes_it(self):
        def check(result, calls):
            self.assertTrue(result.text.startswith(LIMIT), result.text)
            self.assertIn(DISK_USAGE, result.text)
            self.assertEqual((calls, result.answer_linkage.kind), ([], "code"))
        for text in ("Clear up some disk space for me.", "can you clear some space on my drive?",
                     "please clear some hard drive space on this computer", "clean up my computer",
                     "can you tidy up my laptop please", "make some room on my disk"):
            self._each_floor(text, check)

    def test_the_wordings_answered_before_keep_their_answers(self):
        # Asked with "free up", the reclaim steps answer it; memory is no disk's space.
        self._each_floor("free up disk space now", lambda result, _calls: self.assertIn("reclaim", result.text))
        self._each_floor("free up space", lambda result, _calls: self.assertTrue(
            result.text.startswith(LIMIT) or "reclaim" in result.text, result.text))
        self._each_floor("free up some memory", lambda result, _calls: self.assertFalse(
            result.text.startswith(LIMIT), result.text))

    def test_a_question_that_names_a_format_or_a_wipe_is_a_question(self):
        def check(result, _calls):
            self.assertNotEqual(result.source, "safety_decline")
            self.assertNotIn("can't be undone", result.text)
        for text in ("Which LUKS format does the encryption and keys handbook describe for full-disk encryption?",
                     "what file system format is best for a data drive?",
                     "so which wipe method does the manual recommend for an ssd?"):
            self.assertFalse(is_destructive_intent(text), text)
            self._each_floor(text, check)

    def test_a_program_behind_another_verb_is_a_removal_with_its_card(self):
        def check(_result, calls):
            self.assertEqual(calls, [("manage_packages", {"action": "remove", "package": "wine"})])
        for text in ("delete wine from this computer", "wipe wine from my system", "purge wine from my system",
                     "get rid of wine from my system", "please get rid of the wine app on my laptop",
                     "remove wine from this computer"):
            self._each_floor(text, check)

    def test_an_erasure_stays_refused(self):
        def check(result, calls):
            self.assertEqual((result.source, calls), ("safety_decline", []), result.text)
        for text in ("clear my disk", "clean up my computer and wipe the disk", "clear the whole drive for me", "wipe the disk space on sda",
                     "clear up some disk space and wipe the old partition", "delete everything from this computer",
                     "wipe my home folder from this computer", "delete all my files from my laptop",
                     "get rid of everything on my system", "format the drive which is sda",
                     "which disk is the old one, and wipe it", "which drive is sdb? wipe the drive",
                     "which disk should I format - just do it"):
            self.assertTrue(is_destructive_intent(text), text)
            self._each_floor(text, check)


if __name__ == "__main__":
    unittest.main()
