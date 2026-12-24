# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 InterGenJLU
"""A why about an offer just refused is answered, and the offer is not made again.

A person asked how to install htop, said no to the offer to install it, and asked "why
would you install it?". The reply was the same offer once more: "Should I run ...?
Please answer yes or no". Without its question mark the same "why" went on to the
install's own approval card, after the no."""

import unittest

from intergen.tests.test_a_wish_for_what_was_offered_is_a_yes import talk

ASKED = "how do I install htop?"


class AWhyAboutARefusedOfferIsTold(unittest.TestCase):
    def test_what_it_was_for_and_that_nothing_was_run_are_told(self):
        for why in ("why would you install it?", "but why would you install it",
                    "why did you want to install it?", "so why install it", "why?", "why install htop"):
            with self.subTest(why):
                result, calls, router = talk(ASKED, "no", why)
                self.assertEqual((calls, router._conv.pending_action_offer), ([], None))
                self.assertIn(f'You asked "{ASKED}"', result.text)
                self.assertIn("I have not run it", result.text)
                self.assertNotIn("Should I", result.text)

    def test_a_yes_behind_it_runs_nothing(self):
        _result, calls, _router = talk(ASKED, "no", "why would you install it?", "yes")
        self.assertEqual(calls, [])

    def test_a_why_about_something_else_is_no_why_about_the_offer(self):
        for why in ("why is my computer slow?", "why would you install vim?", "why is the sky blue?"):
            with self.subTest(why):
                result, _calls, _router = talk(ASKED, "no", why)
                self.assertNotEqual(result.source, "refused_offer_explained")

    def test_the_act_asked_back_or_denied_is_asked_once_as_before(self):
        for reply in ("install it?", "you didn't install it"):
            with self.subTest(reply):
                result, calls, router = talk(ASKED, "no", reply)
                self.assertEqual(calls, [])
                self.assertIn("Please answer yes or no", result.text)
                self.assertIsNotNone(router._conv.pending_action_offer)


if __name__ == "__main__":
    unittest.main()
