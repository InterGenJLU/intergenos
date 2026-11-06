# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A how-to asked of another machine is retrieved by its subject.

"how do I check the kernel on that server?" was taught the services how-to
(svc-status, at 0.6667) while the same question without the place retrieves
the kernel's own check (system-kernel-version, at 1.0): the retrieval read the
place's words as the question's. The tables read the place with
intents.another_place_named; the how-to retrieval now does too, for a how-to
(the instructional prior) naming another machine: it retrieves by the question
with the place taken out, names the place as not this machine's to read, and
offers nothing to run here. A sentence with no prior, or one whose place is no
machine, is retrieved as before.
"""
from __future__ import annotations

import unittest

from intergen.intents import names_a_program_context
from intergen.tests.test_truth_screens import _router


def _explain(question: str):
    router = _router()
    result, _prior = router._try_explain(question)
    return router, result


class AHowToOfAnotherMachine(unittest.TestCase):

    def test_the_kernel_check_on_that_server_is_the_kernel_s(self) -> None:
        _, here = _explain("how do I check the kernel?")
        router, there = _explain("how do I check the kernel on that server?")
        self.assertIsNotNone(there)
        self.assertIn("uname -r", there.text)
        self.assertNotIn("systemctl status", there.text)
        self.assertTrue(there.text.startswith(here.text.split("\n\n")[0]), there.text)
        self.assertIn("I can only read this machine, so I can't check it on that server.", there.text)
        self.assertIsNone(router._conv.pending_action_offer)

    def test_the_place_is_said_back_to_the_person(self) -> None:
        _, there = _explain("how do I check the kernel on my other laptop?")
        self.assertIn("That is how it is done on InterGenOS. I can only read this machine, "
                      "so I can't check it on your other laptop.", there.text)


class EverythingElseIsRetrievedAsBefore(unittest.TestCase):

    def test_without_a_place_there_is_no_note(self) -> None:
        _, here = _explain("how do I check the kernel?")
        self.assertNotIn("I can only read this machine", here.text)

    def test_a_question_without_the_prior_is_not_retrieved_by_a_place(self) -> None:
        # "in any group" is no place to run anything.
        _, result = _explain("am I in any group?")
        self.assertTrue(result is None or "intergen status" not in result.text,
                        result and result.text)

    def test_a_place_that_is_no_machine_adds_no_note(self) -> None:
        _, result = _explain("how do I use sudo in a shell script?")
        self.assertTrue(result is None or "I can only read this machine" not in result.text)


class AHowToWithAProgramContextKeepsItsSubject(unittest.TestCase):
    """A closing phrase that names a program or another context, no machine,
    leaves the how-to its subject when the subject's how-to is at least as
    close: "how do I use sudo in a shell script?" is taught sudo's, never how
    to run a script; the phrase's own how-to stays where it is the closer one."""

    def test_each_subject_is_taught_its_own_how_to(self) -> None:
        for question, subject in (
                ("how do I use sudo in a shell script?", "how do I use sudo?"),
                ("how do I use sudo in a script?", "how do I use sudo?"),
                ("how do I use sudo in bash?", "how do I use sudo?"),
                ("how do I use sudo from the terminal?", "how do I use sudo?"),
                ("how do I use pkm in a shell script?", "how do I use pkm?")):
            with self.subTest(question=question):
                _, here = _explain(subject)
                router, there = _explain(question)
                self.assertIsNotNone(there)
                self.assertEqual(there.text.split("\n\n")[0], here.text.split("\n\n")[0])
                self.assertNotIn("chmod +x ./script.sh", there.text)
                self.assertNotIn("I can only read this machine", there.text)

    def test_the_phrase_s_own_how_to_stays_where_it_is_closer(self) -> None:
        # The how-to is served for an operation it names (running the
        # script); one it does not name (a loop) is left to the model.
        _, there = _explain("how do I run a shell script?")
        self.assertIn("chmod +x ./script.sh", there.text)


class AClosingPhraseOfTheQuestionsOwnIsRetrievedWithIt(unittest.TestCase):
    """A closing phrase that names no machine and no program the how-to is
    asked inside is the question's own object or time, and is retrieved with
    the question: taken for a context and dropped, "how do I check for
    updates" was taught the firewall's how-to and "how do I search for a
    package" the web search's."""

    def test_only_the_program_a_how_to_is_asked_inside_is_a_context(self) -> None:
        for place, context in (
                ("in a shell script", True), ("in a script", True), ("in bash", True),
                ("from the terminal", True), ("for a package", False),
                ("for updates", False), ("for system updates", False),
                ("at my old files", False), ("at a set time each night", False),
                ("on my computer to sync", False), ("from accessing files", False),
                ("in intergenos", False), ("for printers with a command", False)):
            with self.subTest(place=place):
                self.assertIs(names_a_program_context(place), context)

    def test_each_question_keeps_its_object(self) -> None:
        for question, taught, never in (
                ("how do I search for a package", "pkm search", "web-search tool"),
                ("how do I check for updates", "pkm sync", "nftables"),
                ("how do I check for system updates", "pkm sync", "nftables"),
                ("how do I get at my old files?", "backup", "Update installed packages")):
            with self.subTest(question=question):
                _, there = _explain(question)
                self.assertIsNotNone(there)
                self.assertIn(taught, there.text)
                self.assertNotIn(never, there.text)

    def test_a_time_of_day_is_no_context(self) -> None:
        _, there = _explain("how do I install at a set time each night?")
        self.assertTrue(there is None or "Forge" not in there.text, there and there.text)


if __name__ == "__main__":
    unittest.main()
