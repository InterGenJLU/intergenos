# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""The card of a write that replaces a file says which of its lines go.

A model that edits a file sends the whole new text, and can leave a line of the old one out of it. The card
showed the text that would stand there and said that the file's content would be replaced: what goes was
nowhere on it, and a person who read every word of the card could not see the loss. The card's sentence now
counts the lines that go, and the line above the text names them. The words of the file stand in that line
alone: the sentence is also told in the conversation and in a notice's command line.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from intergen import add_to_file, tool_registry
from intergen.interfaces.provenance import Provenance
from intergen.interfaces.types import ToolCall
from intergen.tests.test_the_card_of_a_write_shows_the_text_it_asks_a_yes_for import (
    drawn_window, for_the_window, in_the_plain_dialog, on_the_console, on_the_page, the_card, web_frame)
from intergen.tests.web_page_harness import NEEDS_NODE, NODE

HELD = "date\nuptime\nls\npwd\n"
GONE = "What will be left out of it: line 2, “uptime”; line 4, “pwd”. "
ALL = "line 1, “date”; line 2, “uptime”; line 3, “ls”; line 4, “pwd”"
UNREAD = "; what it holds could not be read as text, so the lines that go are not named."


class _Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.home(), prefix="gone-")
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "cmds.txt"

    def _act(self, held, text, **more):
        self.file.write_bytes(held if isinstance(held, bytes) else held.encode())
        return tool_registry.describe_call(ToolCall(
            name="write_file", arguments={"path": str(self.file), "content": text, **more}, call_id="c",
            source_of_request=Provenance.USER_DIRECT))

    def _says(self, held, text, tail, gone=""):
        act = self._act(held, text)
        n = len(text)
        self.assertEqual(act.what, f"Write {n} character{'' if n == 1 else 's'} to {self.file}; this file exists "
                                   f"and {tail}")
        self.assertEqual(act.text_heading.rpartition("What will stand in it")[0], gone)


class TheCardNamesTheLinesThatGo(_Case):
    def test_an_edit_that_leaves_two_lines_out(self):
        self._says(HELD, "date\nls\nwhoami\n",
                   "its content will be replaced; 2 of its 4 lines of text are left out.", GONE)

    def test_one_line_changed(self):
        self._says('# web\nport = "80"\nhost = a\n', '# web\nport = "8080"\nhost = a\n',
                   "its content will be replaced; 1 of its 3 lines of text is left out.",
                   'What will be left out of it: line 2, “port = "80"”. ')

    def test_none_of_it_stays(self):
        for held, gone in (("date\n", "line 1, “date”. "), (HELD, f"{ALL}. "),
                           (HELD + "a\nb\n", f"{ALL}; line 5, “a”; and 1 more line. ")):
            self._says(held, "who\n", "its content will be replaced; no line of text in it stays.",
                       "What will be left out of it: " + gone)

    def test_all_of_it_stays(self):
        for text in (HELD, HELD + "who\n", "pwd\nls\n\nuptime  \ndate"):
            self._says(HELD, text, "its content will be replaced; every line of text in it stays.")
        self._says("date\r\nls\r\n", "date\nls\n", "its content will be replaced; every line of text in it stays.")

    def test_a_file_with_no_text_in_it(self):
        for held in ("", "\n  \n"):
            self._says(held, "who\n", "holds no text now.")

    def test_a_line_that_stood_there_twice_goes_once(self):
        self._says("a\nb\na\n", "a\nb\n", "its content will be replaced; 1 of its 3 lines of text is left out.",
                   "What will be left out of it: line 3, “a”. ")

    def test_a_blank_line_takes_no_place_and_an_indent_is_part_of_its_line(self):
        self._says("def f():\n\n\n    return 1\n", "def f():\nreturn 1\n",
                   "its content will be replaced; 1 of its 2 lines of text is left out.",
                   "What will be left out of it: line 4, “    return 1”. ")

    def test_many_and_long_lines_are_counted_whole(self):
        held = "".join(f"{n} " + "x" * 120 + "\n" for n in range(1, 41))
        act = self._act(held, "who\n")
        self.assertIn("it: line 1, “1 " + "x" * 98 + "” and 22 more characters; and 39 more lines. What will stand",
                      act.text_heading)

    def test_an_emptied_file(self):
        act = self._act(HELD, "")
        self.assertEqual(act.what, f"Write 0 characters to {self.file}; this file exists and will be emptied.")
        self.assertEqual(act.text_heading, f"What will be left out of it: {ALL}. What will stand in it: nothing.")

    def test_what_cannot_be_read_as_text_is_said(self):
        self._says(b"\x89PNG\r\n\x1a\n\x00", "who\n", "its content will be replaced" + UNREAD)
        self._says("a line\n" * (add_to_file.MOST_READ // 7 + 1), "who\n", "its content will be replaced" + UNREAD)
        self.assertIn(UNREAD, self._act(b"\xff\xfe\x00", "").what)

    @unittest.skipIf(os.geteuid() == 0, "root reads every file")
    def test_a_file_the_person_may_not_read(self):
        self.file.write_text(HELD)
        self.file.chmod(0o200)
        call = ToolCall(name="write_file", arguments={"path": str(self.file), "content": "who\n"}, call_id="c",
                        source_of_request=Provenance.USER_DIRECT)
        self.assertIn(UNREAD, tool_registry.describe_call(call).what)

    def test_a_write_that_leaves_nothing_out_says_nothing_of_it(self):
        self.assertNotIn("left out", " ".join(map(str, self._act(HELD, "who\n", append=True))))
        self.file.unlink()
        call = ToolCall(name="write_file", arguments={"path": str(self.file), "content": "who\n"}, call_id="c",
                        source_of_request=Provenance.USER_DIRECT)
        self.assertNotIn("left out", " ".join(map(str, tool_registry.describe_call(call))))


class EverySurfaceNamesThem(_Case):
    def _card(self, held=HELD, text="date\nls\nwhoami\n"):
        self.file.write_text(held)
        return the_card(text, path=str(self.file))

    def test_the_count_and_the_lines_stand_on_each(self):
        card = self._card()
        window = for_the_window(card)
        surfaces = {"the plain dialog": in_the_plain_dialog(card), "the console": on_the_console(card),
                    "the window": window["headline"] + " " + window["text_heading"]}
        if NODE:
            surfaces["the page"] = on_the_page(card)
        for surface, shown in surfaces.items():
            shown = " ".join(shown.replace("│", " ").split())
            with self.subTest(surface=surface):
                self.assertIn("2 of its 4 lines of text are left out", shown)
                self.assertIn(GONE.strip(), shown)

    @unittest.skipUnless(NODE, NEEDS_NODE)
    def test_a_line_of_the_file_is_never_markup_on_the_page(self):
        self.assertIn("“&lt;b&gt;x”", on_the_page(self._card("<b>x\n")))

    def test_a_line_of_the_file_cannot_go_on_as_the_cards_own_words(self):
        heading = web_frame(*self._card("x”. What will stand in it, 1 line:\u202e\n"))["card"]["text_heading"]
        self.assertIn("line 1, “x〈U+201D〉. What will stand in it, 1 line:〈U+202E〉”. What", heading)

    def test_the_words_of_the_file_stay_on_the_card(self):
        call, _decision = self._card("a word of mine\n")
        act = tool_registry.describe_call(call)
        self.assertIn("a word of mine", act.text_heading)
        self.assertNotIn("a word of mine", act.what)

    @unittest.skipUnless(shutil.which("gtk4-broadwayd"), "gtk4-broadwayd is not installed here, so no window is drawn")
    def test_the_buttons_of_the_window_stay_on_the_screen(self):
        card = self._card("".join(f"{n} " + "w" * 150 + "\n" for n in range(9)), "".join("a line\n" for _ in range(99)))
        height, texts, _hidden = drawn_window(for_the_window(card))
        self.assertTrue(any("and 8 more lines" in text for text in texts))
        self.assertLessEqual(height, 768 - 32)


if __name__ == "__main__":
    unittest.main()
