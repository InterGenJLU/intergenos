# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A package question is read by its own verb and name at every opening.

The explain path reads a package question twice: the request-fit reader
takes the operation the answer must cover, and the teach parser takes the
package verb and the name that closes its object. Each reader missed some
openings, and a page of another action or subject answered:

1. the operation is the package verb's, whatever the opening around it: the
   request-fit reader read "to" as the operation of "show me how to
   reinstall steam", a word every page has;
2. a page with an action of its own answers only a verb of that action's
   class, and an action that is no package act answers no package verb;
3. the teach parser reads every verb match, so a negated verb, a word that
   is never a name, an ordinary noun after a bare article and a name the
   index does not hold each pass to the next verb, and a gerund is read
   after the frames that take one (the command for, go about, walk me
   through), never elsewhere ("stop getting notifications");
4. the machine a package goes on is named by any word a person calls this
   one by (pc, desktop, device, distro), and that phrase is no system
   subject: "how do I update vlc on this computer?" is routed as it is
   without the phrase, never told that nothing documents it.
"""
import unittest
from unittest import mock

from intergen import router as R
from intergen.howto import HowtoAction, HowtoEntry
from intergen.interfaces.types import LLMResponse
from intergen.tests.test_truth_screens import _router

DEFLECTION = "I don't have documentation for that"


def _stubbed(locked):
    router = _router(locked=locked)
    router._llm.chat = mock.Mock(return_value=LLMResponse(text="stub answer", model="stub"))
    router._llm.stream = mock.Mock(side_effect=lambda *a, **k: iter(["stub answer"]))
    router._llm.stream_with_tools = mock.Mock(side_effect=lambda *a, **k: iter(["stub answer"]))
    return router


class TheFitReadsThePackageVerbAndThePagesOwnAction(unittest.TestCase):
    """Rules 1 and 2, read from _try_explain's own accept on pages the corpus
    does not hold."""

    def _verdicts(self, question, pages):
        router = _stubbed(True)
        seen = []

        def retrieve(query, *, accept=None, **_kw):
            seen.append(accept)
            return None, 0.0

        with mock.patch.object(router._howto, "retrieve", side_effect=retrieve), \
                mock.patch.object(router, "_package_in_index", return_value=False):
            router._try_explain(question, offer_action=False)
        self.assertTrue(seen and seen[0] is not None, f"no accept handed for {question!r}")
        return [bool(seen[0](page)) for page in pages]

    @staticmethod
    def _page(answer, action=None):
        return HowtoEntry("synthetic", "test", ("synthetic",), answer, "", action)

    def test_the_operation_is_the_package_verb(self):
        steam_only = self._page("Steam keeps its games in its library, next to its settings.")
        reinstall = self._page("Steam can be put back: pkm reinstall steam.")
        self.assertEqual(self._verdicts("show me how to reinstall steam", (steam_only, reinstall)),
                         [False, True])

    def test_a_purpose_beside_the_verb_is_kept(self):
        plain = self._page("Install steam with pkm install steam.")
        unattended = self._page("Install steam without prompts: pkm install --yes steam.")
        self.assertEqual(self._verdicts("how do i install steam, without prompts?", (plain, unattended)),
                         [False, True])

    def test_a_page_with_a_package_act_answers_only_its_class(self):
        install = self._page("To reinstall steam you can also install it again.",
                             HowtoAction("pkm install steam", "manage_packages",
                                         (("action", "install"), ("package", "steam"))))
        reinstall = self._page("To reinstall steam, run pkm reinstall steam.",
                               HowtoAction("sudo pkm reinstall steam", "run_command"))
        self.assertEqual(self._verdicts("how do i reinstall steam", (install, reinstall)), [False, True])

    def test_an_action_that_is_no_package_act_answers_no_package_verb(self):
        processes = self._page("See processes with ps aux, or install htop for a live view.",
                               HowtoAction("ps aux", "run_command"))
        without = self._page("Install htop for a live view of processes.")
        self.assertEqual(self._verdicts("how do i install htop", (processes, without)), [False, True])


class TheTeachParserReadsEveryVerbMatch(unittest.TestCase):
    """Rule 3, read from the teach parser itself."""

    def test_each_verb_match_is_read(self):
        steam = lambda name: name == "steam"  # noqa: E731 - the index of one package
        cases = (
            ("how do i reinstall reinstall steam", None, ("pkm reinstall steam", "steam", "reinstall")),
            ("no, not to install steam - how do i remove chrome?", None,
             ("pkm remove chrome", "chrome", "remove")),
            ("No, not to install steam - how do i open a terminal?", None, None),
            ("how do i update my system and install steam?", None, ("pkm install steam", "steam", "install")),
            ("how do i remove the file and install steam?", None, ("pkm install steam", "steam", "install")),
            ("how do i install foo and remove steam?", steam, ("pkm remove steam", "steam", "remove")),
            # two that each name a package: the one asked first is read
            ("how do i install steam and remove chrome?", None, ("pkm install steam", "steam", "install")),
        )
        for question, resolves, want in cases:
            with self.subTest(question=question):
                self.assertEqual(R._package_action_teach(question, resolves or (lambda _name: True)), want)

    def test_a_gerund_is_read_after_a_frame_that_takes_one(self):
        cases = (
            ("what's the command for updating steam", ("pkm upgrade steam", "steam", "update")),
            ("how would i go about installing zoom?", ("pkm install zoom", "zoom", "install")),
            ("walk me through removing chrome", ("pkm remove chrome", "chrome", "remove")),
            ("how do i stop getting notifications?", None),
        )
        for question, want in cases:
            with self.subTest(question=question):
                self.assertEqual(R._package_action_teach(question, lambda _name: True), want)

    def test_the_machine_is_named_by_any_word_for_this_one(self):
        for place in ("my pc", "this pc", "this distro", "my desktop", "this device", "this computer"):
            question = f"how do i update steam on {place}?"
            with self.subTest(question=question):
                self.assertEqual(R._package_action_teach(question, lambda _name: True),
                                 ("pkm upgrade steam", "steam", "update"))


class ThePlacePhraseIsThisMachine(unittest.TestCase):
    """Rules 3 and 4 through the router, on both floors."""

    def test_a_package_question_on_this_machine(self):
        for floor, locked in (("locked", True), ("native", False)):
            router = _stubbed(locked)
            for question, package, indexed in (
                    ("how do i update vlc on this computer?", "vlc", False),
                    ("how do i remove vlc on my pc?", "vlc", False),
                    ("show me how to upgrade vlc on this distro?", "vlc", False),
                    ("how do i update steam on my pc?", "steam", True),
                    ("what's the command for updating steam", "steam", True)):
                router.reset_conversation_state()
                with mock.patch.object(router, "_cite_source", return_value=""), \
                        mock.patch.object(router, "_package_in_index", return_value=indexed):
                    result = router.route(question)
                text = " ".join((result.text or "").split())
                offer = router._conv.pending_action_offer
                with self.subTest(floor=floor, question=question):
                    self.assertNotIn(DEFLECTION, text, f"{question!r} answered by {result.source}")
                    if indexed:
                        self.assertIn(f"pkm upgrade {package}", text)
                        self.assertIsNotNone(offer, f"{question!r} staged nothing: {text[:160]!r}")
                        self.assertEqual(dict(offer[3] or {}).get("action"), "update")


class TheHowToOpeningsAndTheSystemsName(unittest.TestCase):
    """Three more openings of a how-to (is there a way to, what are the steps
    to, what do i run to) and the system's own name as the machine: each is
    answered by the machine's own page or pkm's line, never left to the
    model's turn, and what it stages is the verb's own class."""

    CLASS = {"install": "install", "remove": "remove", "update": "update", "upgrade": "update"}

    def test_each_is_answered_by_a_page_or_pkms_line(self):
        for floor, locked in (("locked", True), ("native", False)):
            router = _stubbed(locked)
            for question, want in (
                    ("is there a way to install steam?", "install"),
                    ("what are the steps to remove chrome?", "remove"),
                    ("what do i run to update zoom?", "update"),
                    ("how do i update steam on intergenos?", "update")):
                router.reset_conversation_state()
                with mock.patch.object(router, "_cite_source", return_value=""), \
                        mock.patch.object(router, "_package_in_index", return_value=True):
                    result = router.route(question)
                text = " ".join((result.text or "").split())
                offer = router._conv.pending_action_offer
                with self.subTest(floor=floor, question=question):
                    self.assertNotIn("stub answer", text, f"{question!r} reached the model's turn")
                    if offer is not None:
                        self.assertEqual(self.CLASS.get(dict(offer[3] or {}).get("action")), want,
                                         f"{question!r} staged {offer!r}")


if __name__ == "__main__":
    unittest.main()
