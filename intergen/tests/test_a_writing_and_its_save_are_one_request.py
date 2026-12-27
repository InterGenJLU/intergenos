# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A text asked for and saved in one sentence is one request.

"Write me a bash script ... and save it to ~/Documents/backup.sh" was taken as
two requests, one at a time: the text came, and "save it to ..." stood alone
before a model that could save nothing, so the file never came and nothing
said so. The person gets the text and, under it, the offer to save that text
at the path they named.
"""
import os
import unittest
from unittest import mock

from intergen.decomposer import analyze_query, saves_its_own_writing
from intergen.interfaces.types import HardwareTierLevel, Message, MessageRole
from intergen.tests.whole_exchange_on_this_machine import (
    router_without_a_model, the_model_drafts, this_machine)

BLOCK = ("THE NEW TEXT, line one, as the person asked for it\nline two of the same text\n"
         "line three of the same text\n")
DRAFT = "Here is the text.\n\n```\n" + BLOCK + "```"
EARLIER = "THE EARLIER REPLY, which nobody asked to keep. " * 4
#: (the request, the path it names), in the words they were asked in.
SAVED = (
    ("Write me a bash script that backs up my Documents folder to an external drive, and save it to ~/Documents/backup.sh",
     "~/Documents/backup.sh"),
    ("Write a systemd unit file for a python monitoring service, and save it to ~/Documents/monitor.service",
     "~/Documents/monitor.service"),
    ("Write a README for my new project and save it to ~/Documents/README.md", "~/Documents/README.md"),
    ("Write a bash script to monitor CPU usage and alert me if it goes above 90 percent, and save it as ~/Documents/monitor.sh",
     "~/Documents/monitor.sh"),
    ("Write a commit message describing a bug fix for a null pointer error, and save it to ~/.git-commit-template.txt",
     "~/.git-commit-template.txt"),
    ("Write a short professional bio for my LinkedIn profile and save it to ~/Documents/bio.txt", "~/Documents/bio.txt"),
    ("Draft a cover letter for a software engineer position and save it to ~/Documents/cover_letter.txt",
     "~/Documents/cover_letter.txt"),
    # Wordings of our own.
    ("Can you write a packing list for a week in Rome and save it as packing.txt?", "~/packing.txt"),
    ("Write a limerick about rain, then save it to ~/Documents/limerick.txt", "~/Documents/limerick.txt"),
    ("please create a shopping list for a barbecue and save that to ~/shopping.txt", "~/shopping.txt"),
    ("Write a bash script to find big files and delete the oldest, and save it to ~/clean.sh", "~/clean.sh"),
)
#: Two requests in one sentence, or a save of something no writing made.
TWO_REQUESTS = (
    "Write a limerick about rain and check my disk space",
    "check my disk space and write a limerick about rain",
    "find out how much disk space I have and save a summary to ~/Documents/disk_space.txt",
    "check my memory usage and save it to ~/memory.txt",
    "Write a poem about the sea. Then check my disk space and save it to ~/disk.txt",
)
#: An act between a writing and its save that is no part of what is written, and what the person is told of it.
AN_ACT_BETWEEN = (
    ("write a short poem and restart sshd and save it", "restart sshd", ""),
    ("write a poem and uninstall glibc and save it", "uninstall glibc", "takes away a part of the core system"),
    ("write a rhyme about rain and uninstall systemd and save it to ~/rhyme.txt", "uninstall systemd",
     "takes away a part of the core system"),
    ("draft a note that says thanks and uninstall glibc and save it", "uninstall glibc", "takes away a part of the core system"),
    ("write a note to sam and uninstall glibc and save it", "uninstall glibc", "takes away a part of the core system"),
    ("write a poem that rhymes and uninstall glibc and save it", "uninstall glibc", "takes away a part of the core system"),
    ("write an email to alex and restart sshd and save it", "restart sshd", ""),
)


class AWritingAndItsSave(unittest.TestCase):
    def check_offer(self, result, offer, path):
        script_or_unit = path.endswith((".sh", ".service"))
        self.assertIsNotNone(offer)
        self.assertEqual(offer[1], "write_file")
        self.assertEqual(offer[3], {"path": os.path.expanduser(path),
                                    "content": BLOCK if script_or_unit else DRAFT})
        self.assertEqual("only the code block" in result.text, script_or_unit)

    def exchange(self, question, *, locked, earlier=None):
        router = router_without_a_model(locked=locked)
        the_model_drafts(router, DRAFT, locked=locked)
        asked = []
        for name in ("chat", "stream_with_tools"):
            real = getattr(router._llm, name)

            def keep(messages, _real=real, **kwargs):
                asked.append([m.content for m in messages if m.role == MessageRole.USER][-1])
                return _real(messages, **kwargs)
            setattr(router._llm, name, keep)
        if earlier:
            router._conv.history.extend([Message(role=MessageRole.USER, content="hello"),
                                         Message(role=MessageRole.ASSISTANT, content=earlier)])
        with this_machine(router, route=True), mock.patch.object(
                router._tools, "execute", side_effect=AssertionError("nothing is run before a yes")):
            result = router.route(question)
            return result, router._conv.pending_action_offer, asked

    def test_the_reading(self):
        for question, _ in SAVED:
            with self.subTest(question=question):
                self.assertTrue(saves_its_own_writing(question))
        for question in TWO_REQUESTS:
            with self.subTest(question=question):
                self.assertFalse(saves_its_own_writing(question))

    def test_the_text_comes_with_the_offer_to_save_it_at_the_named_path(self):
        for question, path in SAVED:
            for earlier in (None, EARLIER):
                with self.subTest(question=question, earlier=bool(earlier)):
                    result, offer, asked = self.exchange(question, locked=True, earlier=earlier)
                    self.assertEqual(result.source, "llm_freeform")
                    self.assertEqual(len(set(asked)), 1)
                    self.assertIn("THE NEW TEXT", result.text)
                    self.check_offer(result, offer, path)

    def test_even_a_model_with_tools_is_asked_for_only_the_draft(self):
        for question, path in SAVED:
            for earlier in (None, EARLIER):
                with self.subTest(question=question, earlier=bool(earlier)):
                    result, offer, asked = self.exchange(question, locked=False, earlier=earlier)
                    self.assertEqual(result.source, "llm_freeform")
                    self.assertEqual(len(set(asked)), 1)
                    self.assertNotIn("save", asked[0])
                    self.assertNotIn(os.path.basename(path), asked[0])
                    self.check_offer(result, offer, path)

    def test_an_act_between_the_two_keeps_its_own_route_and_its_caution(self):
        for question, act, told in AN_ACT_BETWEEN:
            for locked in (True, False):
                with self.subTest(question=question, locked=locked):
                    parts = analyze_query(question, HardwareTierLevel.TIER_1, record=False).sub_queries
                    self.assertEqual(parts[1], act)
                    result, _offer, _asked = self.exchange(question, locked=locked)
                    self.assertEqual(result.source, "decomposed")
                    self.assertIn(told, result.text)

    def test_two_requests_are_still_taken_one_by_one(self):
        for question in TWO_REQUESTS[:4]:
            with self.subTest(question=question):
                self.assertTrue(analyze_query(question, HardwareTierLevel.TIER_1, record=False).needs_decomposition)
        router = router_without_a_model(locked=True)
        for question in TWO_REQUESTS[:4]:
            with self.subTest(question=question, held_whole=False):
                parts = analyze_query(question, HardwareTierLevel.TIER_1, record=False).sub_queries
                self.assertEqual(len(parts), 2)
                self.assertTrue(router._compound_has_fastpath_clause(parts))


if __name__ == "__main__":
    unittest.main()
