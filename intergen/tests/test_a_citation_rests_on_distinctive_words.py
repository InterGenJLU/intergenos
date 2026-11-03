# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A Source line is earned by distinctive words, never by function words.

The defect (measured 2026-11-03 on an installed wiki, 88 pages). On the keyword
path "do I need pkm add to get htop?" admits a Verified Boot passage at 0.6 on
the words need, get and pkm. The answer — "You dont need to run `pkm add
htop`; there is no such subcommand, and `pkm install htop` installs it." — has
nothing to do with that page, yet it shares four of its own words with the
passage (install, no, run, there), which meets the citation gate's floor of
four, and the answer was served with "Source: Verified Boot". Two of the four
are closed-class words that every English passage carries: they are evidence
of nothing, and counting them is how an answer with no connection to a page
was cited to it.

What is pinned here:

  * the closed-class set is named, and the two words that carried the false
    citation are in it while content words are not;
  * the measured pair is not cited, and a genuinely grounded answer still is;
  * the calibration's negative sample (an answer that consulted nothing) is
    cited to no passage of a fixture wiki, nor — on a machine with the signed
    wiki installed — to any passage of the installed wiki.
"""

from __future__ import annotations

import unittest
from tempfile import TemporaryDirectory

from intergen import wiki_retrieval as wr_mod
from intergen.tests.test_wiki_retrieval import _Fixture
from intergen.wiki_citations import WikiCitations
from intergen.wiki_retrieval import WikiRetrieval, answer_used_passage

QUESTION = "do I need pkm add to get htop?"
ANSWER = ("You dont need to run `pkm add htop`; there is no such subcommand, and "
          "`pkm install htop` installs it.")
# The passage the keyword path admitted for QUESTION on the installed wiki,
# verbatim (install/verified-boot.html, 140 words).
VERIFIED_BOOT_PASSAGE = (
    "for the full LUKS setup walkthrough. Recovery Most of the time you will "
    "never think about any of this. When something goes wrong, you have several "
    "recovery paths. “A new kernel won’t boot” GRUB retains the previous "
    "kernels and a bare-vmlinuz recovery entry. Pick a known-good entry from the "
    "GRUB menu to get back into a working system, then reinstall or roll back the "
    "kernel package with pkm . “I need to regenerate the MOK” The MOK material "
    "lives under /var/lib/intergen/mok/ . Reinstalling with Forge generates a "
    "fresh MOK; a subsequent kernel install or upgrade rebuilds the UKIs with it. "
    "(There is no separate recovery wrapper command — UKI signing is handled "
    "entirely by the kernel package’s post-install hook.) “I want to run an "
    "unsigned kernel for testing” On a default install (Secure Boot off) nothing "
    "stops you, but the")

# The calibration's negative sample (scripts/wiki-citation-calibration.py).
POEM_QUERY = "Write a short poem about a lighthouse."
POEM_ANSWER = "A lighthouse stands tall,\nGuiding ships through the dark."


class TheGateCountsDistinctiveWords(unittest.TestCase):

    def test_the_closed_class_set_is_named(self):
        words = wr_mod._CLOSED_CLASS_WORDS
        for w in ("there", "no", "not", "the", "and", "is", "through"):
            self.assertIn(w, words)
        for w in ("install", "run", "pkm", "kernel", "lighthouse"):
            self.assertNotIn(w, words)

    def test_the_measured_pair_is_not_cited(self):
        self.assertFalse(answer_used_passage(ANSWER, VERIFIED_BOOT_PASSAGE, QUESTION),
                         "an answer about a pkm subcommand was cited to Verified Boot")

    def test_a_grounded_answer_is_still_cited(self):
        passage = ("To add a user account run useradd with the -m flag so a home "
                   "directory is created, then set a password with passwd. Add the "
                   "account to the wheel group for administrative access.")
        answer = ("Run useradd -m to create the account and its home directory, "
                  "set its password with passwd, and add it to the wheel group if "
                  "it needs administrative access.")
        self.assertTrue(answer_used_passage(answer, passage, "how do I add a user"))


class TheNegativeSampleIsCitedToNothing(unittest.TestCase):

    def test_no_fixture_passage_cites_the_poem(self):
        with TemporaryDirectory() as tmp:
            wr = _Fixture(tmp).retrieval()
            cited = [c.rel_html for c in wr._chunks
                     if answer_used_passage(POEM_ANSWER, c.text, POEM_QUERY)]
            self.assertEqual(cited, [])
            self.assertGreater(wr.chunk_count, 0)

    def test_no_installed_passage_cites_the_poem(self):
        citations = WikiCitations()
        if not citations.available:
            self.skipTest("no signed wiki is installed on this machine")
        wr = WikiRetrieval(citations, embedder=None)
        self.assertGreater(wr.chunk_count, 1000)
        cited = [c.rel_html for c in wr._chunks
                 if answer_used_passage(POEM_ANSWER, c.text, POEM_QUERY)]
        self.assertEqual(cited, [])

    def test_the_measured_question_is_not_cited_on_the_installed_wiki(self):
        citations = WikiCitations()
        if not citations.available:
            self.skipTest("no signed wiki is installed on this machine")
        wr = WikiRetrieval(citations, embedder=None)
        hit = wr.retrieve(QUESTION)
        if hit is not None:
            self.assertFalse(answer_used_passage(ANSWER, hit.passage, QUESTION),
                             (hit.rel_html, hit.passage[:120]))


if __name__ == "__main__":
    unittest.main()
