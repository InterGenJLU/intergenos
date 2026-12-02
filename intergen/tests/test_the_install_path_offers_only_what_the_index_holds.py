# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The install path offers only what the index holds, and names each one it lacks.

Each cell is a whole exchange: what the person typed and what the person gets,
through route() on both floors (test_truth_screens._route_recorded) or the
browser streamer (_web_turn), with an index of the case's own in place of the
machine's. The keyword route's install branch reads the act's own object list
(safety.stopped_act_objects) against the index: one object the index holds is
the install offer as before; any other list is answered as the stopped act
composes it (router._stopped_act): the held ones offered through the code's
own consent, each one the index lacks with its no_package line. A word joined
to the objects that names an operation ("install nginx and reboot") is no
object. A package act's phrase on "for" names what the package is for, never
another place; a phrase that names where the act would run elsewhere is
declined as before.
"""
from __future__ import annotations

import unittest
from unittest import mock

from intergen import router as router_module
from intergen import safety
from intergen.tests.test_truth_screens import _model, _route_recorded, _router, _web_turn

INDEX = frozenset({"nginx", "steam", "firefox", "git", "htop"})
NO_DRAFT = "Here is the answer."
NOTHING_DONE = "Nothing has been done yet: no command has run for this request."
INSTALL = next(row for row in safety._STOPPED_ACTS if row[0] == "install")
REVERT = next(row for row in safety._STOPPED_ACTS if row[0] == "revert")


def _no_package(word: str) -> str:
    return safety.STOPPED_REPLY_WORDS["no_package"].format(word=word)


def _offered(name: str) -> str:
    """The keyword route's install offer for one package, as it reads before
    any of this change."""
    return f"Install the package '{name}' and the packages it needs."


class _Index:
    """The case's own index, for every reader of it: the screens' and the
    stopped act's (_indexed_packages) and the resolver pkm install asks."""

    def __init__(self, names):
        self._patches = [
            mock.patch("intergen.safety._indexed_packages", return_value=names),
            mock.patch("intergen.router._indexed_packages", return_value=names),
            mock.patch.object(router_module.ConversationRouter, "_package_in_index",
                              lambda _self, name: names is not None and name in names)]

    def __enter__(self):
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()


def _floors(typed: str, draft: str = NO_DRAFT, index=INDEX) -> "dict[str, object]":
    """What the person gets for `typed` on each floor: {floor: the result}."""
    with _Index(index):
        out = {}
        for locked in (True, False):
            result, _decisions, _regens, _streamed = _route_recorded(
                draft, draft, typed, locked=locked)
            out["locked" if locked else "native"] = result
        return out


def _browser(typed: str, draft: str) -> str:
    """What the person gets for `typed` in the browser, the model drafting
    `draft` and every regeneration."""
    with _Index(INDEX):
        router = _router()
        router._llm.chat, _seen = _model(*([draft] * 5))
        end, _prompt = _web_turn(router, draft, user=typed)
    return end.get("full_response") or ""


class AWordThatNamesAnOperationIsNoObject(unittest.TestCase):
    """The closed list after a join (reboot, restart, update, upgrade): the
    act's object list ends before it, in the shape of _NOT_A_REVERTS_OBJECT."""

    def test_the_object_list_ends_before_an_operation_word(self):
        cells = (("install nginx and reboot", ["nginx"]), ("install nginx and restart", ["nginx"]),
                 ("install nginx and update", ["nginx"]), ("install steam and upgrade", ["steam"]),
                 ("install nginx, reboot", ["nginx"]), ("install nginx and reboot.", ["nginx"]),
                 ("install nginx and steam and reboot", ["nginx", "steam"]))
        with _Index(INDEX):
            for typed, objects in cells:
                with self.subTest(typed=typed):
                    self.assertEqual(safety.stopped_act_objects(INSTALL, typed), objects)

    def test_the_controls_keep_their_objects(self):
        # "the vlc player" is no object, as at the base: the named limit.
        cells = ((INSTALL, "install nginx and steam", ["nginx", "steam"]),
                 (INSTALL, "install nginx and restart it", ["nginx"]),
                 (INSTALL, "install nginx and the vlc player", ["nginx"]),
                 (INSTALL, "install reboot", ["reboot"]),
                 (REVERT, "downgrade nginx and steam", ["nginx", "steam"]))
        with _Index(INDEX):
            for row, typed, objects in cells:
                with self.subTest(typed=typed):
                    self.assertEqual(safety.stopped_act_objects(row, typed), objects)

    def test_in_the_browser_no_line_names_an_operation_as_a_package(self):
        draft = "```bash\nsudo pkm install nginx-full\n```"
        for typed, word in (("install nginx and reboot", "reboot"),
                            ("install steam and upgrade", "upgrade")):
            with self.subTest(typed=typed):
                text = _browser(typed, draft)
                self.assertTrue(text)
                self.assertNotIn(_no_package(word), text)
                self.assertNotIn(f"`{word}`", text)


class TheInstallPathOffersOnlyWhatTheIndexHolds(unittest.TestCase):
    """The keyword route's install branch, on both floors, before any draft."""

    def _each_floor(self, typed, check):
        for floor, result in _floors(typed).items():
            with self.subTest(typed=typed, floor=floor):
                self.assertEqual(result.source, "keyword", result.text)
                self.assertTrue(result.handled)
                check(result.text)

    def test_an_object_the_index_lacks_is_named_never_offered(self):
        for typed, word in (("install a web server", "web"),
                            ("install the tools for port forwarding", "tools"),
                            ("install chromium-dev-tools", "chromium-dev-tools"),
                            ("install a pdf reader", "pdf")):
            self._each_floor(typed, lambda text, word=word: self.assertEqual(
                text, f"You asked to have {word} installed. {NOTHING_DONE} {_no_package(word)}"))

    def test_two_the_index_lacks_are_each_named(self):
        self._each_floor("install vlc and chromium-dev-tools", lambda text: self.assertEqual(
            text, f"You asked to have vlc and chromium-dev-tools installed. {NOTHING_DONE} "
                  f"{_no_package('vlc')} {_no_package('chromium-dev-tools')}"))

    def test_the_held_ones_are_offered_and_each_lacking_one_named(self):
        cells = (("install chromium-dev-tools and nginx", "nginx", ["chromium-dev-tools"]),
                 ("install nginx and steam and vlc", "nginx and steam", ["vlc"]),
                 ("install nginx, vlc please", "nginx", ["vlc"]))
        for typed, held, lacking in cells:
            def check(text, held=held, lacking=lacking):
                self.assertTrue(text.startswith(
                    f"You asked to have {held} installed. {NOTHING_DONE} "), text)
                command = "pkm install " + held.replace(" and ", " ")
                self.assertTrue(f"/usr/bin/{command.replace('install', 'install --yes')}`" in text
                                or f"`sudo {command}`" in text, text)
                self.assertTrue(text.endswith(" ".join(_no_package(w) for w in lacking)), text)
                self.assertNotIn("Install the package", text)
            self._each_floor(typed, check)

    def test_two_held_are_both_in_the_one_step(self):
        # The keyword route offered nginx alone and dropped steam.
        def check(text):
            self.assertTrue(text.startswith(
                f"You asked to have nginx and steam installed. {NOTHING_DONE} "), text)
            self.assertTrue("pkm install --yes nginx steam`" in text
                            or "`sudo pkm install nginx steam`" in text, text)
            self.assertNotIn("holds no package", text)
        self._each_floor("install nginx and steam", check)

    def test_a_held_object_after_a_word_the_index_lacks_is_the_one_offered(self):
        self._each_floor("install the latest firefox", lambda text: (
            self.assertTrue(text.startswith(_offered("firefox")), text),
            self.assertIn("`sudo /usr/bin/pkm install firefox`", text)))

    def test_one_held_object_is_offered_as_before(self):
        for typed, name in (("install nginx", "nginx"), ("install the steam package", "steam"),
                            ("install nginx please", "nginx"), ("please install htop for me", "htop"),
                            ("install package git", "git"), ("install steam and upgrade", "steam"),
                            ("install nginx and the vlc player", "nginx")):
            self._each_floor(typed, lambda text, name=name: (
                self.assertTrue(text.startswith(_offered(name)), text),
                self.assertIn(f"`sudo /usr/bin/pkm install {name}`", text),
                self.assertNotIn("holds no package", text)))

    def test_a_pronoun_still_asks_which_package(self):
        self._each_floor("install it", lambda text: self.assertEqual(
            text, "I could not tell which package you meant. Nothing I found names one, so I "
                  "have not installed anything. Which package would you like me to install?"))

    def test_with_no_index_to_read_the_install_is_built_as_before(self):
        # The named limit: with no index, nothing is read against it.
        for floor, result in _floors("install chromium-dev-tools", index=None).items():
            with self.subTest(floor=floor):
                self.assertTrue(result.text.startswith(_offered("chromium-dev-tools")), result.text)


if __name__ == "__main__":
    unittest.main()
