# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A request for another place that no reading here answers names the
request, says plainly that nothing was done there, and gives the next step.

An act or a question for another machine, a service or a site that a table
here claims, where no reading of this machine answers it, was answered "I
only read this machine, and no reading here answers this." (the renderer
another_place, ConversationRouter._another_place_part_answer): it named
neither what was asked nor what to do instead, and for an act ("install nginx
on that server") it spoke of reading. Now the reply names the request as the
person typed it, says that this machine acts on and reads only itself so
nothing was done there, and gives the next step by the request's shape: an
act runs on that machine itself (on a machine there, for a place the person
is at); a read is asked of that machine, service or site itself. Nothing runs
here and no model is asked.
"""
from __future__ import annotations

import unittest

from intergen.tests.test_a_declined_foreign_object_is_answered_by_the_code import _Elsewhere

ACT = "To do it there, run it on that machine itself."
ACT_AT = "To do it there, run it on a machine there."
OLD = "I only read this machine, and no reading here answers this."


def _declined(typed: str, place: str, step: str) -> str:
    asked = " ".join(typed.split()).rstrip(" ?!.")
    return (f"You asked: “{asked}”. I only act on and read this machine, so nothing "
            f"was done {place}. {step}")


class AnActForAnotherPlace(_Elsewhere):

    def test_each_act(self):
        for typed, place, step in (
                ("install nginx on that server", "on that server", ACT),
                ("remove firefox on my other laptop", "on your other laptop", ACT),
                ("restart nginx on my vps", "on your vps", ACT),
                ("open firefox at work", "at work", ACT_AT),
                ("take a screenshot on this next machine", "on this next machine", ACT),
                ("kill firefox on this remote system", "on this remote system", ACT),
                ("find the hidden files on that server", "on that server", ACT)):
            with self.subTest(typed=typed):
                result = self._asked_once(typed)
                self.assertEqual(result.text, _declined(typed, place, step))
                self.assertEqual(self.dispatched, [])
                self.assertEqual(self.asked, [])


class AReadOfAnotherPlace(_Elsewhere):

    def test_each_read(self):
        for typed, place, target in (
                ("am I an admin on this other machine?", "on this other machine",
                 "that machine itself"),
                ("am I an admin on this remote server?", "on this remote server",
                 "that machine itself"),
                ("am I an admin on github?", "on github", "that service itself"),
                ("am I an admin on example.com?", "on example.com", "that site itself"),
                ("am I an admin at work?", "at work", "a machine there")):
            with self.subTest(typed=typed):
                result = self._asked_once(typed)
                self.assertEqual(result.text, _declined(
                    typed, place, f"To read it there, ask {target}."))
                self.assertEqual(self.dispatched, [])
                self.assertEqual(self.asked, [])


class TheOldSentenceIsGone(_Elsewhere):

    def test_no_reply_holds_it(self):
        for typed in ("install nginx on that server", "am I an admin on this other machine?"):
            with self.subTest(typed=typed):
                text = self._asked_once(typed).text
                self.assertNotIn(OLD, text)
                self.assertIn("nothing was done", text)


if __name__ == "__main__":
    unittest.main()
