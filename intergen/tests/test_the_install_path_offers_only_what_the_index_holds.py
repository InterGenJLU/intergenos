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


if __name__ == "__main__":
    unittest.main()
