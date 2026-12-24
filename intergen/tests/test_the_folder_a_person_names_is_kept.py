# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A file or a folder is offered in the folder the person named.

The defect class: the create and save offers read a location in two forms, an explicit path and "in my <Name>
folder". "On my desktop", "in Downloads" and "a file on my desktop called notes.txt" are neither, so the offer
named the home folder in their place and said nothing of it: "a plain text file called passwords.txt on my
desktop" was offered as ~/passwords.txt.

THE TEST THAT FINDS THIS CLASS: each way a person names one of their own folders, over each kind of create and
save the offer makes, against the path the offer holds; and the wordings that only look like a location.
"""

from __future__ import annotations

import os
import tempfile
import unittest

from intergen.router import detect_file_lifecycle_intent
from intergen.tests.whole_exchange_on_this_machine import router_without_a_model, this_machine

DRAFT = "A draft that is long enough to be saved. " * 5


class TheFolderAPersonNamesIsKept(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = folder.name

    def _path(self, text, draft=None):
        """The path the offer for ``text`` holds, from the home; the directory's for a folder."""
        spec = detect_file_lifecycle_intent(text, prior_draft=draft, home=self.home)
        self.assertIsNotNone(spec, text)
        self.assertTrue(spec["tool"], (text, spec.get("refusal")))
        path = spec["args"]["path"] if spec["args"] else spec["display"].split(" ", 2)[2]
        return os.path.relpath(path, self.home)

    def test_a_file_goes_where_it_was_asked_for(self):
        for text, path in (
                ("save my notes into a plain text file called list.txt on my desktop", "Desktop/list.txt"),
                ("create a file called report.md in Downloads", "Downloads/report.md"),
                ("create a file called report.md in my downloads", "Downloads/report.md"),
                ("make a file named todo.txt on the desktop, please", "Desktop/todo.txt"),
                ("create a text file on my desktop called todo.txt", "Desktop/todo.txt"),
                ("create a file called todo.txt in my documents folder", "Documents/todo.txt"),
                ("create a file called todo.txt in my Documents folder.", "Documents/todo.txt"),
                ("create a file called song.txt under music", "Music/song.txt"),
                ("create a file called todo.txt", "todo.txt"),
                ("create a file called todo.txt in my home folder", "todo.txt")):
            with self.subTest(text=text):
                self.assertEqual(self._path(text), path)

    def test_a_folder_goes_where_it_was_asked_for(self):
        for text, path in (
                ("make a folder called work on my desktop", "Desktop/work"),
                ("make a folder on my desktop called work", "Desktop/work"),
                ("create a scripts folder in Documents", "Documents/scripts"),
                ("create a folder named taxes in my documents folder", "Documents/taxes"),
                ("make a folder called work", "work")):
            with self.subTest(text=text):
                self.assertEqual(self._path(text), path)

    def test_a_saved_draft_goes_where_it_was_asked_for(self):
        for text, path in (
                ("save it as notes.md on my desktop", "Desktop/notes.md"),
                ("save it to my desktop", "Desktop/draft.txt"),
                ("save that in Documents", "Documents/draft.txt"),
                ("save it as notes.md", "notes.md"),
                ("save it", "draft.txt")):
            with self.subTest(text=text):
                self.assertEqual(self._path(text, draft=DRAFT), path)

    def test_words_that_only_look_like_a_folder_name_none(self):
        for text in ("create a file called todo.txt on my desktop computer",
                     "create a file called todo.txt in music theory"):
            with self.subTest(text=text):
                self.assertEqual(self._path(text), "todo.txt")

    def test_the_folder_is_the_one_this_machine_has(self):
        # The machine's own list of the person's folders, and a folder whose name differs in case alone.
        os.makedirs(os.path.join(self.home, ".config"))
        with open(os.path.join(self.home, ".config", "user-dirs.dirs"), "w", encoding="utf-8") as listed:
            listed.write('# a comment\nXDG_DESKTOP_DIR="$HOME/Schreibtisch"\nXDG_DOWNLOAD_DIR="$HOME/Netz/Neu"\n')
        os.makedirs(os.path.join(self.home, "Projects"))
        for text, path in (
                ("create a file called a.txt on my desktop", "Schreibtisch/a.txt"),
                ("create a file called a.txt in Downloads", "Netz/Neu/a.txt"),
                ("create a file called a.txt in my projects folder", "Projects/a.txt"),
                ("create a file called a.txt in my papers folder", "papers/a.txt")):
            with self.subTest(text=text):
                self.assertEqual(self._path(text), path)

    def test_the_offer_a_person_reads_names_it(self):
        home = os.path.expanduser("~")
        for locked in (True, False):
            with self.subTest(locked=locked):
                router = router_without_a_model(locked=locked)
                with this_machine(router, route=True):
                    result = router.route("create a file called shopping.txt on my desktop")
                self.assertEqual(result.source, "file_lifecycle_offer")
                self.assertIn(os.path.join(home, "Desktop", "shopping.txt"), result.text)
                self.assertEqual(router._conv.pending_action_offer[3]["path"],
                                 os.path.join(home, "Desktop", "shopping.txt"))


if __name__ == "__main__":
    unittest.main()
