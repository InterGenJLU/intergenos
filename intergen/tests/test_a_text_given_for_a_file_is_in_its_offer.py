# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The text a person gives for a new file is in the file the offer makes, and a password's offer says what a text
file is.

The defect class: "save my banking password changeme123 into a plain text file called passwords.txt" was offered as
"create file passwords.txt", and the yes made an empty file: the words to be saved were dropped without a word. Nor
was the person told that any program can read such a file.

THE TEST THAT FINDS THIS CLASS: an ask that gives the text, in each form a person gives it, against the content the
offer holds and the words it is told in; asks that only point at a text, which hold none; and the warning, with every
kind of secret it is owed for and none it is not.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from intergen import router as router_module
from intergen.interfaces.types import ToolResult
from intergen.router import detect_file_lifecycle_intent
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, this_machine

THE_ASK = "save my banking password changeme123 into a plain text file called passwords.txt on my desktop"
NO_SAFE_PLACE = "A plain text file is not a safe place for a password"


class ATextGivenForAFileIsInItsOffer(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name

    def _spec(self, text):
        spec = detect_file_lifecycle_intent(text, home=self.home)
        self.assertIsNotNone(spec, text)
        return spec

    def test_the_text_given_is_the_files(self):
        for text, held in (
                (THE_ASK, "my banking password changeme123"),
                ("write 'hello there' into a file called hi.txt", "hello there"),
                ("please write “milk and eggs” in a text file called shop.txt", "milk and eggs"),
                ("can you save my locker number 4711 to a file called locker.txt", "my locker number 4711"),
                ("save the door code: 12 34 into a file called door.txt", "the door code: 12 34")):
            with self.subTest(text=text):
                self.assertEqual(self._spec(text)["args"]["content"], held)

    def test_words_that_only_point_at_a_text_are_none(self):
        for text in ("save my shopping list into a file called list.txt",
                     "save the last 5 commands into a file called cmds.txt",
                     "save my top 10 songs to a file called songs.txt",
                     "save a poem in a file called poem.txt",
                     "create a file called report.md",
                     "make me a file named x86.txt"):
            with self.subTest(text=text):
                spec = self._spec(text)
                self.assertEqual(spec["args"]["content"], "")
                self.assertEqual(spec["label"], f"Create file {spec['args']['path']}")

    def test_the_offer_names_the_text_and_never_a_secret(self):
        self.assertTrue(self._spec("write 'hello there' into a file called hi.txt")["label"].startswith(
            "Put “hello there” into the new file "))
        for text in (THE_ASK, "write 'changeme123' into a file called passwords.txt"):
            with self.subTest(text=text):
                label = self._spec(text)["label"]
                self.assertTrue(label.startswith("Put the text you gave into the new file "), label)
                self.assertNotIn("changeme123", label)

    def test_a_secret_is_warned_about(self):
        for text, kind in ((THE_ASK, "password"), ("create a file called x.txt for my passwords", "password"),
                           ("save my passphrase into a file called p.txt", "secret"),
                           ("write my recovery key into a file called r.txt", "secret")):
            with self.subTest(text=text):
                with mock.patch("intergen.router.shutil.which", return_value="/usr/bin/seahorse"):
                    said = router_module._a_secret_in_a_text_file(text)
                self.assertTrue(said.startswith(f"A plain text file is not a safe place for a {kind}:"), said)
                self.assertTrue(said.endswith(f"Passwords and Keys, on this machine, keeps a {kind} encrypted."), said)
                with mock.patch("intergen.router.shutil.which", return_value=None):
                    self.assertNotIn("Passwords and Keys", router_module._a_secret_in_a_text_file(text))
        for text in ("create a file called report.md", "pin this file called a.txt", "save the key points into a file"):
            self.assertEqual(router_module._a_secret_in_a_text_file(text), "", text)

    def test_the_whole_exchange(self):
        path = os.path.join(os.path.expanduser("~"), "Desktop", "passwords.txt")
        for locked in (True, False):
            with self.subTest(locked=locked):
                router = router_without_a_model(locked=locked)
                ran = []

                def execute(call, **_kw):
                    ran.append((call.name, dict(call.arguments)))
                    return ToolResult(call_id=call.call_id, name=call.name, content=f"Created {path} (1 lines)")
                router._tools.execute = execute
                with this_machine(router, route=True):
                    offered = router.route(THE_ASK)
                    self.assertEqual(ran, [])
                    self.assertTrue(offered.text.startswith(NO_SAFE_PLACE), offered.text)
                    self.assertIn(f"I can put the text you gave into the new file {path} for you. Say yes", offered.text)
                    self.assertNotIn("changeme123", offered.text)
                    router.route("yes")
                self.assertEqual(ran, [("write_file", {
                    "path": path, "content": "my banking password changeme123", "create_only": True})])


if __name__ == "__main__":
    unittest.main()
